"""Potrivirea raportului agentului cu documentele din DM si verificarea cursurilor.

Semnul: in raportul agentului suma creste cand datoria noastra fata de agent creste (factura +, plata -).
In DM (PartnerMove) suma e pozitiva cand partenerul ne datoreaza, deci datoria noastra = -suma.
"""
import datetime as dt
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.utils import timezone

from core.exceptions import BusinessError
from insights.bnm import ensure, rate_on
from partners.models import Contract
from settlements.models import PartnerMove

from . import dealer
from .models import DocumentRate, Line, Reconciliation, Section
from .parsers import parse

DAYS = 5                     # cat de departe poate fi data din DM de cea a agentului
BNM_LIMIT = Decimal("1.5")   # % fata de BNM peste care cursul e de verificat
WRITTEN_LIMIT = Decimal("0.3")
RETURN_LIMIT = Decimal("0.5")
SMALL = Decimal("0.05")      # diferente de rotunjire acceptate fara intrebari
CASH_WORDS = ("залог", "нал", "cash", "numerar", "касс")


def _q(value, places="0.01"):
    return Decimal(value).quantize(Decimal(places), rounding=ROUND_HALF_UP)


def _pct(a, b):
    return abs(a - b) / b * 100 if b else Decimal("0")


def _currency(name, default="USD"):
    upper = name.upper()
    return next((code for code in ("USD", "EUR") if code in upper), default)


def _contract_for(partner, name):
    """Contractul din DM pentru un bloc din raport: dupa tip (numerar/banca) si valuta; daca nu exista, se creeaza."""
    currency = _currency(name)
    kind = Contract.CASH if any(word in name.lower() for word in CASH_WORDS) else Contract.BANK
    contracts = Contract.objects.filter(partner=partner, closed=False, currency=currency)
    found = contracts.filter(kind=kind).order_by("-is_main").first()
    if found:
        return found
    has_main = Contract.objects.filter(partner=partner, is_main=True).exists()
    return Contract.objects.create(partner=partner, kind=kind, name=name[:100], currency=currency, is_main=not has_main)


def _rate_for(currency, day, cache):
    key = (currency, day)
    if key not in cache:
        cache[key] = rate_on(currency, day) if currency != "MDL" else Decimal("1")
    return cache[key]


@transaction.atomic
def create(partner, name, content, user=None):
    data = parse(name, content)
    # Cursul BNM pentru fiecare zi din raport, ca verificarea sa mearga si pentru lunile vechi.
    days = {line["date"] for part in data["sections"] for line in part["lines"]}
    ensure(days | {data["date_from"] - dt.timedelta(days=1), data["date_to"]})
    overlap = Reconciliation.objects.filter(
        partner=partner, state=Reconciliation.CLOSED, date_from__lte=data["date_to"], date_to__gte=data["date_from"]
    )
    if overlap.exists():
        closed = overlap.first()
        raise BusinessError(
            f"Perioada se suprapune cu verificarea închisă {closed.date_from:%d.%m.%Y}–{closed.date_to:%d.%m.%Y}. "
            "Încarcă raportul doar pentru luna următoare."
        )
    rec = Reconciliation.objects.create(
        partner=partner, date_from=data["date_from"], date_to=data["date_to"], file_name=name[:200],
        file_format=data["format"], created_by=user if user and user.is_authenticated else None,
    )
    for part in data["sections"]:
        section = Section.objects.create(
            reconciliation=rec, name=part["name"][:100], contract=_contract_for(partner, part["name"]),
            opening=part["opening"], closing=part["closing"],
        )
        Line.objects.bulk_create([
            Line(section=section, row=line["row"], date=line["date"], kind=line["kind"], title=line["title"][:200],
                 number=line["number"][:60], note=line["note"], lei=line["lei"], amount=line["amount"],
                 written_rate=line["written_rate"])
            for line in part["lines"]
        ])
    match(rec)
    return rec


def _dm_moves(rec):
    """Miscarile partenerului din perioada (cu marja), fara cele confirmate deja intr-o verificare inchisa."""
    confirmed = DocumentRate.objects.filter(reconciliation__partner=rec.partner).exclude(reconciliation=rec)
    moves = (
        PartnerMove.objects.filter(
            partner=rec.partner,
            date__gte=rec.date_from - dt.timedelta(days=DAYS), date__lte=rec.date_to + dt.timedelta(days=DAYS),
        )
        .exclude(document_id__in=confirmed.values("document_id"))
        .select_related("document__contract")
        .order_by("date", "id")
    )
    return list(moves)


