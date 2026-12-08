"""Clientii: ce e de incasat si de cand, rezumatul din fisa partenerului si unirea dublurilor."""
from datetime import date as Date
from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Max, Sum

from core.exceptions import BusinessError
from core.models import AuditEntry
from documents.models import Document
from settlements.models import PartnerMove
from settlements.services import partner_balance

from .models import BankAccount, Contract, Partner, PartnerNote

ZERO = Decimal("0.00")
ACTIVE = (Document.POSTED, Document.PROTECTED)
BUCKETS = ["În termen", "1–30 zile", "31–60 zile", "61–90 zile", "peste 90 zile"]
# Fiecare agent are din prima zi doua contracte: unul pentru banca si unul pentru numerar. Altele, si in alte valute,
# se adauga din fisa lui.
DEFAULT_CONTRACTS = ((Contract.BANK, "Bancă"), (Contract.CASH, "Cash"))


def ensure_contracts(partner):
    """Adauga agentului contractele implicite care ii lipsesc. Banca devine principal doar daca nu are deja unul."""
    kinds = set(Contract.objects.filter(partner=partner).values_list("kind", flat=True))
    has_main = Contract.objects.filter(partner=partner, is_main=True).exists()
    made = []
    for kind, name in DEFAULT_CONTRACTS:
        if kind in kinds:
            continue
        main = kind == Contract.BANK and not has_main
        Contract.objects.create(partner=partner, kind=kind, name=name, currency="MDL", is_main=main)
        has_main = has_main or main
        made.append(kind)
    return made


@transaction.atomic
def default_contracts_everywhere(apply=False):
    """Contractele implicite care lipsesc agentilor existenti. Fara apply doar numara."""
    counts = {kind: 0 for kind, _ in DEFAULT_CONTRACTS}
    for partner in Partner.objects.all():
        kinds = set(partner.contracts.values_list("kind", flat=True))
        for kind in counts:
            counts[kind] += kind not in kinds
        if apply:
            ensure_contracts(partner)
    return counts


def default_contract(doc, open_contracts):
    """Contractul pe care merge un document cand nu e ales de mana: numerarul pe Cash, restul pe cel de banca.
    Dintre mai multe la fel se ia cel in valuta documentului; daca tot raman mai multe, doar cel principal.
    Intoarce None cand alegerea nu e sigura."""
    account = doc.money_account if doc.money_account_id else None
    kind = Contract.CASH if account is not None and account.kind == "cash" else Contract.BANK
    same = [c for c in open_contracts if c.kind == kind]
    if not same:
        # Agentul nu are contract de acest fel: ramane cel principal, ca pana acum.
        return next((c for c in open_contracts if c.is_main), None)
    # Intai cele in valuta documentului; daca nu e niciunul, toate de acest fel.
    fitting = [c for c in same if c.currency == (doc.currency or "MDL")] or same
    if len(fitting) == 1:
        return fitting[0]
    # Mai multe la fel: doar cel principal e o alegere sigura; altfel alege omul.
    return next((c for c in fitting if c.is_main), None)


def send_after_save(company=None):
    """Daca e pornit din setari, agentul salvat pleaca imediat in 1C, ca sa-si primeasca acolo codul.
    Foloseste trimiterea rapida; o cerere care asteapta deja ajunge pentru toate salvarile."""
    from accounts.models import SecuritySetting
    from core.models import Company
    from sync1c import direct
    from sync1c.models import SyncJob

    if not SecuritySetting.get(AUTO_SEND, False) or not direct.configured():
        return None
    company = company or Company.objects.order_by("id").first()
    if company is None or SyncJob.objects.filter(company=company, state__in=(SyncJob.QUEUED, SyncJob.RUNNING)).exists():
        return None
    return direct.request_job(company, "send")


AUTO_SEND = "onec_auto_send"


def _unpaid(partner=None):
    invoices = Document.objects.filter(doc_type="invoice", status__in=ACTIVE, paid=False, partner__isnull=False)
    return invoices.filter(partner=partner) if partner is not None else invoices


def _open(invoices, balance):
    """Cat a ramas neplatit din fiecare factura. Clientul datoreaza cel mult soldul lui; ce a platit fara sa fie
    legat de o factura stinge intai facturile cele mai vechi."""
    invoices = sorted(invoices, key=lambda doc: (doc.date, doc.id))
    covered = max(sum((doc.total for doc in invoices), ZERO) - max(balance, ZERO), ZERO)
    result = []
    for doc in invoices:
        paid = min(doc.total, covered)
        covered -= paid
        if doc.total - paid > 0:
            result.append((doc, doc.total - paid))
    return result


def _late_days(doc, today):
    """Zile trecute de la scadenta; fara scadenta, factura e datorata din ziua ei."""
    return (today - (doc.due_date or doc.date)).days


