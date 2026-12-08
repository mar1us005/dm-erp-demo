"""Banca: jurnalul pe zile, extrasele, regulile contabile, legatura cu maib si cu 1C."""
from datetime import date
from decimal import Decimal, InvalidOperation

from django.apps import apps
from django.db.models import Min
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from bank import cutover, hub, journal, maib, rules, statements
from bank.journal import fill, is_ready
from bank.models import BankDay, BankImport, BankLine, BankLineChange, BankRule, OneCBankRow
from bank.rules import ACTIVE, remaining
from cash.models import Category, MoneyAccount
from core.exceptions import BusinessError
from core.models import Company
from documents.models import Document
from partners.models import Contract, Partner
from sync1c import bank as onec_bank
from sync1c import direct
from sync1c.models import SyncJob
from sync1c.onec import ACCOUNT_CODE, ELEMENT_CODE, SUBCONTO_KIND

from ..access import needs
from .common import company_from


def _line(line):
    return {
        "id": line.id, "date": line.date, "amount": line.amount, "counterparty": line.counterparty,
        "fiscal_code": line.fiscal_code, "iban": line.iban, "purpose": line.purpose,
        "partner": line.partner_id, "partner_name": line.partner.name if line.partner_id else "",
        "category": line.category_id, "category_name": line.category.name if line.category_id else "",
        "document": line.document_id, "document_number": line.document.number if line.document_id else "",
        "state": line.state, "number": line.number, "transaction_id": line.transaction_id,
        "contract": line.contract_id, "contract_name": line.contract.name if line.contract_id else "",
        "corr_account": line.corr_account, "sub_kind": line.sub_kind, "sub_code": line.sub_code,
        "onec_state": line.onec_state, "onec_doc": line.onec_doc, "iban_account": line.bank_import.account_id,
        "cashflow_code": line.cashflow_code, "transfer": line.transfer, "pair": line.pair_id,
        "rule": line.rule_id, "rule_name": str(line.rule) if line.rule_id else "",
        "invoice": line.invoice_id, "invoice_number": line.invoice.number if line.invoice_id else "",
    }


def _import(item):
    lines = item.lines.select_related("partner", "category", "document", "contract", "rule", "invoice", "bank_import")
    return {
        "id": item.id, "account": item.account_id, "account_name": item.account.name, "filename": item.filename,
        "created_at": item.created_at, "lines": [_line(line) for line in lines],
    }


@api_view(["GET", "POST"])
@permission_classes([needs("admin", read="write")])
def maib_settings(request):
    if request.method == "POST":
        data = request.data
        return Response(maib.save_access(data.get("client_id"), data.get("secret"), bool(data.get("test"))))
    return Response(maib.access_info())


@api_view(["GET", "POST"])
@permission_classes([needs("treasury")])
def maib_accounts(request):
    company = company_from(request)
    if request.method == "POST":
        account = maib.add_account(company, request.data)
        return Response({"id": account.id, "name": account.name}, status=201)
    return Response(maib.link_accounts(company))


@api_view(["GET"])
@permission_classes([needs("treasury")])
def maib_balances(request):
    return Response(maib.compare_balances(company_from(request)))


@api_view(["POST"])
@permission_classes([needs("treasury")])
def maib_statement(request):
    account = get_object_or_404(MoneyAccount, pk=request.data.get("account"))
    try:
        date_from, date_to = date.fromisoformat(request.data.get("date_from", "")), date.fromisoformat(request.data.get("date_to", ""))
    except (TypeError, ValueError):
        raise BusinessError("Alege perioada extrasului.") from None
    item = maib.import_statement(account, date_from, date_to, request.user)
    body = _import(item)
    body["bank_opening"] = None if item.bank_opening is None else f"{item.bank_opening:.2f}"
    body["bank_closing"] = None if item.bank_closing is None else f"{item.bank_closing:.2f}"
    return Response(body, status=201)


def _day_row(row):
    money = ("opening", "in", "out", "closing", "onec_in", "onec_out", "onec_closing")
    return {**row, **{key: None if row[key] is None else f"{row[key]:.2f}" for key in money}}