@transaction.atomic
def match(rec):
    """Potriveste din nou toate liniile neatinse de utilizator si recalculeaza verificarile."""
    lines = list(Line.objects.filter(section__reconciliation=rec).select_related("section__contract"))
    kept = {line.document_id for line in lines if line.state in (Line.ACCEPTED, Line.IGNORED) and line.document_id}
    free = [m for m in _dm_moves(rec) if m.document_id not in kept]
    used = set()
    cache = {}
    for line in lines:
        currency = line.section.contract.currency if line.section.contract else "USD"
        line.bnm_rate = _rate_for(currency, line.date, cache)
        line.issues = []
        if line.state in (Line.ACCEPTED, Line.IGNORED):
            continue
        line.document, line.dm_lei = None, None
        move, doubt = _best(line, free, used)
        if move:
            used.add(move.id)
            line.document = move.document
            line.dm_lei = -move.amount
        if doubt:
            line.issues.append(doubt)
    _rates_and_checks(lines)
    for line in lines:
        if line.state not in (Line.ACCEPTED, Line.IGNORED):
            line.state = Line.AGENT_ONLY if not line.document_id else (Line.CHECK if line.issues else Line.MATCHED)
    Line.objects.bulk_update(lines, ["document", "dm_lei", "rate", "bnm_rate", "state", "issues"])
    # Cursul dilerului pe fiecare zi reiese din raport; se rescrie la fiecare potrivire.
    dealer.rebuild(rec)
    return rec


def _on_contract(document, contract):
    """Documentul poate fi pe acest contract: e chiar pe el, nu are contract (documente vechi), sau e pe
    contractul in lei de acelasi fel (Banca ori Cash, cele implicite ale oricarui agent)."""
    return contract is None or document.contract_id is None or dealer.belongs(document, contract)


def _best(line, moves, used):
    """Documentul din DM pentru linie. Cu lei: aceeasi suma, cea mai apropiata data. Fara lei: aceeasi directie,
    cu cursul cel mai apropiat de BNM."""
    contract = line.section.contract
    near = [
        m for m in moves
        if m.id not in used and abs((m.date - line.date).days) <= DAYS and _on_contract(m.document, contract)
    ]
    sign = 1 if line.amount > 0 else -1
    if line.lei is not None:
        same = [m for m in near if abs(-m.amount - line.lei) <= Decimal("0.01")]
        same.sort(key=lambda m: abs((m.date - line.date).days))
        return (same[0], "") if same else (None, "")
    if not line.amount or not line.bnm_rate:
        return None, ""
    scored = []
    for move in near:
        ours = -move.amount
        if (ours > 0) != (sign > 0):
            continue
        rate = abs(ours / line.amount)
        gap = _pct(rate, line.bnm_rate)
        if gap <= 4:
            scored.append((gap, abs((move.date - line.date).days), move))
    if not scored:
        return None, ""
    scored.sort(key=lambda item: (item[0], item[1]))
    doubt = ""
    if len(scored) > 1 and scored[1][0] - scored[0][0] < Decimal("0.2"):
        doubt = "Potrivită după curs; mai sunt documente cu sumă apropiată în aceleași zile."
    return scored[0][2], doubt


def _rates_and_checks(lines):
    by_section = {}
    for line in lines:
        by_section.setdefault(line.section_id, []).append(line)
    for section_lines in by_section.values():
        section = section_lines[0].section
        running = section.opening
        invoices = {}
        for line in sorted(section_lines, key=lambda x: (x.date, x.row)):
            lei = line.lei if line.lei is not None else line.dm_lei
            line.rate = _q(abs(lei / line.amount), "0.0001") if lei and line.amount else None
            if line.state == Line.IGNORED:
                continue
            issues = line.issues
            if line.lei is not None and line.dm_lei is not None and abs(line.lei - line.dm_lei) > Decimal("0.01"):
                issues.append(f"În lei: agentul {line.lei}, în DM {line.dm_lei}.")
            if line.rate and line.bnm_rate:
                gap = _pct(line.rate, line.bnm_rate)
                if gap > BNM_LIMIT and abs(line.amount) * abs(line.rate - line.bnm_rate) / line.rate > SMALL:
                    issues.append(f"Cursul {line.rate} e cu {_q(gap)}% față de BNM ({_q(line.bnm_rate, '0.0001')}).")
            if line.written_rate and line.rate and _pct(line.rate, line.written_rate) > WRITTEN_LIMIT:
                issues.append(f"Scrie cursul {line.written_rate}, dar din sume reiese {line.rate}.")
            if line.kind == Line.INVOICE and line.lei:
                invoices.setdefault(abs(line.lei), line)
            if line.kind == Line.RETURN and line.lei and line.rate:
                original = invoices.get(abs(line.lei))
                if original and original.rate and _pct(line.rate, original.rate) > RETURN_LIMIT:
                    issues.append(f"Returul e la cursul {line.rate}, factura din {original.date:%d.%m} la {original.rate}.")
            before = running
            running += line.amount
            if line.kind == Line.PAYMENT and running < -SMALL and before >= -SMALL:
                issues.append(f"După această plată avem avans la agent: {_q(-running)} {_currency(section.name)}.")
            line.issues = issues


