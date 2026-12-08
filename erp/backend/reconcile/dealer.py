"""Cursurile dilerilor pe zile.

Dilerii (Accent, Ultra) tin bilantul cu noi in valuta si au cursul lor in fiecare zi. Nu se introduce de mana:
la incarcarea raportului dilerului, din fiecare linie reiese cursul (lei / valuta), iar ziua primeste media
ponderata a liniilor ei. Zilele fara operatiuni iau ultimul curs din raport; zilele pentru care raportul inca
n-a venit arata cursul implicit (maib vinde, altfel BNM), ca estimare.

Cursul dilerului se aplica singur documentelor lui din acea zi, dar numai in soldul in valuta cu dilerul:
sumele in lei, contabilitatea si 1C raman la cursul oficial. Corectia de curs a unui document este diferenta,
in valuta, dintre suma la cursul dilerului si suma la cursul implicit.
"""
import calendar
import datetime as dt
from bisect import bisect_right
from decimal import ROUND_HALF_UP, Decimal

from accounts.models import SecuritySetting
from core.exceptions import BusinessError
from insights.models import BankRate, CurrencyRate
from insights.rates import DEFAULT_BANK, display_rate
from partners.models import Contract, Partner
from settlements.models import PartnerMove

from .models import DealerRate, DocumentRate, Line, Reconciliation

KEY = "rate_dealers"
CODES = ("USD", "EUR")
EXCHANGE = "deghest"
FAR = Decimal("1.5")   # % fata de cursul implicit peste care cursul dilerului e semnalat
MAX_DEALERS = 6
LEI = "MDL"


def _q(value, places="0.01"):
    return Decimal(value).quantize(Decimal(places), rounding=ROUND_HALF_UP)


def _label(name):
    """Eticheta scurta a dilerului: primul cuvant al denumirii, fara ghilimele si forma juridica."""
    words = [w.strip("\"'„”«».,") for w in name.split()]
    words = [w for w in words if w and w.upper().strip(".") not in ("SRL", "SA", "SC", "ICS", "II", "ООО")]
    return (words[0] if words else name)[:20]


def slug(label):
    return "".join(ch for ch in label.upper() if ch.isalnum())


def _currencies(partner_ids):
    """Valutele in care fiecare diler tine bilantul: dupa contractele lui in valuta; fara niciunul, dolarul."""
    found = {}
    rows = Contract.objects.filter(partner_id__in=partner_ids, closed=False).exclude(currency=LEI).order_by("-is_main", "id")
    for partner, currency in rows.values_list("partner_id", "currency"):
        if currency not in found.setdefault(partner, []):
            found[partner].append(currency)
    return {partner: found.get(partner) or ["USD"] for partner in partner_ids}


def dealers():
    """Dilerii cu curs propriu: cei alesi in setari; pana se aleg, agentii care au trimis deja un raport."""
    saved = SecuritySetting.get(KEY)
    if saved is None:
        ids = list(Reconciliation.objects.order_by("partner_id").values_list("partner_id", flat=True).distinct())
        saved = [{"partner": pk, "label": ""} for pk in ids][:MAX_DEALERS]
    names = dict(Partner.objects.filter(id__in=[row["partner"] for row in saved]).values_list("id", "name"))
    currencies = _currencies(list(names))
    return [
        {"partner": row["partner"], "label": row["label"] or _label(names[row["partner"]]), "name": names[row["partner"]],
         "currencies": currencies[row["partner"]]}
        for row in saved if row["partner"] in names
    ]