@api_view(["GET"])
@permission_classes([needs("treasury")])
def bank_journal(request):
    params = request.query_params
    rows = journal.journal(
        account=params.get("account") or None, date_from=params.get("date_from") or None, date_to=params.get("date_to") or None,
    )
    return Response([_day_row(row) for row in rows])


@api_view(["GET", "POST"])
@permission_classes([needs("treasury")])
def bank_journal_day(request):
    source = request.data if request.method == "POST" else request.query_params
    account = get_object_or_404(MoneyAccount, pk=source.get("account"), kind="bank")
    try:
        day = date.fromisoformat(source.get("date") or "")
    except ValueError:
        raise BusinessError("Alege ziua extrasului.") from None
    if request.method == "POST":
        posted = journal.post_day(account, day, request.user)
        return Response({"posted": posted})
    lines = list(journal.day_lines(account, day))
    partners = {line.partner_id for line in lines if line.partner_id}
    contracts = {}
    for contract in Contract.objects.filter(partner_id__in=partners, closed=False).order_by("-is_main", "name"):
        contracts.setdefault(contract.partner_id, []).append({"id": contract.id, "name": str(contract), "kind": contract.kind})
    [summary] = journal.journal(account=account.id, date_from=day, date_to=day) or [None]
    return Response({
        "account": account.id, "account_name": account.name, "date": day,
        "summary": summary and _day_row(summary),
        "lines": [{**_line(line), "contracts": contracts.get(line.partner_id, [])} for line in lines],
    })


@api_view(["GET"])
@permission_classes([needs("treasury")])
def bank_journal_lines(request):
    """Jurnalul pe tranzactii: randurile perioadei, cu ziua lor (solduri maib, DM si 1C)."""
    params = request.query_params
    account, date_from, date_to = params.get("account") or None, params.get("date_from") or None, params.get("date_to") or None
    days = [_day_row(row) for row in journal.journal(account=account, date_from=date_from, date_to=date_to)]
    lines = BankLine.objects.filter(bank_import__account__kind="bank")
    lines = lines.select_related("partner", "category", "document", "contract", "bank_import", "rule", "invoice")
    if account:
        lines = lines.filter(bank_import__account_id=account)
    if date_from:
        lines = lines.filter(date__gte=date_from)
    if date_to:
        lines = lines.filter(date__lte=date_to)
    lines = list(lines.order_by("-date", "bank_import__account_id", "-amount", "id"))
    contracts = {}
    partners = {line.partner_id for line in lines if line.partner_id}
    for contract in Contract.objects.filter(partner_id__in=partners, closed=False):
        contracts.setdefault(contract.partner_id, []).append({"id": contract.id, "name": str(contract), "kind": contract.kind})
    return Response({
        "days": days,
        "lines": [
            {**_line(line), "account": line.bank_import.account_id, "contracts": contracts.get(line.partner_id, [])} for line in lines
        ],
    })


@api_view(["GET"])
@permission_classes([needs("treasury")])
def bank_journal_check(request):
    return Response(onec_bank.check(company_from(request)))


@api_view(["GET", "POST"])
@permission_classes([needs("treasury")])
def bank_journal_onec(request):
    """Citirea din 1C si trimiterea in 1C se fac de agentul de pe server; aici se pune cererea si se vede rezultatul."""
    company = company_from(request)
    if request.method == "POST":
        action = {"read": "bank_read", "push": "bank_push", "rules": "bank_rules"}.get(request.data.get("action"))
        if action is None:
            raise BusinessError("Acțiune necunoscută.")
        params = {key: request.data[key] for key in ("date_from", "date_to") if request.data.get(key)}
        job = direct.request_job(company, action, params)
        return Response({"id": job.id}, status=201)
    job = SyncJob.objects.filter(company=company, action__startswith="bank_").first()
    pending = BankLine.objects.filter(bank_import__account__company=company).exclude(state=BankLine.IGNORED).exclude(onec_state="in1c")
    return Response({
        "configured": direct.configured(),
        "oldest_pending": pending.aggregate(day=Min("date"))["day"],
        "job": job and {"id": job.id, "action": job.action, "state": job.state, "message": job.message, "result": job.result,
                        "created_at": job.created_at, "finished_at": job.finished_at},
    })


def _company_or_none(request):
    value = request.data.get("company") if request.method == "POST" else request.query_params.get("company")
    return Company.objects.filter(pk=value).first() if value else None


