"""Tipurile de curs: nomenclatorul lor, cursul unei zile, cursul implicit pe documente si tipul ales pe document."""
from datetime import date, timedelta
from decimal import Decimal

import pytest

from api.serializers import DocumentSerializer
from cash.models import MoneyAccount
from core.exceptions import BusinessError
from documents.models import Document
from documents.services import post_document
from insights import rate_types
from insights.models import BankRate, CurrencyRate
from reconcile import dealer
from reconcile.models import DealerRate, Reconciliation

from .conftest import D1
from .helpers import api_for, user_with_role

DAY = date(2026, 3, 5)


@pytest.fixture
def rates(db):
    CurrencyRate.objects.create(code="USD", date=DAY, rate=Decimal("17.50"))
    BankRate.objects.create(date=DAY - timedelta(days=1), name="maib", kind="bank", code="USD", buy=Decimal("17.30"), sell=Decimal("17.80"))
    BankRate.objects.create(date=DAY, name="Deghest", kind="csv", code="USD", buy=Decimal("17.55"), sell=Decimal("17.70"))
    BankRate.objects.create(date=DAY, name="Victoriabank", kind="bank", code="USD", buy=Decimal("17.25"), sell=Decimal("17.85"))


@pytest.fixture
def accent(vendor, rates):
    """Dilerul cu raport: cursul lui din ziua DAY reiese din bilant."""
    report = Reconciliation.objects.create(partner=vendor, date_from=DAY - timedelta(days=4), date_to=DAY)
    DealerRate.objects.create(partner=vendor, reconciliation=report, currency="USD", date=DAY, rate=Decimal("18.45"),
                              amount=Decimal("1000"), low=Decimal("18.45"), high=Decimal("18.45"))
    dealer.save_dealers([{"partner": vendor.id, "label": "Alfa"}])
    return vendor


@pytest.fixture
def till(company):
    return MoneyAccount.objects.create(company=company, name="Casa valută", kind="cash", currencies=["MDL", "USD"], allow_negative=True)


def test_nomenclator_holds_bnm_every_bank_and_the_dealers(accent):
    rows = {row["key"]: row for row in rate_types.types()}
    assert {"bnm", "maib_buy", "maib_sell", "deghest_buy", "deghest_sell", "victoriabank_sell", f"dealer_{accent.id}"} <= set(rows)
    assert rows["maib_sell"]["visible"] and rows[f"dealer_{accent.id}"]["visible"]
    # Bancile nefolosite de firma stau ascunse pana le bifeaza cineva.
    assert not rows["victoriabank_sell"]["visible"]
    assert rows[f"dealer_{accent.id}"]["name"] == "Curs Alfa"


def test_rate_of_a_type_takes_the_last_one_before_the_day(accent):
    assert rate_types.value("bnm", "USD", DAY) == Decimal("17.5000")
    assert rate_types.value("maib_sell", "USD", DAY) == Decimal("17.8000")       # citit cu o zi inainte
    assert rate_types.value("deghest_buy", "USD", DAY) == Decimal("17.5500")
    assert rate_types.value(f"dealer_{accent.id}", "USD", DAY) == Decimal("18.4500")  # din bilantul dilerului
    assert rate_types.value("maib_sell", "USD", DAY - timedelta(days=30)) is None
    assert rate_types.value("maib_sell", "MDL", DAY) == Decimal("1")


def test_types_are_shown_hidden_and_renamed(rates):
    rate_types.save_types([
        {"key": "victoriabank_sell", "visible": True, "short": "VB V"}, {"key": "maib_buy", "visible": False}, {"key": "bnm", "visible": False},
    ])
    rows = {row["key"]: row for row in rate_types.types()}
    assert rows["victoriabank_sell"]["visible"] and rows["victoriabank_sell"]["short"] == "VB V"
    assert not rows["maib_buy"]["visible"]
    assert rows["bnm"]["visible"], "cursul oficial nu se poate ascunde"
    assert [row["key"] for row in rate_types.types()][0] == "victoriabank_sell"
    with pytest.raises(BusinessError):
        rate_types.save_types([{"key": "inventat", "visible": True}])


