"""Trecerea bancii pe DM. Pana la ziua de trecere banca s-a tinut in 1C; de la ea incolo extrasele se inregistreaza
intai in DM si apoi pleaca in 1C.

La trecere, DM porneste de la soldurile din 1C: cate un document „Sold inițial” (in ciorna, de verificat) pentru fiecare
cont bancar si pentru fiecare partener cu datorie in 1C. Zilele dinaintea trecerii raman ale 1C: nu se mai inregistreaza
in DM si nu se mai trimit in 1C, iar ce inregistrase DM din extrase inaintea zilei se scoate. Asa soldul initial al unui
cont e exact soldul din 1C, iar de la trecere incolo DM, banca si 1C trebuie sa arate aceeasi suma.
"""
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.db.models.functions import Coalesce

from cash.models import MoneyAccount, MoneyMove
from core.exceptions import BusinessError
from documents.models import Document
from documents.services import post_document, unpost_document
from partners.models import Contract
from settlements.models import PartnerMove

from .models import BankDay, BankLine, Cutover

ZERO = Decimal("0.00")
OPENING = "opening"
NOTE = "Sold inițial din 1C"
POSTED = (Document.POSTED, Document.PROTECTED)


def cutover_day(company):
    """Ziua de trecere a firmei, sau None cat timp banca se tine inca in 1C."""
    item = Cutover.objects.filter(company=company).first()
    return item.day if item else None


def is_closed(company, day):
    """Ziua e dinaintea trecerii: a ramas in 1C."""
    start = cutover_day(company)
    return start is not None and day < start


def exclude_closed(rows, company_field, date_field="date"):
    """Scoate dintr-o lista de randuri, zile sau extrase tot ce e dinaintea trecerii firmei lor."""
    for item in Cutover.objects.all():
        rows = rows.exclude(**{company_field: item.company_id, f"{date_field}__lt": item.day})
    return rows


def check_open(company, day):
    if is_closed(company, day):
        raise BusinessError(f"Ziua {day:%d.%m.%Y} e dinaintea trecerii pe DM ({cutover_day(company):%d.%m.%Y}); a rămas în 1C.")


def onec_at(account, day):
    """Soldul din 1C la inceputul zilei: soldul de acum minus miscarile extraselor 1C de la acea zi incolo. Doar pentru lei."""
    if account.onec_balance is None or account.currency_list[0] != "MDL":
        return None
    later = BankDay.objects.filter(account=account, date__gte=day).aggregate(i=Sum("onec_in"), o=Sum("onec_out"))
    return account.onec_balance - (later["i"] or ZERO) + (later["o"] or ZERO)


def bank_at(account, day):
    """Soldul din banca la inceputul zilei: soldul initial al primei zile de la trecere incolo, altfel ultimul sold final dinainte."""
    after = BankDay.objects.filter(account=account, date__gte=day).exclude(opening=None).order_by("date").first()
    if after is not None:
        return after.opening
    before = BankDay.objects.filter(account=account, date__lt=day).exclude(closing=None).order_by("-date").first()
    return before.closing if before else None


def line_documents(company, day):
    """Documentele pe care DM le-a facut din randurile de extras dinaintea zilei. La trecere se scot: acele zile sunt ale 1C."""
    lines = BankLine.objects.filter(bank_import__account__company=company, bank_import__account__kind="bank", date__lt=day)
    return Document.objects.filter(pk__in=lines.exclude(document=None).values("document"))


def take_back(company, day, user=None):
    """Scoate din DM ce s-a inregistrat din extrase inaintea zilei: documentul se sterge, randul ramane neinregistrat."""
    from .journal import is_ready

    removed = 0
    for doc in line_documents(company, day).order_by("-date", "-id"):
        if doc.status == Document.PROTECTED:
            raise BusinessError(f"{doc} e protejat; scoate protecția ca să faci trecerea.")
        if doc.status == Document.POSTED:
            unpost_document(doc, user, internal=True)
        for item in BankLine.objects.filter(document=doc):
            item.document, item.state = None, BankLine.READY if is_ready(item) else BankLine.NEW
            item.save(update_fields=["document", "state"])
        invoice = doc.source
        Document.objects.filter(pk=doc.pk).delete()
        # Factura achitata prin acest rand redevine neachitata in DM; plata ei e in soldul din 1C.
        if invoice is not None and invoice.paid and not invoice.derived.filter(doc_type="cash_in", status__in=POSTED).exists():
            invoice.paid = False
            invoice.save(update_fields=["paid"])
        removed += 1
    return removed


def dm_before(account, day):
    """Ce ramane in DM pe cont inaintea zilei, in valuta contului: fara soldurile initiale si fara ce se scoate la trecere."""
    moves = MoneyMove.objects.filter(account=account, date__lt=day, currency=account.currency_list[0]).exclude(document__doc_type=OPENING)
    moves = moves.exclude(document__in=line_documents(account.company, day))
    return moves.aggregate(s=Sum(Coalesce("amount_currency", "amount")))["s"] or ZERO


def _text(value):
    return None if value is None else f"{value:.2f}"