def save_dealers(rows):
    if not isinstance(rows, list) or len(rows) > MAX_DEALERS:
        raise BusinessError(f"Se pot alege cel mult {MAX_DEALERS} dileri.")
    clean, labels = [], set()
    for row in rows:
        partner = Partner.objects.filter(pk=row.get("partner") if isinstance(row, dict) else None).first()
        if partner is None:
            raise BusinessError("Alege agentul din listă.")
        label = str(row.get("label") or "").strip()[:20] or _label(partner.name)
        if not slug(label):
            raise BusinessError("Numele scurt al dilerului trebuie să aibă litere sau cifre.")
        if slug(label) in labels or any(item["partner"] == partner.id for item in clean):
            raise BusinessError(f"„{label}” apare de două ori. Fiecare diler are numele lui scurt.")
        labels.add(slug(label))
        clean.append({"partner": partner.id, "label": label})
    SecuritySetting.put(KEY, clean)
    return dealers()


def _line_currency(line):
    contract = line.section.contract
    if contract is not None:
        return contract.currency
    upper = line.section.name.upper()
    return next((code for code in CODES if code in upper), "USD")


def rebuild(rec):
    """Cursurile pe zile ale dilerului, din liniile raportului: media ponderata cu suma in valuta a zilei."""
    groups = {}
    lines = Line.objects.filter(section__reconciliation=rec).exclude(state=Line.IGNORED).select_related("section__contract")
    for line in lines:
        lei = line.lei if line.lei is not None else line.dm_lei
        if not line.rate or not line.amount or not lei:
            continue
        groups.setdefault((_line_currency(line), line.date), []).append((abs(lei), abs(line.amount), line.rate))
    # Raportul nou inlocuieste tot ce se stia despre perioada lui.
    DealerRate.objects.filter(partner=rec.partner, date__gte=rec.date_from, date__lte=rec.date_to).delete()
    DealerRate.objects.filter(reconciliation=rec).delete()
    DealerRate.objects.bulk_create([
        DealerRate(
            partner=rec.partner, reconciliation=rec, currency=currency, date=day,
            rate=_q(sum(lei for lei, _, _ in items) / sum(amount for _, amount, _ in items), "0.0001"),
            amount=sum(amount for _, amount, _ in items), count=len(items),
            low=min(rate for _, _, rate in items), high=max(rate for _, _, rate in items),
        )
        for (currency, day), items in groups.items()
    ])


class Lookup:
    """Cursul unui diler intr-o zi, fara o interogare pentru fiecare zi."""

    def __init__(self, partner_ids):
        self.rows, self.dates, self.periods, self.defaults = {}, {}, {}, {}
        for row in DealerRate.objects.filter(partner_id__in=partner_ids).order_by("date"):
            self.rows.setdefault((row.partner_id, row.currency), []).append(row)
        for key, rows in self.rows.items():
            self.dates[key] = [row.date for row in rows]
        periods = Reconciliation.objects.filter(partner_id__in=partner_ids).values_list("partner_id", "date_from", "date_to")
        for partner, start, end in periods:
            self.periods.setdefault(partner, []).append((start, end))

    def has(self, partner, currency=None):
        return any(key[0] == partner and currency in (None, key[1]) for key in self.rows)

    def covered(self, partner, day):
        return any(start <= day <= end for start, end in self.periods.get(partner, ()))

    def last(self, partner, currency, day):
        """Ultimul curs din raport pana in ziua data (inclusiv)."""
        key = (partner, currency)
        at = bisect_right(self.dates.get(key, []), day)
        return self.rows[key][at - 1] if at else None

    def default(self, currency, day):
        key = (currency, day)
        if key not in self.defaults:
            rate, origin = display_rate(currency, day)
            self.defaults[key] = (rate, origin)
        return self.defaults[key]

    def get(self, partner, currency, day):
        """(curs, sursa, randul din raport). Sursa: report (ziua are operatiuni in raport), carried (ultimul curs
        din raport, intr-o zi acoperita de raport), estimate (cursul maib) sau bnm (cursul oficial)."""
        row = self.last(partner, currency, day)
        if row is not None and row.date == day:
            return row.rate, "report", row
        if row is not None and self.covered(partner, day):
            return row.rate, "carried", None
        rate, origin = self.default(currency, day)
        if rate is None:
            return None, "", None
        return rate, "estimate" if origin == DEFAULT_BANK else "bnm", None


