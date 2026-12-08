"""Datele de pe filele „Date suplimentare” si „Document”, ca in TN. Se pastreaza in Document.details."""
from datetime import date as Date
from decimal import Decimal, InvalidOperation

from core.exceptions import BusinessError

TEXT = {
    # Documentul original al furnizorului (la intrare).
    "original_series": 20, "original_number": 30,
    # Tipul de curs ales pe documentul in valuta: bnm, maib_sell, deghest_buy, dealer_<id>, manual.
    "rate_source": 30,
    # Tipul de curs al cheltuielii aditionale si cel la care se trec in lei preturile scrise in valuta.
    "exp_rate_type": 40, "price_rate_type": 40,
    # Transport si delegatie (la iesire).
    "carrier": 120, "driver": 120, "vehicle": 60, "load_place": 200, "unload_place": 200,
    "proxy_number": 30, "proxy_person": 120, "attached_docs": 200,
    # Livrare.
    "delivery_address": 250,
}
DATES = ("original_date", "proxy_date", "delivery_date")
FLAGS = ("in_hand",)  # documentul original este in mana
CHOICES = {
    "delivery": ("", "delivery", "pickup"),
    # Felul documentului furnizorului, ca in TN: factura fiscala, registrul de cumparari, aviz, act de achizitie.
    "original_kind": ("", "invoice", "purchase_book", "waybill", "purchase_act"),
}
NUMBERS = ("boxes",)
# Sumele de pe factura furnizorului, ca sa se poata compara cu documentul.
MONEY = ("original_total", "original_vat")
# Setarile contabile ale intrarii: conturile din antetul documentului 1C (vezi documents/accounting.py).
ACCOUNTS = ("acc_supplier", "acc_debit", "acc_vat")
# Conturile vanzarii, alese pe factura; ce lipseste vine din prima schema de vanzare.
ACCOUNTS += ("sale_buyer", "sale_revenue", "sale_cost", "sale_goods", "sale_vat")


# Cheltuielile pe intrare, ca „Дополнительные расходы на приобретение” din 1C: felul, cui datoram, suma in lei fara TVA.
COST_KINDS = {"transport": "Transport", "customs": "Vamă", "other": "Alte cheltuieli"}


def clean_costs(value):
    if not isinstance(value, list):
        raise BusinessError("Cheltuielile pe intrare nu au forma așteptată.")
    rows = []
    for row in value[:20]:
        if not isinstance(row, dict):
            raise BusinessError("Cheltuielile pe intrare nu au forma așteptată.")
        if row.get("kind") not in COST_KINDS:
            raise BusinessError("Alege felul cheltuielii: transport, vamă sau altă cheltuială.")
        try:
            amount = Decimal(str(row.get("amount") or 0))
            partner = int(row.get("partner") or 0)
        except (InvalidOperation, TypeError, ValueError) as error:
            raise BusinessError("Suma sau agentul cheltuielii nu sunt valide.") from error
        if amount < 0:
            raise BusinessError("Suma cheltuielii nu poate fi negativă.")
        if amount == 0 and not partner:
            continue  # rand gol, lasat in tabel
        cleaned = {"kind": row["kind"], "partner": partner, "amount": f"{amount:.2f}"}
        note = str(row.get("note") or "").strip()[:50]
        if note:
            cleaned["note"] = note
        # Randul venit dintr-o factura primita in e-Factura (efactura/costs.py): legatura ramane cat ramane randul.
        try:
            incoming = int(row.get("incoming") or 0)
        except (TypeError, ValueError):
            incoming = 0
        if incoming > 0:
            cleaned["incoming"] = incoming
        rows.append(cleaned)
    return rows


def keep_cost_links(details, before):
    """Cheia „incoming” ramane doar daca era deja pe un rand al documentului; altfel se scoate."""
    known = {row.get("incoming") for row in (before or {}).get("costs", []) if row.get("incoming")}
    for row in details.get("costs", []):
        if row.get("incoming") not in known:
            row.pop("incoming", None)
    return details


def from_incoming(incoming):
    """Datele facturii furnizorului luate din e-Factura primita."""
    return clean({
        "original_kind": "invoice", "original_series": incoming.seria, "original_number": incoming.number,
        "original_date": incoming.issued_on.isoformat() if incoming.issued_on else "",
        "original_total": incoming.total, "original_vat": incoming.vat_total,
    })


def _number(value, cast, message):
    """Valoarea convertita (int, Decimal) sau eroarea pe intelesul omului."""
    try:
        return cast(str(value) if cast is Decimal else value)
    except (InvalidOperation, TypeError, ValueError) as error:
        raise BusinessError(message) from error


def _date(_key, value):
    try:
        return Date.fromisoformat(str(value)).isoformat()
    except ValueError as error:
        raise BusinessError("Data din datele suplimentare nu este validă.") from error


def _choice(key, value):
    if value not in CHOICES[key]:
        raise BusinessError("Valoare necunoscută în datele suplimentare.")
    return value


def _account(_key, value):
    from .accounting import check_account

    return check_account(value)


def _exp_amount(_key, value):
    amount = _number(value, Decimal, "Suma cheltuielii adiționale nu este un număr.")
    if amount < 0:
        raise BusinessError("Suma cheltuielii adiționale nu poate fi negativă.")
    return f"{amount:.2f}" if amount else ""


def _exp_currency(_key, value):
    if value not in ("MDL", "USD", "EUR"):
        raise BusinessError("Valuta cheltuielii adiționale poate fi lei, USD sau EUR.")
    return value


def _boxes(_key, value):
    number = _number(value, int, "Numărul de cutii trebuie să fie un număr întreg.")
    return number if number > 0 else ""


def _text(limit):
    return lambda _key, value: str(value).strip()[:limit]


# Cum se curata fiecare cheie. O valoare curatata goala ("" sau []) nu se pastreaza.
CLEANERS = {
    **{key: _text(limit) for key, limit in TEXT.items()},
    **dict.fromkeys(DATES, _date),
    **dict.fromkeys(FLAGS, lambda _key, _value: True),
    **dict.fromkeys(CHOICES, _choice),
    **dict.fromkeys(ACCOUNTS, _account),
    "costs": lambda _key, value: clean_costs(value),
    **dict.fromkeys(("exp_partner", "exp_contract"),
                    lambda _key, value: _number(value, int, "Agentul cheltuielii adiționale nu este valid.")),
    "exp_amount": _exp_amount,
    "exp_rate": lambda _key, value: f"{_number(value, Decimal, 'Cursul cheltuielii adiționale nu este un număr.'):.4f}",
    "exp_currency": _exp_currency,
    **dict.fromkeys(("exp_rate_manual", "onec_manual"), lambda _key, _value: True),
    "exp_note": _text(200),
    **dict.fromkeys(("acc_scheme", "sale_scheme"), _text(40)),
    **dict.fromkeys(MONEY, lambda _key, value: f"{_number(value, Decimal, 'Suma de pe factură nu este un număr.'):.2f}"),
    **dict.fromkeys(NUMBERS, _boxes),
}


def clean(data):
    """Pastreaza doar cheile cunoscute, cu valori valide. Valorile goale nu se pastreaza."""
    if not isinstance(data, dict):
        raise BusinessError("Datele suplimentare nu au forma așteptată.")
    result = {}
    for key, value in data.items():
        if value in (None, "", False) or key not in CLEANERS:
            continue
        cleaned = CLEANERS[key](key, value)
        if cleaned not in ("", []):
            result[key] = cleaned
    return result
