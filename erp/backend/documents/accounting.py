"""Harta contabila a legaturii cu 1C: la ce conturi merge o intrare („Приходная налоговая накладная”) si o vanzare
(„Расходная налоговая накладная”), ce inregistrari ar trebui sa faca 1C si compararea cu ce a scris de fapt.

Conturile vanzarii vin din ce foloseste contabilul in baza reala (profilul din docs/1c-info, anul 2026):
221.1 / 611.2 venitul, 711.2 / 217.1 costul, 221.1 / 534.2 TVA.

In 1C documentul are in antet contul furnizorului (СчетПоставщика, de obicei 521.1), contul de debit implicit
(СчетТМЦпоУм: 217.1 la marfa, 713.9 la servicii) si contul de TVA (СчетНДС, 534.2), iar pe fiecare rand contul lui
(СчетТМЦ). In DM ele se aleg dintr-o schema contabila sau se scriu de mana; pe rand se poate pune alt cont de debit.
"""
import re
from decimal import Decimal

from accounts.models import SecuritySetting
from core.exceptions import BusinessError

KEY = "accounting_schemes"
ACCOUNT = re.compile(r"\d{3}(\.\d{1,2}){0,2}")
FIELDS = ("supplier", "debit", "vat")
DEFAULTS = [
    {"name": "Marfă", "supplier": "521.1", "debit": "217.1", "vat": "534.2"},
    {"name": "Servicii", "supplier": "521.1", "debit": "713.9", "vat": "534.2"},
]
# Conturile de stocuri: randul are produsul si depozitul, cum le scrie DM in 1C.
STOCK_PREFIXES = ("21",)
MAX_SCHEMES = 30
# Vanzarea: contul cumparatorului, al venitului, al costului, al marfii si al TVA.
SALE_KEY = "sale_schemes"
SALE_FIELDS = ("buyer", "revenue", "cost", "goods", "vat")
SALE_LABELS = ("Contul cumpărătorului", "Contul de venit", "Contul de cost", "Contul mărfii", "Contul de TVA")
SALE_DEFAULTS = [{"name": "Marfă", "buyer": "221.1", "revenue": "611.2", "cost": "711.2", "goods": "217.1", "vat": "534.2"}]
# Documentul din 1C in care ajunge fiecare tip de document din DM.
ONEC_DOCUMENTS = {"invoice": "РасхНалоговаяНакладная", "receipt": "ПрихНалоговаяНакладная"}
CENT = Decimal("0.01")


def check_account(value, what="Contul"):
    value = str(value or "").strip()
    if value and not ACCOUNT.fullmatch(value):
        raise BusinessError(f"{what} se scrie ca 217.1 sau 713.9.")
    return value


def schemes():
    saved = SecuritySetting.get(KEY)
    return saved if saved else [dict(row) for row in DEFAULTS]


def save_schemes(rows):
    if not isinstance(rows, list) or not rows or len(rows) > MAX_SCHEMES:
        raise BusinessError(f"Trebuie să rămână cel puțin o schemă contabilă și cel mult {MAX_SCHEMES}.")
    clean, names = [], set()
    for row in rows:
        name = str(row.get("name") or "").strip()[:40] if isinstance(row, dict) else ""
        if not name:
            raise BusinessError("Fiecare schemă contabilă are nevoie de un nume.")
        if name.lower() in names:
            raise BusinessError(f"Schema „{name}” apare de două ori.")
        names.add(name.lower())
        item = {"name": name}
        for field, label in zip(FIELDS, ("Contul furnizorului", "Contul de debit", "Contul de TVA")):
            item[field] = check_account(row.get(field), label)
            if not item[field]:
                raise BusinessError(f"Completează toate cele trei conturi la schema „{name}”.")
        clean.append(item)
    SecuritySetting.put(KEY, clean)
    return clean


def of_document(doc):
    """Conturile documentului: cele alese pe el, altfel cele din prima schema (cea de marfa)."""
    details = doc.details or {}
    base = schemes()[0]
    return {field: details.get(f"acc_{field}") or base[field] for field in FIELDS}


def line_account(line, accounts):
    return line.account or accounts["debit"]


def is_stock(account):
    return account.startswith(STOCK_PREFIXES)


def _save(key, rows, fields, labels):
    if not isinstance(rows, list) or not rows or len(rows) > MAX_SCHEMES:
        raise BusinessError(f"Trebuie să rămână cel puțin o schemă contabilă și cel mult {MAX_SCHEMES}.")
    clean, names = [], set()
    for row in rows:
        name = str(row.get("name") or "").strip()[:40] if isinstance(row, dict) else ""
        if not name:
            raise BusinessError("Fiecare schemă contabilă are nevoie de un nume.")
        if name.lower() in names:
            raise BusinessError(f"Schema „{name}” apare de două ori.")
        names.add(name.lower())
        item = {"name": name}
        for field, label in zip(fields, labels):
            item[field] = check_account(row.get(field), label)
            if not item[field]:
                raise BusinessError(f"Completează toate conturile la schema „{name}”.")
        clean.append(item)
    SecuritySetting.put(key, clean)
    return clean


