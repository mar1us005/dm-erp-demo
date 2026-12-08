"""Curatarea datelor suplimentare ale documentului (documents.details.clean): fiecare fel de camp, cu valorile bune
pastrate in forma lor si cu mesajul de eroare pentru cele gresite. Fixeaza comportamentul inainte de orice rescriere."""
import pytest

from core.exceptions import BusinessError
from documents.details import clean


def test_text_is_trimmed_and_cut():
    assert clean({"carrier": "  Trans SRL  ", "original_number": "x" * 50}) == {"carrier": "Trans SRL", "original_number": "x" * 30}


def test_empty_values_and_unknown_keys_are_dropped():
    assert clean({"carrier": "", "driver": None, "in_hand": False, "nimic": "x", "costs": []}) == {}


def test_dates_are_iso_or_refused():
    assert clean({"proxy_date": "2026-11-21"}) == {"proxy_date": "2026-11-21"}
    with pytest.raises(BusinessError, match="Data din datele suplimentare"):
        clean({"proxy_date": "21.11.2026"})


def test_flags_and_choices():
    assert clean({"in_hand": "da", "delivery": "pickup"}) == {"in_hand": True, "delivery": "pickup"}
    with pytest.raises(BusinessError, match="Valoare necunoscută"):
        clean({"delivery": "drona"})


def test_extra_expense_fields():
    data = clean({"exp_partner": "7", "exp_amount": "12.5", "exp_rate": "17.5", "exp_currency": "USD",
                  "exp_rate_manual": 1, "exp_note": " transport ", "onec_manual": "da"})
    assert data == {"exp_partner": 7, "exp_amount": "12.50", "exp_rate": "17.5000", "exp_currency": "USD",
                    "exp_rate_manual": True, "exp_note": "transport", "onec_manual": True}
    assert clean({"exp_amount": "0"}) == {}


@pytest.mark.parametrize(("data", "message"), [
    ({"exp_partner": "abc"}, "Agentul cheltuielii"),
    ({"exp_amount": "abc"}, "Suma cheltuielii adiționale nu este un număr"),
    ({"exp_amount": "-1"}, "nu poate fi negativă"),
    ({"exp_rate": "abc"}, "Cursul cheltuielii"),
    ({"exp_currency": "RUB"}, "lei, USD sau EUR"),
    ({"original_total": "abc"}, "Suma de pe factură"),
    ({"boxes": "2.5"}, "Numărul de cutii"),
])
def test_wrong_values_say_what_is_wrong(data, message):
    with pytest.raises(BusinessError, match=message):
        clean(data)


def test_money_numbers_and_schemes():
    data = clean({"original_total": "100", "original_vat": "16.666", "boxes": "3", "acc_scheme": " x " * 30, "sale_scheme": "Retail"})
    assert data["original_total"] == "100.00" and data["original_vat"] == "16.67" and data["boxes"] == 3
    assert len(data["acc_scheme"]) == 40 and data["sale_scheme"] == "Retail"
    assert clean({"boxes": "0"}) == {}


def test_not_a_dict_is_refused():
    with pytest.raises(BusinessError, match="nu au forma așteptată"):
        clean(["x"])
