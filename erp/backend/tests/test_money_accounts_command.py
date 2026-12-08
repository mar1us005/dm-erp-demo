"""Comanda care pune conturile in ordine, pe starea de pe server: doua conturi curente, doua de card, o dublura de card."""
from io import StringIO

import pytest
from django.core.management import call_command

from bank import maib
from cash.management.commands.money_accounts import Command
from cash.models import MoneyAccount

from .test_maib import CARDS, FakeBank


@pytest.fixture
def server_state(company, settings, monkeypatch):
    maib._tokens.clear()
    settings.MAIB_CLIENT_ID, settings.MAIB_CLIENT_SECRET = "id-test", "secret-test"
    monkeypatch.setattr(Command, "transport", staticmethod(lambda url, data, headers: CARDS if "customer-accounts" in url else FakeBank()(url, data, headers)))
    MoneyAccount.objects.create(company=company, name="Banca", kind="bank")
    for name, iban, ref, currency in [
        ("maib MDL 0001", "MD72AG000000009000000001", "9000000001", "MDL"),
        ("maib MDL 0002", "MD53AG000000090000000002", "90000000002", "MDL"),
        ("maib MDL 0003", "MD46AG000000090000000003", "90000000003", "MDL"),
        ("maib USD 0004", "MD39AG000000090000000004", "90000000004", "USD"),
    ]:
        MoneyAccount.objects.create(company=company, name=name, kind="bank", iban=iban, bank_ref=ref, currencies=[currency])
    MoneyAccount.objects.create(company=company, name="maib card USD 9758", kind="bank", bank_ref="90000000004", bank_group="Card", currencies=["USD"])
    return company


def run(*extra):
    out = StringIO()
    call_command("money_accounts", "--main", "0001", *extra, stdout=out)
    return out.getvalue()


def accounts():
    return list(MoneyAccount.objects.order_by("kind", "id").values_list("kind", "name", "currencies", "is_default"))


def test_dry_run_changes_nothing(server_state):
    before = accounts()
    assert "Doar proba" in run()
    assert accounts() == before


def test_apply_leaves_four_maib_accounts_and_one_office_cash(server_state):
    log = run("--apply")
    assert "sterg 'Banca'" in log and "sterg 'maib card USD 9758'" in log
    assert accounts() == [
        ("bank", "maib curent MDL ··0001 (principal)", ["MDL"], True),
        ("bank", "maib curent MDL ··0002", ["MDL"], False),
        ("bank", "maib card MDL ··0003", ["MDL"], False),
        ("bank", "maib card USD ··0004", ["USD"], False),
        ("cash", "Casa oficiu", ["MDL", "USD", "EUR"], False),
    ]
    assert run("--apply").count("sterg") == 0  # a doua oara nu mai e nimic de facut


def test_used_accounts_are_kept(server_state, make_doc):
    from datetime import date
    from decimal import Decimal

    from cash.models import MoneyMove

    banca = MoneyAccount.objects.get(name="Banca")
    doc = make_doc("cash_in", None, date(2026, 11, 2), total=Decimal("10"))
    MoneyMove.objects.create(account=banca, document=doc, date=doc.date, amount=Decimal("10"))
    assert "PASTREZ 'Banca'" in run("--apply")
    assert MoneyAccount.objects.filter(name="Banca").exists()