def rate_on_day(partner_id, currency, day):
    return Lookup([partner_id]).get(partner_id, currency, day)[:2]


def exact(partner_ids):
    """Cursul stiut al fiecarui document: cel confirmat la inchiderea verificarii, altfel cel al liniei din raport
    langa care a fost pus documentul. {document: {rate, amount, contract, currency}}"""
    known = {}
    confirmed = DocumentRate.objects.filter(contract__partner_id__in=partner_ids).select_related("contract")
    for row in confirmed:
        known[row.document_id] = {"rate": row.rate, "amount": row.amount, "contract": row.contract_id, "currency": row.contract.currency}
    lines = (
        Line.objects.filter(section__reconciliation__partner_id__in=partner_ids, document__isnull=False, rate__isnull=False)
        .exclude(state=Line.IGNORED).exclude(section__contract__isnull=True)
        .select_related("section__contract").order_by("section__reconciliation_id")
    )
    for line in lines:
        # Raportul incarcat mai tarziu inlocuieste linia unuia mai vechi; cursul confirmat ramane.
        if line.document_id not in known or known[line.document_id].get("draft"):
            contract = line.section.contract
            known[line.document_id] = {"rate": line.rate, "amount": line.amount, "contract": contract.id,
                                       "currency": contract.currency, "draft": True}
    return known


def belongs(document, contract):
    """Documentul unui diler tine de contractul lui in valuta si cand a fost pus pe contractul in lei de acelasi
    fel (Banca sau Cash, cele implicite ale oricarui agent) ori n-are contract."""
    own = document.contract
    if own is None:
        return contract.is_main or (contract.currency != LEI and contract.kind == Contract.BANK)
    if own.id == contract.id:
        return True
    return contract.currency != LEI and own.currency == LEI and own.kind == contract.kind


def _money(value):
    """12 345,60: sumele din semnale, scrise ca in restul aplicatiei."""
    return f"{value:,.2f}".replace(",", " ").replace(".", ",")


def _text(value, places=4):
    if value is None:
        return None
    text = f"{value:.4f}"
    return text[:-2] if places == 2 and text.endswith("00") else text


def _days(year, month, today):
    last = calendar.monthrange(year, month)[1]
    days = [dt.date(year, month, day) for day in range(1, last + 1)]
    return [day for day in days if day <= today]


def _official(first, last):
    """Cursul BNM al fiecarei zile (ultimul publicat pana atunci) si media ultimelor 12 luni."""
    start = first - dt.timedelta(days=366)
    rows = {code: [] for code in CODES}
    known = CurrencyRate.objects.filter(code__in=CODES, date__gte=start, date__lte=last).order_by("date")
    for code, day, rate in known.values_list("code", "date", "rate"):
        rows[code].append((day, rate))

    def on(code, day):
        items = rows[code]
        at = bisect_right([d for d, _ in items], day)
        if not at or (day - items[at - 1][0]).days > 10:
            return None, None
        year = [rate for d, rate in items[:at] if (day - d).days < 365]
        return items[at - 1][1], sum(year) / len(year)

    return on


def _banks(first, last):
    found = {}
    rows = BankRate.objects.filter(date__gte=first, date__lte=last, code__in=CODES).order_by("date", "id")
    for row in rows:
        name = row.name.lower()
        kind = "maib" if name == DEFAULT_BANK else "deghest" if name == EXCHANGE else "deghest2" if EXCHANGE in name else None
        if kind:
            found.setdefault((kind, row.date, row.code), row)
    return lambda kind, day, code: found.get((kind, day, code)) or (found.get(("deghest2", day, code)) if kind == "deghest" else None)


def _mean(values, places=4):
    values = [value for value in values if value is not None]
    return _text(sum(values) / len(values), places) if values else None