@api_view(["GET"])
@permission_classes([needs("treasury")])
def bank_hub_accounts(request):
    return Response(hub.account_cards(_company_or_none(request)))


@api_view(["GET"])
@permission_classes([needs("treasury")])
def bank_hub_plan(request):
    accounts = [int(a) for a in (request.query_params.get("accounts") or "").split(",") if a.strip().isdigit()]
    return Response(hub.plan(_company_or_none(request), accounts or None))


@api_view(["POST"])
@permission_classes([needs("treasury")])
def bank_hub_register(request):
    """Inregistreaza zilele alese: in DM (incasari si plati) si/sau in 1C (extrasele zilelor), in aceasta ordine."""
    keys = [str(k) for k in request.data.get("keys") or []]
    if not keys:
        raise BusinessError("Alege zilele de înregistrat.")
    result = {"posted": 0, "job": None}
    if request.data.get("dm", True):
        for key in keys:
            account_id, _, day = key.partition("|")
            account = get_object_or_404(MoneyAccount, pk=account_id, kind="bank")
            result["posted"] += journal.post_day(account, date.fromisoformat(day), request.user)
    if request.data.get("onec"):
        company = _company_or_none(request) or get_object_or_404(MoneyAccount, pk=keys[0].partition("|")[0]).company
        result["job"] = direct.request_job(company, "bank_push", {"days": keys}).id
    return Response(result)


@api_view(["GET"])
@permission_classes([needs("treasury")])
def bank_hub_history(request):
    account = get_object_or_404(MoneyAccount, pk=request.query_params.get("account"), kind="bank")
    params = request.query_params
    return Response(hub.history(account, params.get("date_from") or None, params.get("date_to") or None))


@api_view(["GET", "POST"])
@permission_classes([needs("treasury")])
def bank_hub_onec_rows(request):
    """GET: randurile din 1C fara pereche in DM. POST {ids}: le preia in DM."""
    if request.method == "POST":
        taken = 0
        for row in OneCBankRow.objects.filter(pk__in=request.data.get("ids") or [], line__isnull=True).select_related("account"):
            hub.take_onec_row(row, request.user)
            taken += 1
        return Response({"taken": taken})
    return Response(hub.onec_rows(_company_or_none(request), request.query_params.get("account") or None))


@api_view(["GET"])
@permission_classes([needs("treasury")])
def bank_hub_print(request):
    """Extrasul pe perioada aleasa, de tiparit sau de salvat PDF, pentru comparatia cu PDF-ul din banca."""
    account = get_object_or_404(MoneyAccount, pk=request.query_params.get("account"), kind="bank")
    try:
        start, end = date.fromisoformat(request.query_params.get("date_from", "")), date.fromisoformat(request.query_params.get("date_to", ""))  # noqa: E501 - HTML
    except ValueError:
        raise BusinessError("Alege perioada.") from None
    return HttpResponse(hub.statement_html(account, start, end), content_type="text/html; charset=utf-8")


@api_view(["GET"])
@permission_classes([needs("treasury")])
def partner_balances_1c(request):
    return Response(hub.partner_balances(_company_or_none(request)))


@api_view(["POST"])
@permission_classes([needs("treasury")])
def bank_journal_pull(request):
    if not maib.is_configured():
        raise BusinessError("Completează accesul la maib în Service → maib business.")
    since = None
    if request.data.get("date_from"):
        try:
            since = date.fromisoformat(request.data["date_from"])
        except ValueError:
            raise BusinessError("Data de început nu e validă.") from None
    return Response(journal.pull_all(days=int(request.data.get("days") or 3), user=request.user, since=since))


@api_view(["GET", "POST"])
@permission_classes([needs("treasury")])
def bank_imports(request):
    if request.method == "POST":
        account = get_object_or_404(MoneyAccount, pk=request.data.get("account"))
        upload = request.FILES.get("file")
        if upload is None:
            raise BusinessError("Alege fișierul extrasului.")
        if upload.size > 10 * 1024 * 1024:
            raise BusinessError("Fișierul este prea mare (peste 10 MB).")
        item = statements.import_file(account, upload.read(), upload.name, request.user)
        return Response(_import(item), status=201)
    items = BankImport.objects.select_related("account")[:30]
    return Response([
        {"id": item.id, "account_name": item.account.name, "filename": item.filename, "created_at": item.created_at,
         "lines": item.lines.count(), "waiting": item.lines.exclude(state__in=("posted", "ignored")).count()}
        for item in items
    ])