def _accounts(company, day, source):
    done = set(Document.objects.filter(company=company, doc_type=OPENING, status__in=POSTED, money_account__isnull=False)
               .values_list("money_account", flat=True))
    rows = []
    for account in MoneyAccount.objects.filter(company=company, kind="bank").order_by("-is_default", "name"):
        onec, bank, ours = onec_at(account, day), bank_at(account, day), dm_before(account, day)
        chosen = (onec if onec is not None else bank) if source == "onec" else (bank if bank is not None else onec)
        rows.append({
            "account": account.pk, "name": account.name, "iban": account.iban, "currency": account.currency_list[0],
            "onec": _text(onec), "bank": _text(bank), "dm": _text(ours),
            "opening": None if chosen is None else _text(chosen - ours),
            "differs": onec is not None and bank is not None and onec != bank, "done": account.pk in done,
        })
    return rows


def _partners(company):
    """Datoria din 1C (221 - 521) fata de ce are DM pe contractele de banca. Soldul initial aduce DM la 1C."""
    from .hub import partner_balances

    opened = dict(PartnerMove.objects.filter(document__company=company, document__doc_type=OPENING)
                  .values_list("partner").annotate(s=Sum("amount")))
    data = partner_balances(company)
    rows = []
    for row in data["rows"]:
        if row["onec"] is None:
            continue
        done = row["partner"] in opened
        ours = Decimal(row["dm_bank"]) - (opened.get(row["partner"]) or ZERO)
        rows.append({
            "partner": row["partner"], "name": row["name"], "code_1c": row["code_1c"], "onec": row["onec"], "dm": _text(ours),
            "opening": _text(Decimal(row["onec"]) - ours), "done": done,
        })
    return data["read_at"], rows


def preview(company, day, source="onec"):
    """Ce ar aduce trecerea la ziua aleasa: soldurile conturilor (1C, banca, DM) si datoriile partenerilor din 1C."""
    read_at, partners = _partners(company)
    return {"accounts": _accounts(company, day, source), "partners": partners, "partners_read_at": read_at}


def _bank_contract(partner_id):
    return Contract.objects.filter(partner_id=partner_id, kind="bank", closed=False).order_by("-is_main", "id").first()


def _drop_openings(company, user, posted):
    """Sterge soldurile initiale pregatite; cu `posted`, si pe cele deja inregistrate."""
    openings = Document.objects.filter(company=company, doc_type=OPENING, note__startswith=NOTE)
    if posted:
        for doc in openings.filter(status=Document.POSTED):
            unpost_document(doc, user)
    openings.filter(status=Document.DRAFT).delete()


@transaction.atomic
def apply(company, day, user=None, source="onec", fresh=False):
    """Fixeaza ziua de trecere si pregateste soldurile initiale in ciorna. Repetata, inlocuieste ciornele; cele inregistrate
    raman, in afara de cazul `fresh`, cand toate soldurile se sterg si se iau din nou din 1C."""
    Cutover.objects.update_or_create(company=company, defaults={"day": day, "source": source, "set_by": user})
    _drop_openings(company, user, posted=fresh)
    take_back(company, day, user)
    data = preview(company, day, source)
    note = f"{NOTE} la {day:%d.%m.%Y}"
    made = {"accounts": 0, "partners": 0}
    for row in data["accounts"]:
        if row["done"] or row["opening"] is None or not Decimal(row["opening"]):
            continue
        amount = Decimal(row["opening"])
        foreign = row["currency"] != "MDL"
        Document.objects.create(
            company=company, doc_type=OPENING, date=day - timedelta(days=1), money_account_id=row["account"], currency=row["currency"],
            total=ZERO if foreign else amount, amount_currency=amount if foreign else None, note=note, seller=user,
        )
        made["accounts"] += 1
    for row in data["partners"]:
        if row["done"] or not Decimal(row["opening"]):
            continue
        Document.objects.create(
            company=company, doc_type=OPENING, date=day - timedelta(days=1), partner_id=row["partner"],
            contract=_bank_contract(row["partner"]), total=Decimal(row["opening"]), note=note, seller=user,
        )
        made["partners"] += 1
    return made


def post_drafts(company, user=None):
    """Inregistreaza soldurile initiale pregatite. Ce nu merge ramane ciorna si se spune de ce."""
    posted, errors = 0, []
    drafts = Document.objects.filter(company=company, doc_type=OPENING, status=Document.DRAFT, note__startswith=NOTE)
    for doc in drafts.select_related("money_account", "partner").order_by("id"):
        try:
            with transaction.atomic():
                post_document(doc, user)
            posted += 1
        except BusinessError as error:
            errors.append(f"{doc.money_account or doc.partner}: {error}")
    return {"posted": posted, "errors": errors}


def status(company):
    """Unde e trecerea: ziua, cate solduri initiale sunt ciorne si cate inregistrate."""
    docs = Document.objects.filter(company=company, doc_type=OPENING, note__startswith=NOTE)
    drafts, posted = docs.filter(status=Document.DRAFT).count(), docs.filter(status__in=POSTED).count()
    return {"day": cutover_day(company), "drafts": drafts, "posted": posted}