def _bucket(days):
    if days <= 0:
        return 0
    return min(4, (days - 1) // 30 + 1)


def owed_map(partners=None):
    """Cat a ramas neplatit din fiecare factura: {id factura: suma}. Aceeasi socoteala ca in raportul „De incasat”,
    ca jurnalul, pagina de start si fereastra de incasare sa arate aceeasi cifra."""
    invoices = _unpaid()
    if partners is not None:
        invoices = invoices.filter(partner__in=partners)
    by_partner = {}
    for doc in invoices:
        by_partner.setdefault(doc.partner_id, []).append(doc)
    moves = PartnerMove.objects.filter(partner__in=list(by_partner)).values("partner").annotate(s=Sum("amount"))
    balances = dict(moves.values_list("partner", "s"))
    return {doc.pk: left for partner, docs in by_partner.items() for doc, left in _open(docs, balances.get(partner) or ZERO)}


def open_invoices(partner, today=None):
    """Facturile neplatite ale unui partener, de la cea mai veche: pentru fereastra de incasare."""
    today = today or Date.today()
    rows = [
        {
            "id": doc.pk, "number": doc.number, "date": doc.date, "due_date": doc.due_date, "currency": doc.currency or "MDL",
            "total": f"{doc.total:.2f}", "left": f"{left:.2f}", "late_days": max(_late_days(doc, today), 0),
        }
        for doc, left in _open(list(_unpaid(partner)), partner_balance(partner))
    ]
    return {"rows": rows, "total": f"{sum((Decimal(row['left']) for row in rows), ZERO):.2f}"}


def receivables(today=None):
    """Facturile neplatite, pe client si pe vechimea intarzierii."""
    today = today or Date.today()
    by_partner = {}
    for doc in _unpaid().select_related("partner"):
        by_partner.setdefault(doc.partner, []).append(doc)
    moves = PartnerMove.objects.filter(partner__in=list(by_partner)).values("partner").annotate(s=Sum("amount"))
    balances = dict(moves.values_list("partner", "s"))
    rows = {}
    for partner, invoices in by_partner.items():
        for doc, left in _open(invoices, balances.get(partner.pk) or ZERO):
            row = rows.setdefault(partner.pk, {
                "partner": partner.pk, "name": partner.name, "phone": partner.phone,
                "amounts": [ZERO] * 5, "oldest_days": 0, "invoices": 0,
            })
            days = _late_days(doc, today)
            row["amounts"][_bucket(days)] += left
            row["oldest_days"] = max(row["oldest_days"], days, 0)
            row["invoices"] += 1
    result = []
    for row in rows.values():
        total, overdue = sum(row["amounts"], ZERO), sum(row["amounts"][1:], ZERO)
        amounts = [f"{value:.2f}" for value in row["amounts"]]
        result.append({**row, "amounts": amounts, "total": f"{total:.2f}", "overdue": f"{overdue:.2f}"})
    result.sort(key=lambda row: (-Decimal(row["overdue"]), -Decimal(row["total"]), row["name"]))
    return {
        "buckets": BUCKETS, "rows": result,
        "total": f"{sum((Decimal(row['total']) for row in result), ZERO):.2f}",
        "overdue": f"{sum((Decimal(row['overdue']) for row in result), ZERO):.2f}",
    }


def summary(partner, today=None):
    """Cifrele din capul fisei: cat e intarziat si de cand, vanzarile pe 12 luni, ultima vanzare, limita folosita."""
    today = today or Date.today()
    balance = partner_balance(partner)
    late = [(doc, left) for doc, left in _open(list(_unpaid(partner)), balance) if _late_days(doc, today) > 0]
    sales = Document.objects.filter(doc_type="invoice", status__in=ACTIVE, partner=partner)
    year = sales.filter(date__gte=today - timedelta(days=365)).aggregate(s=Sum("total"))["s"] or ZERO
    used = None
    if partner.credit_limit:
        used = max(0, int((balance / partner.credit_limit * 100).quantize(Decimal("1"))))
    return {
        "overdue": f"{sum((left for _, left in late), ZERO):.2f}",
        "overdue_days": max((_late_days(doc, today) for doc, _ in late), default=0),
        "sales_12m": f"{year:.2f}",
        "last_sale": sales.aggregate(d=Max("date"))["d"],
        "limit_used": used,
    }


@transaction.atomic
def merge(keep, duplicate, user=None):
    """Uneste o dublura in partenerul pastrat: documentele, decontarile, contractele, conturile, contactele si notele
    trec la el. Dublura nu se sterge: ramane inactiva, cu legatura ei din 1C, ca istoria sa poata fi urmarita."""
    if keep.pk == duplicate.pk:
        raise BusinessError("Alege alt partener: nu se poate uni cu el însuși.")
    # Documentele protejate si cele din perioade inchise nu se ating nici pe aceasta cale.
    documents = Document.objects.filter(partner=duplicate).select_related("company")
    if documents.filter(status=Document.PROTECTED).exists():
        raise BusinessError(f"„{duplicate.name}” are documente protejate. Scoate protecția, apoi unește.")
    for doc in documents.filter(company__locked_until__isnull=False):
        if doc.date <= doc.company.locked_until:
            raise BusinessError(f"„{duplicate.name}” are documente într-o perioadă închisă până la {doc.company.locked_until:%d.%m.%Y}.")
    if Contract.objects.filter(partner=keep, is_main=True).exists():
        Contract.objects.filter(partner=duplicate, is_main=True).update(is_main=False)
    if BankAccount.objects.filter(partner=keep, main=True).exists():
        BankAccount.objects.filter(partner=duplicate, main=True).update(main=False)
    moved, left = 0, 0
    for relation in Partner._meta.related_objects:
        if not relation.one_to_many:
            continue
        model, field = relation.related_model, relation.field.name
        for pk in list(model._default_manager.filter(**{field: duplicate}).values_list("pk", flat=True)):
            try:
                with transaction.atomic():
                    model._default_manager.filter(pk=pk).update(**{field: keep})
                moved += 1
            except IntegrityError:  # Acelasi rand exista deja la partenerul pastrat; cel al dublurii ramane la ea.
                left += 1
    duplicate.disabled = True
    duplicate.save(update_fields=["disabled"])
    code = f", cod fiscal {duplicate.fiscal_code}" if duplicate.fiscal_code else ""
    PartnerNote.objects.create(partner=keep, kind="note", author=user, text=f"Unit cu dublura „{duplicate.name}”{code}.")
    AuditEntry.objects.create(action="merge", label=f"Parteneri uniți: {duplicate.name} → {keep.name}"[:100], user=user)
    return {"moved": moved, "left": left}