def sale_schemes():
    saved = SecuritySetting.get(SALE_KEY)
    return saved if saved else [dict(row) for row in SALE_DEFAULTS]


def save_sale_schemes(rows):
    return _save(SALE_KEY, rows, SALE_FIELDS, SALE_LABELS)


def of_sale(doc):
    """Conturile vanzarii: cele alese pe document, altfel cele din prima schema de vanzare."""
    details = doc.details or {}
    base = sale_schemes()[0]
    return {field: details.get(f"sale_{field}") or base[field] for field in SALE_FIELDS}


def _add(rows, debit, credit, amount, what, qty=None):
    row = rows.setdefault((debit, credit), {"debit": debit, "credit": credit, "amount": Decimal("0.00"), "qty": None, "what": what})
    if amount is None:
        row["amount"] = None
    elif row["amount"] is not None:
        row["amount"] += amount
    if qty is not None:
        row["qty"] = (row["qty"] or Decimal("0")) + qty


def expected_entries(doc):
    """Ce inregistrari face 1C la acest document, adunate pe perechea debit / credit, dupa regulile din configuratie.

    Vanzarea: TVA pe contul cumparatorului, venitul fara TVA pe fiecare rand, apoi costul marfii. Costul il calculeaza 1C
    din soldul lui (cost mediu), deci suma lui nu se stie dinainte: se da cantitatea si, ca reper, costul din DM.
    Intrarea: TVA pe contul furnizorului si fiecare rand, fara TVA, pe contul lui."""
    rows = {}
    lines = list(doc.lines.select_related("product"))
    vat = sum((line.vat_amount for line in lines), Decimal("0.00"))
    if doc.doc_type == "invoice":
        accounts = of_sale(doc)
        if vat:
            _add(rows, accounts["buyer"], accounts["vat"], vat, "TVA")
        goods = [line for line in lines if line.product.kind != "service"]
        for line in lines:
            _add(rows, accounts["buyer"], accounts["revenue"], line.amount, "Venit")
        if goods:
            _add(rows, accounts["cost"], accounts["goods"], None, "Costul mărfii", sum((line.qty for line in goods), Decimal("0")))
            rows[(accounts["cost"], accounts["goods"])]["dm_cost"] = _dm_cost(doc)
    else:
        accounts = of_document(doc)
        if vat:
            _add(rows, accounts["vat"], accounts["supplier"], vat, "TVA")
        for line in lines:
            account = line_account(line, accounts)
            _add(rows, account, accounts["supplier"], line.amount, "Marfă" if is_stock(account) else "Cheltuială",
                 line.qty if is_stock(account) else None)
    return list(rows.values())


def _dm_cost(doc):
    """Costul marfii vandute, asa cum il stie DM (pe loturi), fara TVA; None cat timp documentul e ciorna."""
    from stock.models import StockMove

    moves = StockMove.objects.filter(document=doc)
    if not moves.exists():
        return None
    return -sum((move.cost for move in moves), Decimal("0.00"))


def compare(expected, actual):
    """Diferentele dintre ce astepta DM si ce a scris 1C, ca propozitii. Lista goala inseamna ca se potrivesc.

    `actual`: inregistrarile citite din 1C, [{debit, credit, amount, qty}], cate una pe fiecare rand al documentului."""
    found = {}
    for row in actual:
        key = (row["debit"], row["credit"])
        slot = found.setdefault(key, {"amount": Decimal("0.00"), "qty": Decimal("0")})
        slot["amount"] += Decimal(str(row.get("amount") or 0))
        slot["qty"] += Decimal(str(row.get("qty") or 0))
    problems = []
    for row in expected:
        key = (row["debit"], row["credit"])
        name = f"{row['debit']} / {row['credit']}"
        got = found.pop(key, None)
        if got is None:
            problems.append(f"{name} ({row['what']}) lipsește din 1C.")
            continue
        if row["amount"] is not None and abs(got["amount"] - row["amount"]) > CENT:
            problems.append(f"{name}: în 1C suma este {got['amount']:.2f}, iar DM aștepta {row['amount']:.2f}.")
        if row["qty"] is not None and got["qty"] != row["qty"]:
            problems.append(f"{name}: în 1C altă cantitate ({got['qty'].normalize():f}) decât în DM ({row['qty'].normalize():f}).")
    for (debit, credit), got in found.items():
        problems.append(f"{debit} / {credit} este în 1C în plus ({got['amount']:.2f}); DM nu o aștepta.")
    return problems