def summary(rec):
    """Soldurile agentului si ale DM pe fiecare bloc si ce le explica diferenta."""
    out = []
    lines_all = list(Line.objects.filter(section__reconciliation=rec))
    matched_docs = {line.document_id for line in lines_all if line.document_id and line.state != Line.IGNORED}
    dm_only = [
        m for m in _dm_moves(rec)
        if rec.date_from <= m.date <= rec.date_to and m.document_id not in matched_docs
    ]
    cache = {}
    for section in rec.sections.select_related("contract"):
        lines = [line for line in lines_all if line.section_id == section.id]
        currency = section.contract.currency if section.contract else "USD"
        counted = [line for line in lines if line.state != Line.IGNORED]
        agent_total = section.opening + sum((line.amount for line in lines), Decimal("0"))
        dm_total = section.opening + sum((line.amount for line in counted if line.document_id), Decimal("0"))
        out.append({
            "id": section.id, "name": section.name, "currency": currency,
            "contract": section.contract_id, "contract_name": section.contract.name if section.contract else "",
            "opening": section.opening, "closing": section.closing,
            "consistent": abs(agent_total - section.closing) <= SMALL,
            "dm_closing": dm_total,
            "counts": {state: sum(1 for line in lines if line.state == state) for state, _ in Line.STATES},
        })
    extra = []
    for move in dm_only:
        currency = out[0]["currency"] if out else "USD"
        rate = _rate_for(currency, move.date, cache)
        ours = -move.amount
        extra.append({
            "document": move.document_id, "date": move.date, "doc_type": move.document.doc_type,
            "number": move.document.number, "lei": ours,
            "amount": _q(ours / rate) if rate else None, "rate": rate,
        })
    if out:
        out[0]["dm_closing"] += sum((row["amount"] or 0 for row in extra), Decimal("0"))
    currency = out[0]["currency"] if out else "USD"
    closing_rate = _rate_for(currency, rec.date_to, cache)
    opening_rate = _rate_for(currency, rec.date_from - dt.timedelta(days=1), cache)
    agent_opening = sum((s["opening"] for s in out), Decimal("0"))
    agent_closing = sum((s["closing"] for s in out), Decimal("0"))
    # Diferenta de curs a perioadei: cat valoreaza datoria in valuta la sfarsit, minus cat valora la inceput,
    # minus ce am facturat si platit efectiv in lei. Pozitiv = datoria in valuta ne-a costat mai mult in lei.
    flows = Decimal("0")
    for line in lines_all:
        lei = line.lei if line.lei is not None else line.dm_lei
        if lei is None and line.bnm_rate:
            lei = line.amount * line.bnm_rate
        flows += lei or Decimal("0")
    fx = None
    if closing_rate and opening_rate:
        fx = _q(agent_closing * closing_rate - agent_opening * opening_rate - flows)
    return {
        "sections": out, "dm_only": extra,
        "agent_opening": agent_opening,
        "agent_closing": agent_closing,
        "dm_closing": sum((s["dm_closing"] for s in out), Decimal("0")),
        "opening_rate": opening_rate,
        "closing_rate": closing_rate,
        "agent_closing_lei": _q(agent_closing * closing_rate) if closing_rate else None,
        "flows_lei": _q(flows),
        "fx_difference": fx,
    }


