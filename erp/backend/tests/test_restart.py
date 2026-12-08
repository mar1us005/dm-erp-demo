"""Resetarea: tot ce s-a lucrat in DM se sterge (cu o copie pe disc), nomenclatoarele raman, iar DM porneste de la soldurile din 1C."""
import gzip
import json
from datetime import date
from decimal import Decimal

import pytest
from django.utils import timezone

from bank import cutover
from bank.models import BankDay, BankImport, BankLine, BankRule
from cash.models import MoneyAccount, MoneyMove
from catalog.models import Product
from core import restart
from core.exceptions import BusinessError
from documents.models import Document, Sequence
from documents.services import mark_paid
from partners.models import Partner
from settlements.models import PartnerMove
from stock.models import Lot, StockMove
from sync1c.models import ExchangeItem, OneCBalance, OneCPartnerBalance

from .conftest import D1, D2
from .helpers import PASSWORD, api_for, user_with_role

DAY = date(2026, 11, 1)


@pytest.fixture
def worked(company, receipt, invoice, client, product):
    """O firma in care s-a lucrat: intrare, factura platita, un rand de banca; in 1C: stoc, o datorie si soldul contului."""
    MoneyAccount.objects.create(company=company, name="Casa", kind="cash", currencies=["MDL"], is_default=True)
    bank = MoneyAccount.objects.create(
        company=company, name="maib lei", kind="bank", currencies=["MDL"], bank_ref="1", onec_code="1", onec_account="242.1",
        onec_balance=Decimal("1000.00"), onec_balance_at=timezone.now(), allow_negative=True,
    )
    receipt(D1, 5, "50")
    mark_paid(invoice(D2, 2, "100"))
    BankLine.objects.create(bank_import=BankImport.objects.create(account=bank), date=D2, amount=Decimal("10"), fingerprint="x")
    BankDay.objects.create(account=bank, date=D2, closing=Decimal("1000"), onec_closing=Decimal("1000"), locked=True)
    BankRule.objects.create(name="Chirie", words="chirie")
    OneCBalance.objects.create(code=product.code, qty=Decimal("3"), amount=Decimal("150"), read_at=timezone.now())
    ExchangeItem.objects.create(company=company, kind="partner", object_id=client.pk, code_1c="C1")
    OneCPartnerBalance.objects.create(code="C1", receivable=Decimal("700"), payable=Decimal("0"), read_at=timezone.now())
    return bank


def test_restart_wipes_the_work_and_keeps_the_lists(company, warehouse, worked, client, product, tmp_path):
    numbers, rules, accounts = Sequence.objects.count(), BankRule.objects.count(), MoneyAccount.objects.count()
    result = restart.restart(DAY, folder=tmp_path)
    assert not (StockMove.objects.exists() or Lot.objects.exists() or MoneyMove.objects.exists() or PartnerMove.objects.exists())
    assert not (BankLine.objects.exists() or BankImport.objects.exists())
    assert Product.objects.filter(pk=product.pk).exists() and Partner.objects.filter(pk=client.pk).exists()
    assert BankRule.objects.count() == rules and MoneyAccount.objects.count() == accounts and Sequence.objects.count() == numbers
    assert BankDay.objects.count() == 1 and not BankDay.objects.get().locked
    assert result["deleted"]["documents"] == 3 and cutover.cutover_day(company) == DAY


def test_restart_prepares_openings_from_1c_as_drafts(company, warehouse, worked, client, tmp_path):
    result = restart.restart(DAY, folder=tmp_path)
    docs = Document.objects.all()
    assert all(doc.status == "draft" for doc in docs)
    assert {doc.doc_type for doc in docs} == {"opening", "inventory"}
    assert docs.get(money_account=worked).total == Decimal("1000.00")
    assert docs.get(partner=client).total == Decimal("700.00")
    assert docs.get(doc_type="inventory").lines.get().qty == Decimal("3")
    assert result["openings"] == {"accounts": 1, "partners": 1, "stock": 1}


def test_restart_saves_what_it_deletes_before_deleting(company, warehouse, worked, tmp_path):
    result = restart.restart(DAY, folder=tmp_path)
    [saved] = list(tmp_path.glob("inainte-de-resetare-*.json.gz"))
    assert result["snapshot"] == saved.name
    rows = json.loads(gzip.open(saved, "rt", encoding="utf-8").read())
    models = {row["model"] for row in rows}
    assert {"documents.document", "stock.stockmove", "cash.moneymove", "bank.bankline"} <= models


def test_restart_needs_a_day_that_is_not_in_the_future(company, tmp_path):
    with pytest.raises(BusinessError):
        restart.restart(date(2999, 1, 1), folder=tmp_path)


def test_restart_api_is_for_admins_with_password_and_the_typed_word(company, warehouse, worked, settings, tmp_path):
    settings.ERP_RESET_FOLDER = str(tmp_path)
    body = {"day": "2026-11-01", "confirm": "RESETEAZA", "password": PASSWORD}
    assert api_for(user_with_role("ana", "accountant")).post("/api/system/reset/", body, format="json").status_code == 403
    api = api_for(user_with_role("sef", "admin"))
    assert api.post("/api/system/reset/", {**body, "confirm": "da"}, format="json").status_code == 400
    assert api.post("/api/system/reset/", {**body, "password": "gresita"}, format="json").status_code == 400
    assert Document.objects.filter(doc_type="invoice").exists()
    response = api.post("/api/system/reset/", body, format="json")
    assert response.status_code == 200 and response.data["deleted"]["documents"] == 3
    assert not Document.objects.filter(doc_type="invoice").exists()
    assert api.get("/api/system/reset/").data["counts"]["documents"] == Document.objects.count()
