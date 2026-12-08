"""Regulile contabile, invatarea din corecturi, factura achitata, partenerul nou, transferurile, ziua inchisa, semnalele."""
from datetime import date
from decimal import Decimal

import pytest

from bank import journal as bank_journal
from bank import rules as bank_rules
from bank.models import BankDay, BankImport, BankLine, BankRule
from bank.statements import post_line
from cash.models import Category, MoneyAccount
from documents.services import post_document
from partners.models import Partner

from .helpers import api_for, user_with_role

DAY = date(2026, 11, 2)


@pytest.fixture
def maib(company):
    company.fiscal_code = "1003600099999"
    company.save()
    return MoneyAccount.objects.create(company=company, name="maib curent", kind="bank", iban="MD72AG000000009000000001", allow_negative=True)


def make_line(account, amount, purpose="", fiscal="", iban="", counterparty="", day=DAY, partner=None, number=""):
    item = BankImport.objects.get_or_create(account=account, filename="t")[0]
    line = BankLine(bank_import=item, fingerprint=f"{account.id}{amount}{purpose}{fiscal}{iban}{day}{number}", date=day, amount=Decimal(amount),
                    purpose=purpose, fiscal_code=fiscal, iban=iban, counterparty=counterparty, partner=partner, number=number)
    if partner is None and fiscal:
        line.partner = Partner.objects.filter(fiscal_code=fiscal).first()
    bank_journal.fill(line)
    line.state = BankLine.READY if bank_journal.is_ready(line) else BankLine.NEW
    line.save()
    return line


def test_default_rules_are_editable_and_ordered(db):
    names = list(BankRule.objects.exclude(corr_account="").values_list("name", "corr_account"))
    assert ("Comision bancar", "713.9") in names and ("Plată către partener", "521.1") in names
    BankRule.objects.filter(name="Comision bancar").update(corr_account="714.1")  # se poate schimba
    assert BankRule.objects.get(name="Comision bancar").corr_account == "714.1"


def test_conditions_combine_and_rules_fill_only_what_is_empty(maib):
    rent = Category.objects.get_or_create(name="Chirie", kind="expense")[0]
    BankRule.objects.create(order=10, name="Chirie birou", direction="out", words="chirie&noiembrie", amount_min=Decimal("1000"),
                            corr_account="611.1", sub_kind="Затраты", sub_code="2/1", category=rent, cashflow_code="1/2")
    hit = make_line(maib, "-1500", "Plata chirie pentru noiembrie")
    assert (hit.corr_account, hit.sub_code, hit.category, hit.cashflow_code, hit.state) == ("611.1", "2/1", rent, "1/2", BankLine.READY)
    assert make_line(maib, "-500", "Plata chirie pentru noiembrie").corr_account != "611.1"  # sub suma minima
    assert make_line(maib, "-1500", "Plata chirie decembrie").corr_account != "611.1"  # lipseste un cuvant


def test_preview_shows_what_a_rule_would_catch(maib):
    make_line(maib, "-20", "Comision deservire cont")
    make_line(maib, "-30", "Achitare marfa")
    rule = BankRule(direction="out", words="comision")
    found = bank_rules.preview(rule)
    assert found["count"] == 1 and found["lines"][0]["purpose"].startswith("Comision")


def test_learning_from_a_correction_fills_the_other_open_lines(maib):
    vendor = Partner.objects.create(name="Orange SRL", fiscal_code="1002600000111")
    first = make_line(maib, "-300", "Servicii telefonie", fiscal="1002600000111")
    second = make_line(maib, "-310", "Servicii telefonie oct", fiscal="1002600000111", day=date(2026, 11, 3))
    assert first.corr_account == "521.1"
    api = api_for(user_with_role("contabil", "accountant"))
    changed = api.patch(f"/api/bank/lines/{first.id}/", {"corr_account": "714.4"}, format="json").data
    assert changed["suggest_rule"] == {"by": "fiscal"}
    learned = api.post(f"/api/bank/lines/{first.id}/learn/", {"by": "fiscal"}, format="json").data
    assert learned["changed"] == 1
    second.refresh_from_db()
    assert (second.corr_account, second.partner, second.rule_id) == ("714.4", vendor, learned["rule"])
    assert make_line(maib, "-320", "alt text", fiscal="1002600000111", day=date(2026, 11, 4)).corr_account == "714.4"


def test_payment_closes_the_invoice_named_in_the_purpose(maib, make_doc, product, client, receipt):
    receipt(date(2026, 11, 1), 5, "50")
    client.fiscal_code = "1003600000001"
    client.save()
    first = post_document(make_doc("invoice", client, DAY, lines=[(product, 1, Decimal("100"))]))
    second = post_document(make_doc("invoice", client, DAY, lines=[(product, 1, Decimal("100"))]))
    line = make_line(maib, str(second.total), f"Achitare factura {second.number}", fiscal="1003600000001")
    assert line.invoice == second
    post_line(line)
    second.refresh_from_db()
    first.refresh_from_db()
    assert second.paid and not first.paid
    assert line.document.source == second


def test_partial_payment_leaves_the_rest_to_pay(maib, make_doc, product, client, receipt):
    receipt(date(2026, 11, 1), 5, "50")
    client.fiscal_code = "1003600000001"
    client.save()
    invoice = post_document(make_doc("invoice", client, DAY, lines=[(product, 1, Decimal("100"))]))
    line = make_line(maib, "50", f"Avans {invoice.number}", fiscal="1003600000001")
    post_line(line)
    invoice.refresh_from_db()
    assert not invoice.paid and bank_rules.remaining(invoice) == invoice.total - Decimal("50")