@api_view(["GET"])
@permission_classes([needs("treasury")])
def bank_import_detail(request, pk):
    return Response(_import(get_object_or_404(BankImport.objects.select_related("account"), pk=pk)))


@api_view(["POST"])
@permission_classes([needs("treasury")])
def bank_import_post(request, pk):
    return Response({"posted": statements.post_ready(get_object_or_404(BankImport, pk=pk), request.user)})


def _locked(line):
    return BankDay.objects.filter(account_id=line.bank_import.account_id, date=line.date, locked=True).exists()


def _bank_line(pk):
    related = ("partner", "category", "document", "contract", "rule", "invoice", "bank_import__account")
    return get_object_or_404(BankLine.objects.select_related(*related), pk=pk)


TRACKED = {"partner": "partner", "category": "category", "contract": "contract", "corr_account": "corr_account",
           "invoice": "invoice", "transfer": "transfer", "state": "state", "cashflow_code": "cashflow_code"}


def _snapshot(line):
    return {key: str(getattr(line, field) or "") for key, field in TRACKED.items()}


def _history(line, before, user):
    after = _snapshot(line)
    for key, old in before.items():
        if after[key] != old:
            BankLineChange.objects.create(line=line, user=user, field=key, old=old[:200], new=after[key][:200])


@api_view(["GET", "PATCH"])
@permission_classes([needs("treasury")])
def bank_line(request, pk):
    line = _bank_line(pk)
    if request.method == "GET":
        return Response({**_line(line), "history": [
            {"field": c.field, "old": c.old, "new": c.new, "user": c.user.username if c.user_id else "", "at": c.at}
            for c in line.changes.select_related("user")[:50]
        ]})
    if line.state == BankLine.POSTED:
        raise BusinessError("Rândul este deja înregistrat.")
    if _locked(line):
        raise BusinessError("Ziua e închisă: e trimisă în 1C și soldurile se potrivesc. Redeschide ziua ca să schimbi.")
    before = _snapshot(line)
    data = request.data
    manual = False
    if "partner" in data:
        line.partner = Partner.objects.filter(pk=data["partner"]).first() if data["partner"] else None
        # Alt partener: contractul, factura si contul 1C se propun din nou, daca nu le alegi chiar acum.
        line.contract = line.invoice = None
        if "corr_account" not in data:
            line.corr_account = ""
        manual = True
    if "category" in data:
        line.category = Category.objects.filter(pk=data["category"]).first() if data["category"] else None
        manual = True
    if "contract" in data:
        line.contract = Contract.objects.filter(pk=data["contract"], partner_id=line.partner_id).first() if data["contract"] else None
    if "invoice" in data:
        doc_type = "invoice" if line.amount > 0 else "receipt"
        found = Document.objects.filter(pk=data["invoice"], partner_id=line.partner_id, doc_type=doc_type).first()
        line.invoice = found if data["invoice"] else None
    if "transfer" in data:
        line.transfer = bool(data["transfer"])
        line.pair = None if not line.transfer else line.pair
    if "cashflow_code" in data:
        line.cashflow_code = str(data["cashflow_code"] or "").strip()[:30]
    if "corr_account" in data:
        corr = str(data["corr_account"] or "").strip()
        if corr and not ACCOUNT_CODE.match(corr):
            raise BusinessError("Contul 1C se scrie ca 221.1 sau 713.9.")
        line.corr_account = corr
        line.sub_kind = line.sub_code = line.sub2_kind = line.sub2_code = ""
        manual = True
    fill(line)
    if data.get("ignore"):
        line.state = BankLine.IGNORED
    else:
        line.state = BankLine.READY if is_ready(line) else BankLine.NEW
    line.save()
    _history(line, before, request.user)
    body = _line(line)
    # Dupa o alegere facuta de mana, ecranul propune sa tina minte regula.
    body["suggest_rule"] = manual and line.state == BankLine.READY and {"by": "fiscal" if line.fiscal_code else "text"}
    return Response(body)