@transaction.atomic
def set_line(rec, line_id, state=None, document=None, user=None):
    if rec.state == Reconciliation.CLOSED:
        raise BusinessError("Verificarea e închisă.")
    line = Line.objects.select_related("section").get(pk=line_id, section__reconciliation=rec)
    if document is not None:
        if document == "":
            line.document, line.dm_lei = None, None
        else:
            move = PartnerMove.objects.filter(partner=rec.partner, document_id=document).first()
            if not move:
                raise BusinessError("Documentul nu e al acestui partener.")
            Line.objects.filter(section__reconciliation=rec, document_id=document).exclude(pk=line.pk).update(
                document=None, dm_lei=None, state=Line.AGENT_ONLY
            )
            line.document, line.dm_lei = move.document, -move.amount
        line.state = Line.ACCEPTED if line.document_id else Line.AGENT_ONLY
    if state in (Line.ACCEPTED, Line.IGNORED):
        line.state = state
    elif state == "auto":
        line.state = Line.AGENT_ONLY
    line.save()
    match(rec)
    return line


@transaction.atomic
def close(rec, user=None):
    if rec.state == Reconciliation.CLOSED:
        raise BusinessError("Verificarea e deja închisă.")
    lines = Line.objects.filter(section__reconciliation=rec, document__isnull=False).exclude(state=Line.IGNORED)
    for line in lines.select_related("section__contract"):
        if not line.section.contract or not line.rate:
            continue
        DocumentRate.objects.update_or_create(
            document_id=line.document_id, contract=line.section.contract,
            defaults={"reconciliation": rec, "rate": line.rate, "amount": line.amount},
        )
    rec.state = Reconciliation.CLOSED
    rec.closed_at = timezone.now()
    rec.closed_by = user if user and user.is_authenticated else None
    rec.save()
    return rec


@transaction.atomic
def reopen(rec):
    DocumentRate.objects.filter(reconciliation=rec).delete()
    rec.state = Reconciliation.DRAFT
    rec.closed_at = rec.closed_by = None
    rec.save()
    return rec


def statement(contract, date_from=None, date_to=None):
    """Fisa contractului in valuta: fiecare document in lei, cursul lui si soldul in valuta. Cursul: cel al
    documentului din raportul agentului (source "agent"); altfel, la dileri, cursul dilerului din acea zi
    ("dealer") sau estimarea maib ("estimate"); altfel BNM. Soldul de pornire e cel din prima verificare."""
    currency = contract.currency
    first = Section.objects.filter(contract=contract).select_related("reconciliation").order_by("reconciliation__date_from").first()
    start = first.reconciliation.date_from if first else None
    opening = first.opening if first else Decimal("0")
    known = dealer.exact([contract.partner_id])
    confirmed = {doc: row for doc, row in known.items() if row["contract"] == contract.id}
    elsewhere = set(known) - set(confirmed)
    look = dealer.Lookup([contract.partner_id])
    is_dealer = look.has(contract.partner_id, currency)
    moves = PartnerMove.objects.filter(partner=contract.partner).select_related("document__contract").order_by("date", "id")
    if start:
        moves = moves.filter(date__gte=start)
    # Contractul documentului decide; documentele vechi, fara contract, merg pe cel principal.
    moves = [
        m for m in moves
        if m.document_id in confirmed or (
            m.document_id not in elsewhere
            and (
                m.document.contract_id == contract.id or (m.document.contract_id is None and contract.is_main)
                or (is_dealer and dealer.belongs(m.document, contract))
            )
        )
    ]
    cache = {}
    balance = opening
    rows = []
    for move in moves:
        ours = -move.amount
        found = confirmed.get(move.document_id)
        if found:
            rate, amount, source = found["rate"], found["amount"], "agent"
        else:
            rate, source = _rate_for(currency, move.date, cache), "bnm"
            if is_dealer:
                rate, origin, _ = look.get(contract.partner_id, currency, move.date)
                source = "dealer" if origin in ("report", "carried") else origin or "bnm"
            amount = _q(ours / rate) if rate else Decimal("0")
        if date_from and move.date < date_from:
            balance += amount
            opening = balance
            continue
        if date_to and move.date > date_to:
            break
        balance += amount
        rows.append({
            "date": move.date, "document": move.document_id, "doc_type": move.document.doc_type, "number": move.document.number,
            "lei": ours, "rate": rate, "source": source, "amount": amount, "balance": balance,
        })
    return {"currency": currency, "opening": opening, "rows": rows, "closing": balance}