def test_default_rate_follows_document_contract_and_dealer(accent, client):
    assert rate_types.default_for("invoice") == "bnm"
    rate_types.save_rules([
        {"doc_type": "", "contract": "", "rate_type": "maib_sell"},
        {"doc_type": "cash_in", "contract": "", "rate_type": "deghest_buy"},
        {"doc_type": "invoice", "contract": "cash", "rate_type": "deghest_sell"},
    ])
    assert rate_types.default_for("receipt") == "maib_sell"
    assert rate_types.default_for("cash_in") == "deghest_buy"
    assert rate_types.default_for("invoice", contract_kind="bank") == "maib_sell"
    assert rate_types.default_for("invoice", contract_kind="cash") == "deghest_sell"
    # Documentele dilerului iau singure cursul lui.
    assert rate_types.default_for("receipt", partner_id=accent.id) == f"dealer_{accent.id}"
    assert rate_types.default_for("receipt", partner_id=client.id) == "maib_sell"
    with pytest.raises(BusinessError):
        rate_types.save_rules([{"doc_type": "invoice", "contract": "", "rate_type": "inventat"}])
    with pytest.raises(BusinessError, match="toate documentele"):
        rate_types.save_rules([{"doc_type": "invoice", "contract": "", "rate_type": "bnm"}])


def test_goods_document_takes_the_rate_of_its_type(rates, vendor, make_doc, product):
    doc = make_doc("receipt", vendor, DAY, [(product, "2", "100", "20")])
    doc.currency, doc.rate_type = "USD", "maib_sell"
    doc.save()
    post_document(doc)
    doc.refresh_from_db()
    assert (doc.rate, doc.rate_type, doc.rate_manual, doc.total) == (Decimal("17.8000"), "maib_sell", False, Decimal("3560.00"))


def test_document_without_a_type_takes_the_default_one(accent, make_doc, product):
    doc = make_doc("receipt", accent, DAY, [(product, "1", "100", "20")])
    doc.currency = "USD"
    doc.save()
    post_document(doc)
    doc.refresh_from_db()
    assert (doc.rate_type, doc.rate) == (f"dealer_{accent.id}", Decimal("18.4500"))


def test_money_document_takes_the_rate_of_its_type(rates, company, client, till):
    doc = Document.objects.create(company=company, doc_type="cash_in", date=DAY, money_account=till, partner=client,
                                  currency="USD", amount_currency=Decimal("100"), rate_type="deghest_buy")
    post_document(doc)
    doc.refresh_from_db()
    assert (doc.rate, doc.total, doc.rate_type) == (Decimal("17.5500"), Decimal("1755.00"), "deghest_buy")


def test_money_document_keeps_the_rate_written_by_hand(rates, company, client, till):
    doc = Document.objects.create(company=company, doc_type="cash_in", date=DAY, money_account=till, partner=client,
                                  currency="USD", amount_currency=Decimal("100"), rate_type="manual", rate=Decimal("18.20"))
    post_document(doc)
    doc.refresh_from_db()
    assert (doc.rate, doc.total, doc.rate_manual) == (Decimal("18.2000"), Decimal("1820.00"), True)
    empty = Document.objects.create(company=company, doc_type="cash_in", date=DAY, money_account=till, partner=client,
                                    currency="USD", amount_currency=Decimal("100"), rate_type="manual")
    with pytest.raises(BusinessError, match="cursul"):
        post_document(empty)


def test_type_without_a_rate_on_that_day_is_refused(rates, company, client, till):
    doc = Document.objects.create(company=company, doc_type="cash_in", date=DAY - timedelta(days=40), money_account=till, partner=client,
                                  currency="USD", amount_currency=Decimal("100"), rate_type="maib_sell")
    with pytest.raises(BusinessError, match="maib vinde"):
        post_document(doc)