@api_view(["GET"])
@permission_classes([needs("treasury")])
def bank_line_invoices(request, pk):
    line = _bank_line(pk)
    if not line.partner_id:
        return Response([])
    doc_type = "invoice" if line.amount > 0 else "receipt"
    docs = Document.objects.filter(doc_type=doc_type, partner_id=line.partner_id, status__in=ACTIVE).filter(
        paid=False,
    ).order_by("-date")[:50]
    return Response([
        {"id": d.id, "number": d.number, "date": d.date, "total": f"{d.total:.2f}", "remaining": f"{remaining(d):.2f}"} for d in docs
    ])


@api_view(["POST"])
@permission_classes([needs("treasury")])
def bank_line_learn(request, pk):
    line = _bank_line(pk)
    try:
        rule, changed = rules.learn(line, request.data.get("by") or "fiscal", request.data.get("words") or "", request.user)
    except ValueError as error:
        raise BusinessError(str(error)) from None
    return Response({"rule": rule.id, "name": str(rule), "changed": changed}, status=201)


@api_view(["POST"])
@permission_classes([needs("treasury")])
def bank_line_partner(request, pk):
    line = _bank_line(pk)
    if _locked(line):
        raise BusinessError("Ziua e închisă. Redeschide ziua ca să schimbi.")
    before = _snapshot(line)
    partner = rules.partner_from_line(line, use_sfs=request.data.get("sfs", True) is not False)
    line.partner, line.corr_account = partner, ""
    fill(line)
    line.state = BankLine.READY if is_ready(line) else BankLine.NEW
    line.save()
    _history(line, before, request.user)
    # Alte randuri nerezolvate cu acelasi cod fiscal primesc acelasi partener.
    others = 0
    if line.fiscal_code:
        same = rules.open_lines(line).filter(fiscal_code=line.fiscal_code, partner__isnull=True)
        for other in same.select_related("bank_import__account"):
            other.partner = partner
            fill(other)
            other.state = BankLine.READY if is_ready(other) else BankLine.NEW
            other.save()
            others += 1
    return Response({**_line(line), "partner_created": partner.name, "others": others}, status=201)


@api_view(["POST"])
@permission_classes([needs("treasury")])
def bank_day_reopen(request):
    account = get_object_or_404(MoneyAccount, pk=request.data.get("account"), kind="bank")
    try:
        day = date.fromisoformat(request.data.get("date") or "")
    except ValueError:
        raise BusinessError("Alege ziua.") from None
    BankDay.objects.filter(account=account, date=day).update(locked=False, locked_at=None)
    lines = BankLine.objects.filter(bank_import__account=account, date=day).exclude(state=BankLine.IGNORED)
    for line in lines:
        BankLineChange.objects.create(line=line, user=request.user, field="day", old="închisă", new="redeschisă")
    # Ziua se retrimite toata; in 1C randurile cu acelasi numar se inlocuiesc, deci nu se dubleaza.
    lines.update(onec_state="")
    return Response({"reopened": True})


@api_view(["GET", "POST"])
@permission_classes([needs("treasury")])
def bank_rules(request):
    if request.method == "POST":
        rule = _rule_from(request.data, BankRule())
        rule.save()
        return Response({**_rule(rule), "changed": rules.reapply(rule)}, status=201)
    return Response([_rule(rule) for rule in BankRule.objects.select_related("category", "account", "partner", "set_partner", "contract")])


@api_view(["PATCH", "DELETE"])
@permission_classes([needs("treasury")])
def bank_rule(request, pk):
    rule = get_object_or_404(BankRule, pk=pk)
    if request.method == "DELETE":
        rule.delete()
        return Response(status=204)
    rule = _rule_from(request.data, rule)
    rule.save()
    return Response({**_rule(rule), "changed": rules.reapply(rule) if rule.active else 0})


@api_view(["POST"])
@permission_classes([needs("treasury")])
def bank_rule_preview(request):
    return Response(rules.preview(_rule_from(request.data, BankRule())))


RULE_TEXT = ("name", "direction", "words", "fiscal_code", "iban", "corr_account", "sub_kind", "sub_code", "sub2_kind", "sub2_code",
             "cashflow_code")