def month(year, month, today=None, with_corrections=True):
    """Luna intreaga pentru ecranul „Cursuri valutare”: fiecare zi cu cursul BNM, maib, Deghest si al dilerilor,
    rezumatul lunii si, pentru cine vede banii, corectiile de curs si semnalele."""
    today = today or dt.date.today()
    days = _days(year, month, today)
    listed = dealers()
    ids = [d["partner"] for d in listed]
    look = Lookup(ids)
    out = {"month": f"{year:04d}-{month:02d}", "codes": list(CODES), "dealers": listed, "days": [],
           "summary": {}, "corrections": None, "totals": [], "signals": []}
    if not days:
        return out
    official, banks = _official(days[0], days[-1]), _banks(days[0], days[-1])
    columns = {code: {"bnm": [], "maib_buy": [], "maib_sell": [], "deghest_buy": [], "deghest_sell": [], "dealers": {}} for code in CODES}
    for day in days:
        rates = {}
        for code in CODES:
            bnm, average = official(code, day)
            maib, exchange = banks("maib", day, code), banks("deghest", day, code)
            cell = {
                "bnm": _text(bnm), "avg12": _text(average),
                "maib_buy": _text(maib.buy if maib else None, 2), "maib_sell": _text(maib.sell if maib else None, 2),
                "deghest_buy": _text(exchange.buy if exchange else None, 2), "deghest_sell": _text(exchange.sell if exchange else None, 2),
                "dealers": {},
            }
            column = columns[code]
            column["bnm"].append(bnm)
            for side, row in (("maib", maib), ("deghest", exchange)):
                column[f"{side}_buy"].append(row.buy if row else None)
                column[f"{side}_sell"].append(row.sell if row else None)
            for item in listed:
                if code not in item["currencies"]:
                    continue
                rate, source, row = look.get(item["partner"], code, day)
                if rate is None:
                    continue
                entry = {"rate": _text(rate), "source": source}
                if row is not None:
                    entry.update(count=row.count, low=_text(row.low), high=_text(row.high))
                    column["dealers"].setdefault(str(item["partner"]), []).append(rate)
                cell["dealers"][str(item["partner"])] = entry
            rates[code] = cell
        out["days"].append({"date": day, "rates": rates})
    for code, column in columns.items():
        out["summary"][code] = {
            "bnm": _mean(column["bnm"]),
            **{key: _mean(column[key], 2) for key in ("maib_buy", "maib_sell", "deghest_buy", "deghest_sell")},
            "dealers": {partner: _mean(values) for partner, values in column["dealers"].items()},
        }
    if with_corrections and listed:
        _corrections(out, listed, look, days)
    elif with_corrections:
        out["corrections"] = []
    return out


