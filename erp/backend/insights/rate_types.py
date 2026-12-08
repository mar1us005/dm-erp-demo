"""Tipurile de curs, ca in TN („Типы курсов”), dar cu cursurile pe care DM le aduna singur.

Nomenclatorul nu se scrie de mana: are cursul oficial BNM, cate un curs „cumpără” si unul „vinde” pentru fiecare banca
citita de pe curs.md (maib, Deghest si restul) si cursul fiecarui diler (Accent, Ultra), calculat pe fiecare zi din
bilantul lui. Omul alege doar care se vad in documente, in ce ordine si cu ce prescurtare.

Fiecare document cu valuta tine tipul de curs ales; cursul zilei se ia de aici. „Cursul implicit” spune ce tip
primeste un document nou, dupa felul lui si dupa contract (ca „Связь типов обменных курсов с документами”).
"""
import datetime as dt
from decimal import Decimal

from accounts.models import SecuritySetting
from core.exceptions import BusinessError

from .models import BankRate

KEY = "rate_types"
RULES_KEY = "rate_rules"
MANUAL = "manual"
BNM = "bnm"
CODES = ("USD", "EUR")
FOUR = Decimal("0.0001")
# Un curs mai vechi de atat nu mai tine loc de cursul zilei.
STALE_DAYS = 10
# Bancile firmei: se vad de la inceput. Celelalte banci de pe curs.md stau ascunse pana le bifeaza cineva.
OWN_BANKS = ("maib", "deghest")
SIDES = (("buy", "cumpără", "C"), ("sell", "vinde", "V"))
# Documentele pentru care se poate alege un curs implicit, cu numele din meniuri.
RULE_DOCS = (
    ("receipt", "Intrare marfă"), ("vendor_return", "Retur la furnizor"), ("invoice", "Factură"), ("client_return", "Retur de la client"),
    ("offer", "Ofertă"), ("proforma", "Cont de plată"), ("reservation", "Rezervare"), ("cash_in", "Încasare"), ("cash_out", "Plată"),
    ("money_move", "Transfer între conturi"), ("sale_expense", "Cheltuială pe factură"), ("price", "Prețuri în valută pe vânzare"),
)
CONTRACTS = ("", "bank", "cash")
DEFAULT_RULES = [{"doc_type": "", "contract": "", "rate_type": BNM}]


def slug(name):
    return "".join(ch for ch in str(name).lower() if ch.isalnum())


def _banks():
    """Bancile si casele de schimb citite vreodata de pe curs.md: {slug: nume}. Casele Deghest sunt una singura."""
    found = {"maib": "maib", "deghest": "Deghest"}
    for name in BankRate.objects.order_by("name").values_list("name", flat=True).distinct():
        key = "deghest" if "deghest" in name.lower() else slug(name)
        if key:
            found.setdefault(key, name)
    return found


def _dealers():
    from reconcile import dealer

    return dealer.dealers()


def catalog():
    """Toate tipurile de curs care exista, cu cele folosite de firma in fata: BNM, bancile firmei, dilerii, apoi
    celelalte banci de pe curs.md."""
    banks = _banks()

    def of_bank(bank):
        return [{"key": f"{bank}_{side}", "name": f"{banks[bank]} {word}", "short": f"{banks[bank][:5]} {letter}", "kind": "bank"}
                for side, word, letter in SIDES]

    rows = [{"key": BNM, "name": "BNM (oficial)", "short": "BNM", "kind": "bnm"}]
    for bank in OWN_BANKS:
        rows += of_bank(bank)
    for row in _dealers():
        rows.append({"key": f"dealer_{row['partner']}", "name": f"Curs {row['label']}", "short": row["label"][:8], "kind": "dealer"})
    for bank in sorted(key for key in banks if key not in OWN_BANKS):
        rows += of_bank(bank)
    return rows


def _shown_at_start(row):
    return row["kind"] != "bank" or row["key"].rsplit("_", 1)[0] in OWN_BANKS


def types():
    """Nomenclatorul: fiecare tip cu numele, prescurtarea si daca se vede in documente, in ordinea aleasa."""
    rows = {row["key"]: row for row in catalog()}
    saved = [item for item in (SecuritySetting.get(KEY) or []) if item.get("key") in rows]
    result, used = [], set()
    for item in saved:
        row = rows[item["key"]]
        used.add(row["key"])
        result.append({**row, "short": item.get("short") or row["short"], "visible": row["key"] == BNM or bool(item.get("visible"))})
    for key, row in rows.items():
        if key not in used:
            result.append({**row, "visible": _shown_at_start(row)})
    return result


def save_types(rows):
    """Ordinea, prescurtarea si vizibilitatea. Cursul oficial ramane mereu vizibil."""
    if not isinstance(rows, list):
        raise BusinessError("Lista tipurilor de curs nu are forma așteptată.")
    known, clean, seen = {row["key"] for row in catalog()}, [], set()
    for row in rows:
        key = row.get("key") if isinstance(row, dict) else None
        if key not in known:
            raise BusinessError("Tip de curs necunoscut. Reîncarcă lista și încearcă din nou.")
        if key in seen:
            continue
        seen.add(key)
        clean.append({"key": key, "visible": key == BNM or bool(row.get("visible")), "short": str(row.get("short") or "").strip()[:8]})
    SecuritySetting.put(KEY, clean)
    return types()


def name_of(key):
    if key == MANUAL:
        return "scris de mână"
    return next((row["name"] for row in catalog() if row["key"] == key), key)