RULE_LINKS = {"account": "cash.MoneyAccount", "partner": "partners.Partner", "set_partner": "partners.Partner",
              "category": "cash.Category", "contract": "partners.Contract"}


def _rule_from(data, rule):
    for field in RULE_TEXT:
        if field in data:
            setattr(rule, field, str(data[field] or "").strip()[:rule._meta.get_field(field).max_length])
    for field, model in RULE_LINKS.items():
        if field in data:
            found = apps.get_model(model).objects.filter(pk=data[field]).values_list("pk", flat=True).first() if data[field] else None
            setattr(rule, f"{field}_id", found)
    for field in ("amount_min", "amount_max"):
        if field in data:
            try:
                setattr(rule, field, Decimal(str(data[field])) if data[field] not in (None, "") else None)
            except InvalidOperation:
                raise BusinessError("Suma din regulă nu e un număr.") from None
    for field in ("active", "with_partner", "transfer"):
        if field in data:
            setattr(rule, field, bool(data[field]))
    if "order" in data:
        rule.order = max(0, min(int(data["order"] or 0), 32000))
    if rule.direction not in ("", "in", "out"):
        raise BusinessError("Sensul regulii e intrare, ieșire sau oricare.")
    if rule.corr_account and not ACCOUNT_CODE.match(rule.corr_account):
        raise BusinessError("Contul 1C se scrie ca 221.1 sau 713.9.")
    for kind, code in ((rule.sub_kind, rule.sub_code), (rule.sub2_kind, rule.sub2_code)):
        if (kind or code) and not (SUBCONTO_KIND.match(kind) and ELEMENT_CODE.match(code)):
            raise BusinessError("Subconto-ul se scrie ca „Затраты” și codul „12/10”.")
    if rule.cashflow_code and not ELEMENT_CODE.match(rule.cashflow_code):
        raise BusinessError("Articolul de flux se scrie ca „1/2”.")
    return rule


def _rule(rule):
    return {
        "id": rule.id, "name": rule.name, "active": rule.active, "order": rule.order, "source": rule.source,
        "direction": rule.direction, "account": rule.account_id, "words": rule.words, "fiscal_code": rule.fiscal_code, "iban": rule.iban,
        "partner": rule.partner_id, "with_partner": rule.with_partner,
        "amount_min": None if rule.amount_min is None else f"{rule.amount_min:.2f}",
        "amount_max": None if rule.amount_max is None else f"{rule.amount_max:.2f}",
        "corr_account": rule.corr_account, "sub_kind": rule.sub_kind, "sub_code": rule.sub_code, "sub2_kind": rule.sub2_kind,
        "sub2_code": rule.sub2_code, "cashflow_code": rule.cashflow_code, "category": rule.category_id,
        "set_partner": rule.set_partner_id, "contract": rule.contract_id, "transfer": rule.transfer,
    }


def _cutover_day(value):
    try:
        return date.fromisoformat(value or "")
    except ValueError:
        raise BusinessError("Alege ziua de trecere.") from None


@api_view(["GET", "POST"])
@permission_classes([needs("treasury")])
def bank_cutover(request):
    """Trecerea bancii pe DM: GET arata ce ar aduce ziua aleasa, POST fixeaza ziua si pregateste soldurile initiale in ciorna."""
    company = company_from(request)
    source = "bank" if (request.data.get("source") or request.query_params.get("source")) == "bank" else "onec"
    if request.method == "POST":
        day = _cutover_day(request.data.get("day"))
        if day > date.today():
            raise BusinessError("Ziua de trecere nu poate fi în viitor.")
        created = cutover.apply(company, day, request.user, source, fresh=bool(request.data.get("fresh")))
        return Response({**cutover.status(company), "created": created})
    current = cutover.cutover_day(company)
    asked = request.query_params.get("day")
    day = _cutover_day(asked) if asked else current or date.today()
    return Response({**cutover.status(company), "asked": day, "source": source, **cutover.preview(company, day, source)})


@api_view(["POST"])
@permission_classes([needs("treasury")])
def bank_cutover_post(request):
    company = company_from(request)
    result = cutover.post_drafts(company, request.user)
    return Response({**cutover.status(company), "done": result["posted"], "errors": result["errors"]})