def test_new_partner_from_the_line_also_fixes_the_same_code(maib):
    first = make_line(maib, "200", "Plata", fiscal="1009600000555", counterparty="Nou Client SRL", iban="MD11AG000000022516800777")
    other = make_line(maib, "100", "Plata 2", fiscal="1009600000555", counterparty="Nou Client SRL", day=date(2026, 11, 3))
    api = api_for(user_with_role("contabil", "accountant"))
    answer = api.post(f"/api/bank/lines/{first.id}/partner/", {"sfs": False}, format="json").data
    partner = Partner.objects.get(fiscal_code="1009600000555")
    assert (partner.name, partner.iban, answer["others"]) == ("Nou Client SRL", "MD11AG000000022516800777", 1)
    other.refresh_from_db()
    assert (other.partner, other.corr_account, other.state) == (partner, "221.1", BankLine.READY)


def test_transfer_between_own_accounts_is_one_money_move(maib, company):
    card = MoneyAccount.objects.create(company=company, name="maib card", kind="bank", iban="MD46AG000000090000000003", allow_negative=True)
    out = make_line(maib, "-1000", "Alimentare card", iban="MD46AG000000090000000003")
    into = make_line(card, "1000", "Alimentare card", iban="MD72AG000000009000000001")
    out.refresh_from_db()
    into.refresh_from_db()
    assert out.transfer and into.transfer and out.pair == into and out.corr_account == "245.1"
    doc = post_line(out)
    into.refresh_from_db()
    assert doc.doc_type == "money_move" and (doc.money_account, doc.to_money_account) == (maib, card)
    assert into.document == doc and into.state == BankLine.POSTED
    assert post_line(into) is None


def test_company_fiscal_code_marks_a_transfer(maib):
    line = make_line(maib, "-50", "Schimb valutar", fiscal="1003600099999")
    assert line.transfer and line.partner is None and line.state == BankLine.READY


def test_closed_day_refuses_changes_until_reopened(maib):
    line = make_line(maib, "-20", "Comision deservire")
    BankDay.objects.create(account=maib, date=DAY, locked=True)
    api = api_for(user_with_role("contabil", "accountant"))
    assert api.patch(f"/api/bank/lines/{line.id}/", {"corr_account": "714.1"}, format="json").status_code == 400
    api.post("/api/bank/journal/day/reopen/", {"account": maib.id, "date": "2026-11-02"}, format="json")
    assert api.patch(f"/api/bank/lines/{line.id}/", {"corr_account": "714.1"}, format="json").status_code == 200
    history = api.get(f"/api/bank/lines/{line.id}/").data["history"]
    assert [(h["field"], h["old"], h["new"], h["user"]) for h in history[:2]] == [("corr_account", "713.9", "714.1", "contabil"), ("day", "închisă", "redeschisă", "contabil")]


def test_rules_api_validates_what_goes_to_1c(maib):
    api = api_for(user_with_role("contabil", "accountant"))
    assert api.post("/api/bank/rules/", {"words": "x", "corr_account": '221") + 1 + ("'}, format="json").status_code == 400
    assert api.post("/api/bank/rules/", {"words": "x", "corr_account": "221.1", "sub_kind": 'a"(', "sub_code": "1"}, format="json").status_code == 400
    made = api.post("/api/bank/rules/", {"name": "Leasing", "direction": "out", "words": "leasing", "corr_account": "531.2"}, format="json")
    assert made.status_code == 201
    assert api.patch(f"/api/bank/rules/{made.data['id']}/", {"active": False}, format="json").data["active"] is False


def test_rules_from_1c_are_imported(company, maib):
    vendor = Partner.objects.create(name="Lease SRL")
    from sync1c.models import ExchangeItem

    ExchangeItem.objects.create(company=company, kind="partner", object_id=vendor.id, code_1c="00777", state="confirmed")
    rows = [
        {"number": "1", "corr": "713.1", "sub": {"kind": "Затраты", "code": "3/2/14/13", "name": "bancare"},
         "sub2": {"kind": "ВидыДеятельности", "code": "1", "name": ""}, "account_code": "", "by_fiscal": False,
         "comments": ["comision", "card"], "accounts": [""]},
        {"number": "2", "corr": "521.1", "sub": {"kind": "Контрагенты", "code": "00777", "name": "Lease SRL"},
         "sub2": {"kind": "", "code": "", "name": ""}, "account_code": "", "by_fiscal": False,
         "comments": [], "accounts": ["MD11AG000000022516800000"]},
    ]
    assert bank_rules.import_onec(rows, company) == 2
    words = BankRule.objects.get(source="1c", corr_account="713.1")
    assert words.words == "comision&card" and words.sub_code == "3/2/14/13"
    by_account = BankRule.objects.get(source="1c", corr_account="521.1")
    assert (by_account.iban, by_account.set_partner) == ("MD11AG000000022516800000", vendor)
    # O preluare noua (si din alta baza) nu sterge si nu dubleaza: regulile raman in DM.
    assert bank_rules.import_onec(rows[:1], company) == 0 and BankRule.objects.filter(source="1c").count() == 2
    # Regulile de baza pentru comisioane si taxe se opresc; cele pentru partener raman.
    assert not BankRule.objects.get(name="Comision bancar").active
    assert BankRule.objects.get(name="Încasare de la partener").active


def test_home_shows_bank_signals(maib):
    from insights.home import bank_signals

    make_line(maib, "-30", "Ceva necunoscut", fiscal="1002600000999", day=date.today())
    found = {key: count for key, count, _, _ in bank_signals(date.today())}
    assert found["bank_new"] == 1 and found["bank_unknown"] == 1


def test_cashflow_article_goes_to_1c(company, maib):
    from sync1c.bank import _row

    line = make_line(maib, "-20", "Comision deservire")
    line.cashflow_code = "1/7"
    assert _row(company, maib, line)["cashflow_code"] == "1/7"