def _bank_value(key, currency, day):
    bank, side = key.rsplit("_", 1)
    if side not in ("buy", "sell"):
        return None
    rows = BankRate.objects.filter(code=currency, date__lte=day, date__gte=day - dt.timedelta(days=STALE_DAYS)).order_by("-date", "id")
    for row in rows:
        own = "deghest" if "deghest" in row.name.lower() else slug(row.name)
        if own == bank and getattr(row, side) is not None:
            return getattr(row, side)
    return None


def value(key, currency, day):
    """Lei pentru o unitate de valuta, la tipul de curs dat, in ziua data: ultimul curs cunoscut pana atunci.
    None daca tipul nu are curs pentru acea zi."""
    if not currency or currency == "MDL":
        return Decimal("1")
    if key == BNM:
        from .rates import rate_for

        found = rate_for(currency, day)
    elif key.startswith("dealer_"):
        from reconcile import dealer

        try:
            partner = int(key.split("_", 1)[1])
        except ValueError:
            return None
        if partner not in [row["partner"] for row in _dealers()]:
            return None
        found = dealer.rate_on_day(partner, currency, day)[0]
    elif "_" in key:
        found = _bank_value(key, currency, day)
    else:
        found = None
    return Decimal(found).quantize(FOUR) if found is not None else None


def rules():
    return SecuritySetting.get(RULES_KEY) or [dict(row) for row in DEFAULT_RULES]


def save_rules(rows):
    """Cursul implicit: pentru toate documentele, apoi exceptii dupa felul documentului si dupa contract."""
    if not isinstance(rows, list) or len(rows) > 60:
        raise BusinessError("Lista cursurilor implicite nu are forma așteptată.")
    known, docs = {row["key"] for row in catalog()}, {code for code, _ in RULE_DOCS}
    clean, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            raise BusinessError("Lista cursurilor implicite nu are forma așteptată.")
        doc_type, contract, rate_type = row.get("doc_type") or "", row.get("contract") or "", row.get("rate_type")
        if doc_type not in docs and doc_type != "":
            raise BusinessError("Fel de document necunoscut în cursul implicit.")
        if contract not in CONTRACTS:
            raise BusinessError("Felul contractului poate fi bancă sau numerar.")
        if rate_type not in known:
            raise BusinessError("Alege tipul de curs din listă.")
        if (doc_type, contract) in seen:
            raise BusinessError("Aceeași regulă apare de două ori în cursul implicit.")
        seen.add((doc_type, contract))
        clean.append({"doc_type": doc_type, "contract": contract, "rate_type": rate_type})
    if ("", "") not in seen:
        raise BusinessError("Păstrează rândul „toate documentele”: de acolo se ia cursul când nu există o excepție.")
    SecuritySetting.put(RULES_KEY, clean)
    return rules()


def default_for(doc_type, partner_id=None, contract_kind=""):
    """Tipul de curs al unui document nou. Documentele unui diler iau cursul lui; altfel regula cea mai apropiata:
    felul documentului cu felul contractului, apoi doar felul documentului, apoi „toate documentele”."""
    if partner_id and doc_type != "price" and any(row["partner"] == partner_id for row in _dealers()):
        return f"dealer_{partner_id}"
    best, score = BNM, -1
    for row in rules():
        if row["doc_type"] not in ("", doc_type) or row["contract"] not in ("", contract_kind or ""):
            continue
        points = (2 if row["doc_type"] else 0) + (1 if row["contract"] else 0)
        if points > score:
            best, score = row["rate_type"], points
    return best


def apply(doc, strict=True):
    """Pune pe document tipul de curs si cursul zilei lui. Cursul scris de mana ramane cum e."""
    currency = doc.currency or "MDL"
    key = doc.rate_type or (MANUAL if doc.rate_manual else "")
    if not key:
        key = default_for(doc.doc_type, doc.partner_id, doc.contract.kind if doc.contract_id else "")
    if key == MANUAL:
        if not doc.rate or doc.rate <= 0:
            raise BusinessError("Scrie cursul sau alege alt tip de curs.")
        doc.rate_type, doc.rate_manual = MANUAL, True
        return doc
    rate = value(key, currency, doc.date)
    if rate is None and strict:
        raise BusinessError(
            f"Nu găsesc cursul {currency} „{name_of(key)}” pentru {doc.date:%d.%m.%Y}. Alege alt tip de curs sau scrie cursul de mână."
        )
    doc.rate_type, doc.rate_manual, doc.rate = key, False, rate
    return doc


def day_table(day):
    """Ce ii trebuie unui document deschis: tipurile vizibile, cursul fiecaruia in acea zi si cursul implicit."""
    shown = [row for row in types() if row["visible"]]
    rates = {}
    for code in CODES:
        rates[code] = {}
        for row in shown:
            found = value(row["key"], code, day)
            if found is not None:
                rates[code][row["key"]] = f"{found:.4f}"
    return {
        "date": day.isoformat(),
        "types": [{"key": row["key"], "name": row["name"], "short": row["short"]} for row in shown]
        + [{"key": MANUAL, "name": "Scris de mână", "short": "man."}],
        "rates": rates, "rules": rules(), "dealers": [row["partner"] for row in _dealers()],
    }


def settings_table():
    """Ecranul „Tipuri de curs”: tot nomenclatorul cu cursul de azi, regulile si documentele din reguli."""
    today = dt.date.today()
    rows = []
    for row in types():
        found = {code: value(row["key"], code, today) for code in CODES}
        rows.append({**row, "today": {code: None if rate is None else f"{rate:.4f}" for code, rate in found.items()}})
    return {"types": rows, "rules": rules(), "docs": [{"code": code, "title": title} for code, title in RULE_DOCS]}