def test_expense_on_invoice_takes_its_own_rate_type(rates, invoice):
    from documents.details import clean
    from documents.services import expense_of

    kept = clean({"exp_rate_type": "deghest_sell", "exp_rate": "18.3"})
    assert kept == {"exp_rate_type": "deghest_sell", "exp_rate": "18.3000"}
    doc = invoice(DAY, "1", "100", post=False)
    doc.details = {"exp_partner": doc.partner_id, "exp_amount": "10.00", "exp_currency": "USD", "exp_rate_type": "deghest_sell"}
    assert expense_of(doc)["rate"] == Decimal("17.7000") and expense_of(doc)["rate_type"] == "deghest_sell"
    doc.details = {**doc.details, "exp_rate_type": "manual", "exp_rate": "18.3000"}
    assert expense_of(doc)["total"] == Decimal("183.00")


def test_api_gives_the_day_table_and_saves_the_settings(accent, company, client, till):
    admin, seller = api_for(user_with_role("admin_rates", "admin")), api_for(user_with_role("seller_rates", "seller"))
    table = seller.get(f"/api/rate-types/day/?date={DAY.isoformat()}").json()
    keys = [row["key"] for row in table["types"]]
    assert "maib_sell" in keys and "victoriabank_sell" not in keys and keys[-1] == "manual"
    assert table["rates"]["USD"]["maib_sell"] == "17.8000" and table["rates"]["USD"][f"dealer_{accent.id}"] == "18.4500"
    assert table["dealers"] == [accent.id]
    assert seller.put("/api/rate-types/", {"types": []}, format="json").status_code in (400, 403)
    saved = admin.put("/api/rate-types/", {
        "types": [{"key": "victoriabank_sell", "visible": True}],
        "rules": [{"doc_type": "", "contract": "", "rate_type": "maib_sell"}],
    }, format="json")
    assert saved.status_code == 200, saved.data
    assert saved.json()["rules"][0]["rate_type"] == "maib_sell"
    body = {"company": company.id, "doc_type": "cash_out", "date": DAY.isoformat(), "partner": client.id, "money_account": till.id,
            "currency": "USD", "amount_currency": "20"}
    draft = admin.post("/api/documents/", body, format="json")
    assert draft.status_code == 201, draft.data
    assert (draft.data["rate_type"], draft.data["rate"], draft.data["total"]) == ("maib_sell", "17.8000", "356.00")
    changed = admin.put(f"/api/documents/{draft.data['id']}/", {**body, "rate_type": "manual", "rate": "18.2"}, format="json")
    assert (changed.data["rate"], changed.data["total"], changed.data["rate_manual"]) == ("18.2000", "364.00", True)


def test_old_manual_flag_still_means_a_rate_written_by_hand(rates, company, client, till):
    api = api_for(user_with_role("admin_old", "admin"))
    body = {"company": company.id, "doc_type": "cash_out", "date": DAY.isoformat(), "partner": client.id, "money_account": till.id,
            "currency": "USD", "amount_currency": "20", "rate_manual": True, "rate": "18.2"}
    draft = api.post("/api/documents/", body, format="json")
    assert (draft.data["rate_type"], draft.data["total"]) == ("manual", "364.00")
    back = api.put(f"/api/documents/{draft.data['id']}/", {**body, "rate_manual": False}, format="json")
    assert (back.data["rate_type"], back.data["rate"], back.data["total"]) == ("bnm", "17.5000", "350.00")


def test_print_and_document_say_which_rate_was_used(company, warehouse, vendor, product):
    from documents.models import Document
    from printing.services import render_document

    doc = Document.objects.create(company=company, doc_type="cash_out", date=D1, partner=vendor, total=Decimal("1831.75"),
                                  currency="USD", amount_currency=Decimal("100"), rate=Decimal("18.3175"), rate_type="manual")
    page = render_document(doc)
    assert "1 USD = 18,3175" in page and "scris de mână" in page
    assert DocumentSerializer(doc).data["rate_name"] == "scris de mână"
    lei = Document.objects.create(company=company, doc_type="cash_out", date=D1, partner=vendor, total=Decimal("50"))
    assert "Curs" not in render_document(lei) and DocumentSerializer(lei).data["rate_name"] == ""
