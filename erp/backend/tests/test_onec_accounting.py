"""Harta contabila: conturile unei vanzari, inregistrarile asteptate in 1C si compararea cu ce a scris 1C."""
from decimal import Decimal

import pytest

from documents import accounting
from documents.services import post_document

from .conftest import D1, D2
from .helpers import api_for, user_with_role


def sold(invoice, qty, price):
    """Factura cu TVA 20% inclus in pret, inregistrata."""
    doc = invoice(D2, qty, price, post=False)
    doc.lines.update(vat_rate=Decimal("20"))
    post_document(doc)
    doc.refresh_from_db()
    return doc


def pairs(entries):
    return {(row["debit"], row["credit"]): row for row in entries}


def test_sale_accounts_come_from_the_scheme_and_from_the_document(invoice, receipt):
    receipt(D1, "10", "60")
    doc = invoice(D2, "2", "120")
    assert accounting.of_sale(doc) == {"buyer": "221.1", "revenue": "611.2", "cost": "711.2", "goods": "217.1", "vat": "534.2"}
    doc.details = {"sale_revenue": "611.3"}
    assert accounting.of_sale(doc)["revenue"] == "611.3"
    saved = accounting.save_sale_schemes([{"name": "Marfă", "buyer": "221.1", "revenue": "611.1", "cost": "711.1", "goods": "217.1", "vat": "534.2"}])
    assert accounting.sale_schemes() == saved
    doc.details = {}
    assert accounting.of_sale(doc)["cost"] == "711.1"
    with pytest.raises(Exception, match="217.1 sau 713.9"):
        accounting.save_sale_schemes([{"name": "X", "buyer": "abc", "revenue": "611.2", "cost": "711.2", "goods": "217.1", "vat": "534.2"}])


def test_sale_is_expected_as_vat_revenue_and_cost(invoice, receipt):
    receipt(D1, "10", "60")
    doc = sold(invoice, "2", "120")  # 240 cu TVA: 200 + 40
    rows = pairs(accounting.expected_entries(doc))
    assert rows[("221.1", "534.2")]["amount"] == Decimal("40.00")
    assert rows[("221.1", "611.2")]["amount"] == Decimal("200.00")
    cost = rows[("711.2", "217.1")]
    # Costul il calculeaza 1C din soldul lui: DM spune doar cantitatea si costul lui, ca reper.
    assert cost["amount"] is None and cost["qty"] == Decimal("2") and cost["dm_cost"] == Decimal("120.00")


def test_purchase_is_expected_per_line_account(receipt, make_doc, vendor, product):
    doc = make_doc("receipt", vendor, D1, [(product, "5", "120")])  # 600 cu TVA: 500 + 100
    doc.lines.update(vat_rate=Decimal("20"))
    post_document(doc)
    doc.refresh_from_db()
    rows = pairs(accounting.expected_entries(doc))
    assert rows[("534.2", "521.1")]["amount"] == Decimal("100.00")
    assert rows[("217.1", "521.1")]["amount"] == Decimal("500.00") and rows[("217.1", "521.1")]["qty"] == Decimal("5")
    # Un rand pe cont de cheltuieli nu are cantitate.
    line = doc.lines.first()
    line.account = "713.9"
    line.save()
    rows = pairs(accounting.expected_entries(doc))
    assert rows[("713.9", "521.1")]["amount"] == Decimal("500.00") and rows[("713.9", "521.1")]["qty"] is None


def test_compare_finds_missing_extra_and_different_amounts(invoice, receipt):
    receipt(D1, "10", "60")
    doc = sold(invoice, "2", "120")
    expected = accounting.expected_entries(doc)
    same = [
        {"debit": "221.1", "credit": "534.2", "amount": 40.0, "qty": 0},
        {"debit": "221.1", "credit": "611.2", "amount": 120.0, "qty": 0}, {"debit": "221.1", "credit": "611.2", "amount": 80.0, "qty": 0},
        {"debit": "711.2", "credit": "217.1", "amount": 99.5, "qty": 2},
    ]
    assert accounting.compare(expected, same) == []
    wrong = [
        {"debit": "221.1", "credit": "534.2", "amount": 40.0, "qty": 0},
        {"debit": "221.1", "credit": "611.1", "amount": 200.0, "qty": 0},
        {"debit": "711.2", "credit": "217.1", "amount": 99.5, "qty": 1},
    ]
    problems = accounting.compare(expected, wrong)
    assert any("221.1 / 611.2" in text and "lipsește" in text for text in problems)
    assert any("221.1 / 611.1" in text and "în plus" in text for text in problems)
    assert any("711.2 / 217.1" in text and "cantitate" in text for text in problems)


def test_document_shows_what_1c_would_post(invoice, receipt):
    receipt(D1, "10", "60")
    doc = sold(invoice, "2", "120")
    api = api_for(user_with_role("sef", "admin"))
    data = api.get(f"/api/documents/{doc.pk}/postings/").data
    assert data["document"] == "РасхНалоговаяНакладная" and len(data["expected"]) == 3
    assert data["state"] == "nu a plecat" and data["actual"] is None
    # Un transfer nu pleaca in 1C: nu are ce arata.
    seller = api_for(user_with_role("vio", "seller"))
    assert seller.get(f"/api/documents/{doc.pk}/postings/").status_code == 403


def test_sale_accounts_are_kept_in_the_document_details():
    from documents.details import clean

    assert clean({"sale_revenue": " 611.3 ", "sale_scheme": "Servicii", "sale_other": "x"}) == {"sale_revenue": "611.3", "sale_scheme": "Servicii"}
    with pytest.raises(Exception, match="217.1 sau 713.9"):
        clean({"sale_buyer": "abc"})