def _corrections(out, listed, look, days):
    from documents.registry import get_handler

    by_partner = {item["partner"]: item for item in listed}
    known = exact(list(by_partner))
    by_day = {day["date"]: day for day in out["days"]}
    for day in out["days"]:
        day["corrections"] = {"count": 0}
    totals, rows, signals = {}, [], []
    moves = (
        PartnerMove.objects.filter(partner_id__in=by_partner, date__gte=days[0], date__lte=days[-1])
        .select_related("document__contract").order_by("date", "id")
    )
    for move in moves:
        item = by_partner[move.partner_id]
        doc = move.document
        lei = -move.amount
        title = f"{get_handler(doc.doc_type).title} {doc.number or doc.id}"
        found = known.get(doc.id)
        if found:
            currency, rate, amount, source = found["currency"], found["rate"], found["amount"], "agent"
        else:
            own = doc.contract
            if own is not None and own.currency != LEI:
                currency = own.currency
            else:
                currency = item["currencies"][0]
            rate, origin, _ = look.get(move.partner_id, currency, move.date)
            source = "dealer" if origin in ("report", "carried") else origin
            amount = _q(lei / rate) if rate else None
            if look.covered(move.partner_id, move.date):
                signals.append({"date": move.date, "partner": move.partner_id, "label": item["label"], "document": doc.id,
                                "doc_type": doc.doc_type, "kind": "dm_only",
                                "text": f"{title} din {move.date:%d.%m.%Y} ({_money(lei)} lei) nu e în raportul dilerului."})
        ref_rate, ref_source = look.default(currency, move.date)
        amount_ref = _q(lei / ref_rate) if ref_rate else None
        correction = amount - amount_ref if amount is not None and amount_ref is not None else None
        rows.append({
            "date": move.date, "partner": move.partner_id, "label": item["label"], "document": doc.id, "doc_type": doc.doc_type,
            "title": title, "currency": currency, "lei": lei, "ref_rate": ref_rate, "ref_source": ref_source,
            "rate": rate, "source": source, "amount_ref": amount_ref, "amount": amount, "correction": correction,
        })
        total = totals.setdefault((move.partner_id, currency), {
            "partner": move.partner_id, "label": item["label"], "currency": currency, "count": 0,
            "lei": Decimal("0"), "amount_ref": Decimal("0"), "amount": Decimal("0"), "correction": Decimal("0"),
        })
        total["count"] += 1
        total["lei"] += lei
        if correction is not None:
            total["amount_ref"] += amount_ref
            total["amount"] += amount
            total["correction"] += correction
            cell = by_day[move.date]["corrections"]
            cell[currency] = cell.get(currency, Decimal("0")) + correction
        by_day[move.date]["corrections"]["count"] += 1
    # Cursul dilerului departe de cel implicit si liniile din raport care n-au document in DM.
    current = DealerRate.objects.filter(partner_id__in=by_partner, date__gte=days[0], date__lte=days[-1]).order_by("date")
    reports = set()
    for row in current:
        reports.add(row.reconciliation_id)
        ref_rate, ref_source = look.default(row.currency, row.date)
        if ref_rate and abs(row.rate - ref_rate) / ref_rate * 100 > FAR:
            gap = _q(abs(row.rate - ref_rate) / ref_rate * 100, "0.1")
            name = "maib" if ref_source == DEFAULT_BANK else "BNM"
            signals.append({"date": row.date, "partner": row.partner_id, "label": by_partner[row.partner_id]["label"],
                            "document": None, "kind": "far",
                            "text": f"Cursul {row.rate} {row.currency} e cu {gap}% față de {name} ({_q(ref_rate, '0.0001')})."})
    missing = (
        Line.objects.filter(section__reconciliation_id__in=reports, state=Line.AGENT_ONLY, date__gte=days[0], date__lte=days[-1])
        .select_related("section__reconciliation", "section__contract")
    )
    for line in missing:
        partner = line.section.reconciliation.partner_id
        signals.append({"date": line.date, "partner": partner, "label": by_partner[partner]["label"], "document": None,
                        "kind": "agent_only", "reconciliation": line.section.reconciliation_id,
                        "text": f"{line.title} {line.number} din raport ({_money(line.amount)} {_line_currency(line)}) lipsește din DM."})
    signals.sort(key=lambda signal: (signal["date"], signal["label"]))
    out["corrections"], out["totals"], out["signals"] = rows, list(totals.values()), signals


def for_formulas(day=None):
    """Ultimul curs cunoscut al fiecarui diler, pentru coloanele proprii: ({cheie: curs}, descrierea cheilor)."""
    day = day or dt.date.today()
    listed = dealers()
    look = Lookup([item["partner"] for item in listed])
    values, described = {}, []
    for item in listed:
        for currency in item["currencies"]:
            row = look.last(item["partner"], currency, day)
            if row is None:
                continue
            code = f"{currency}_{slug(item['label'])}"
            values[code] = row.rate
            described.append({"label": item["label"], "name": f"curs_{slug(item['label']).lower()}_{currency.lower()}",
                              "code": code, "currency": currency})
    return values, described
