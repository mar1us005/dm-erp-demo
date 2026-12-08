"""Sincronizare directa cu 1C dintr-un singur clic.

Aplicatia pune o cerere in coada, iar agentul de pe server comanda 1C. Datele merg
intr-un singur sens: nomenclatorul se preia o data din 1C, apoi aplicatia este sursa.
"""
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from catalog.models import Currency, Product, Unit, VatRate, Warehouse
from core.exceptions import BusinessError
from documents.models import Document
from efactura.models import EInvoice, IncomingInvoice
from partners.models import Partner

from . import base, services
from .models import ExchangeItem, SyncJob
from .onec import CodeTaken  # noqa: F401  (folosit de cine trateaza codurile ocupate)


def _sync(company, connector):
    from .catalog_sync import sync_catalog

    return sync_catalog(company, connector)

def _send_changes(company, connector):
    from .catalog_sync import send_catalog

    return send_catalog(company, connector)


def _check(company, connector):
    from .catalog_sync import check_catalog

    return check_catalog(company, connector)


def _bank_read(company, connector, params=None):
    from datetime import date

    from . import bank

    params = params or {}
    start = date.fromisoformat(params["date_from"]) if params.get("date_from") else None
    end = date.fromisoformat(params["date_to"]) if params.get("date_to") else None
    return bank.read(company, connector, start, end)


def _bank_push(company, connector, params=None):
    from . import bank

    return bank.push(company, connector, params)


def _bank_rules(company, connector, params=None):
    from . import bank

    return bank.import_rules(company, connector)


ACTIONS = ("import", "push", "sync", "send", "check", "bank_read", "bank_push", "bank_rules")
OPEN_STATES = (ExchangeItem.PENDING, ExchangeItem.ERROR)
MODELS = {"product": Product, "partner": Partner}


def configured():
    return bool(base.current())


def payload(kind, obj):
    if kind == "product":
        return services._product(obj)
    if kind == "partner":
        return services._partner(obj)
    return {"name": obj.name}


def request_job(company, action, params=None):
    if action not in ACTIONS:
        raise BusinessError("Acțiune necunoscută.")
    if not configured():
        raise BusinessError("Legătura cu 1C nu este configurată pe server.")
    if action != "check":
        # Verificarea automata care inca asteapta nu trebuie sa blocheze o cerere a operatorului.
        SyncJob.objects.filter(company=company, state=SyncJob.QUEUED, action="check").delete()
    if SyncJob.objects.filter(company=company, state__in=(SyncJob.QUEUED, SyncJob.RUNNING)).exists():
        raise BusinessError("O sincronizare este deja în lucru.")
    return SyncJob.objects.create(company=company, action=action, params=params or {})


def queue_checks():
    """Agentul cere singur o verificare a noutatilor din 1C, cand nu are alta treaba si a trecut destul timp."""
    from datetime import timedelta

    from core.models import Company

    minutes = settings.ONEC_CHECK_MINUTES
    if minutes <= 0 or not configured():
        return 0
    edge = timezone.now() - timedelta(minutes=minutes)
    asked = 0
    for company in Company.objects.all():
        jobs = SyncJob.objects.filter(company=company)
        if jobs.filter(state__in=(SyncJob.QUEUED, SyncJob.RUNNING)).exists():
            continue
        if jobs.filter(action__in=("check", "sync"), finished_at__gte=edge).exists():
            continue
        SyncJob.objects.create(company=company, action="check")
        asked += 1
    return asked


def status(company):
    job = SyncJob.objects.filter(company=company).first()
    data = None
    if job:
        data = {
            "id": job.id,
            "action": job.action,
            "state": job.state,
            "message": job.message,
            "result": job.result,
            "created_at": job.created_at,
            "finished_at": job.finished_at,
        }
    return {"onec_configured": configured(), "base": base.name(), "job": data}


def _same_base(path):
    return base.same(path, base.current())


def run_job(job, open_connector):
    job.state = SyncJob.RUNNING
    job.save(update_fields=["state"])
    connector = None
    try:
        connector = open_connector()
        if not _same_base(connector.base_path()):
            raise BusinessError("1C a deschis altă bază decât cea configurată. Nu am scris nimic.")
        if job.action.startswith("bank_"):
            work = {"bank_read": _bank_read, "bank_push": _bank_push, "bank_rules": _bank_rules}[job.action]
            job.result = work(job.company, connector, job.params)
        else:
            work = {"import": _import, "push": _push, "sync": _sync, "send": _send_changes, "check": _check}[job.action]
            job.result = work(job.company, connector)
        job.state = SyncJob.DONE
    except Exception as error:  # Orice eroare din 1C trebuie sa ajunga la operator.
        job.state = SyncJob.ERROR
        job.message = str(error)[:500]
    finally:
        if connector is not None:
            connector.close()
        job.finished_at = timezone.now()
        job.save()
    return job


def run_next(open_connector):
    job = SyncJob.objects.filter(state=SyncJob.QUEUED).order_by("id").first()
    return run_job(job, open_connector) if job else None


def close_stale_jobs():
    SyncJob.objects.filter(state=SyncJob.RUNNING).update(
        state=SyncJob.ERROR, message="Agentul a fost oprit în timpul lucrului.", finished_at=timezone.now()
    )


def _item(company, kind, object_id):
    return ExchangeItem.objects.filter(company=company, kind=kind, object_id=object_id).first()


def _link(company, kind, obj, code):
    """Leaga obiectul de codul 1C. O legatura existenta nu se atinge, ca sa nu pierdem schimbarile."""
    if _item(company, kind, obj.pk):
        return
    ExchangeItem.objects.create(
        company=company,
        kind=kind,
        object_id=obj.pk,
        label=str(obj)[:250],
        code_1c=code,
        state=ExchangeItem.CONFIRMED,
        version=1,
        payload_hash=services._hash(payload(kind, obj)),
    )


def _linked_object(company, kind, code):
    item = ExchangeItem.objects.filter(company=company, kind=kind, code_1c=code).first()
    return item.object_id if item else None


def _import_lists(connector):
    """Unitatile, cotele TVA si valutele vin mereu din 1C: produsul alege doar ce exista acolo."""
    lists = connector.references()
    for row in lists["units"]:
        Unit.objects.update_or_create(code=row["code"][:10], defaults={"name": row["name"][:25]})
    for row in lists["vat_rates"]:
        VatRate.objects.update_or_create(
            code=row["code"][:5], defaults={"name": row["name"][:25], "rate": Decimal(str(row["rate"] or 0))}
        )
    for row in lists["currencies"]:
        Currency.objects.update_or_create(code=row["code"][:10], defaults={"name": row["name"][:50]})
    return {key: len(rows) for key, rows in lists.items()}


def _product_defaults(row):
    vat = VatRate.objects.filter(code=row.get("vat_code") or "-").first()
    defaults = {
        "name": row["name"][:250],
        "barcode": row["barcode"][:50],
        "unit": (row["unit"] or "buc")[:25],
        "kind": row.get("kind") or Product.GOODS,
        # Marfa se tine implicit pe serii; serviciile nu au serii.
        "tracks_serials": (row.get("kind") or Product.GOODS) == Product.GOODS,
        "vat": vat,
        "currency": Currency.objects.filter(code=row.get("currency_code") or "-").first(),
    }
    if vat:
        defaults["vat_rate"] = vat.rate
    return defaults


@transaction.atomic
def _import(company, connector):
    counts = {"products": 0, "partners": 0, "warehouses": 0, "duplicates": []}
    counts["lists"] = _import_lists(connector)
    for row in connector.warehouses():
        if not _linked_object(company, "warehouse", row["code"]):
            warehouse, _ = Warehouse.objects.get_or_create(company=company, name=row["name"][:100])
            _link(company, "warehouse", warehouse, row["code"])
        counts["warehouses"] += 1
    for row in connector.products():
        if not _linked_object(company, "product", row["code"]):
            product, _ = Product.objects.get_or_create(code=row["code"][:30], defaults=_product_defaults(row))
            _link(company, "product", product, row["code"])
        counts["products"] += 1
    from .catalog_sync import is_separator

    for row in connector.partners():
        if is_separator(row["name"]):
            continue
        counts["partners"] += 1
        if _linked_object(company, "partner", row["code"]):
            continue
        partner, twin = _import_partner(company, row)
        if twin:
            counts["duplicates"].append(
                {"name": row["name"], "code": row["code"], "kept_code": twin.code_1c, "kept_name": twin.label}
            )
        _link(company, "partner", partner, row["code"])
    return counts


def _import_partner(company, row):
    """Fiecare rand din 1C ramane partener separat, chiar cu acelasi cod fiscal sau nume."""
    if row["fiscal_code"]:
        same = Partner.objects.filter(fiscal_code=row["fiscal_code"])
    else:
        same = Partner.objects.filter(name=row["name"][:200], fiscal_code="")
    twin = None
    for partner in same.order_by("id"):
        item = _item(company, "partner", partner.pk)
        if item is None or not item.code_1c:
            return partner, None
        twin = twin or item
    partner = Partner.objects.create(
        name=row["name"][:200],
        fiscal_code=row["fiscal_code"][:20],
        vat_code=row["vat_code"][:20],
        address=row["address"][:250],
    )
    return partner, twin


def _fail(item, message, result):
    item.state = ExchangeItem.ERROR
    item.message = str(message)[:500]
    item.save()
    result["errors"].append({"label": item.label, "message": item.message})


def _done(item, code, payload_hash):
    item.state = ExchangeItem.CONFIRMED
    item.code_1c = str(code)[:50]
    item.version += 1
    item.payload_hash = payload_hash
    item.message = ""
    item.save()


def _product_data(product):
    unit = Unit.objects.filter(name=product.unit).first()
    return {
        "code": product.code,
        "name": services._ansi(product.name),
        "barcode": product.barcode,
        "kind": product.kind,
        "unit_code": unit.code if unit else "",
        "vat_code": product.vat.code if product.vat else "",
        "currency_code": product.currency.code if product.currency else "",
    }


def _partner_data(partner):
    """Toata fisa de contragent din 1C: datele generale si conturile bancare."""
    return {
        "name": services._ansi(partner.name),
        "fiscal_code": partner.fiscal_code,
        "vat_code": partner.vat_code,
        "kind": partner.kind,
        "address": services._ansi(partner.address)[:85],
        "postal_address": services._ansi(partner.postal_address)[:85],
        "phones": services._ansi(partner.phone)[:50],
        "city": services._ansi(partner.city)[:30],
        "non_resident": partner.non_resident,
        "accounts": [
            {
                "code": account.code_1c, "name": services._ansi(account.name)[:50], "account": account.account[:30],
                "account2": account.account2[:30], "bank_code": account.bank.code_1c if account.bank else "", "main": account.main,
            }
            for account in partner.accounts.select_related("bank")
        ],
    }


def _push_references(company, connector, kind, result):
    save = connector.save_product if kind == "product" else connector.save_partner
    build = _product_data if kind == "product" else _partner_data
    items = ExchangeItem.objects.filter(company=company, kind=kind, state__in=OPEN_STATES)
    for item in items.order_by("id"):
        obj = MODELS[kind].objects.filter(pk=item.object_id).first()
        if obj is None:
            continue
        try:
            code = save(item.code_1c, build(obj))
        except Exception as error:  # Un obiect refuzat nu le opreste pe celelalte.
            _fail(item, error, result)
            continue
        _done(item, code, services._hash(payload(kind, obj)))
        result[f"{kind}s"] += 1


def _code(company, kind, object_id):
    item = ExchangeItem.objects.filter(company=company, kind=kind, object_id=object_id).first()
    return item.code_1c if item else ""


def _document_data(doc, source):
    from documents import accounting

    company = doc.company
    purchase = doc.doc_type != "invoice"
    accounts = accounting.of_document(doc) if purchase else {}
    sale = {} if purchase else accounting.of_sale(doc)
    lines = []
    for line in doc.lines.select_related("product"):
        code = _code(company, "product", line.product_id)
        if not code:
            raise BusinessError(f"Produsul {line.product.name} nu este în 1C.")
        account = accounting.line_account(line, accounts) if purchase else ""
        if account and not accounting.is_stock(account):
            # In 1C randul pe un cont de cheltuieli are alta analitica decat produsul si depozitul (articolul de
            # cheltuieli). Pana se leaga aceste articole, randul nu pleaca: mai bine deloc decat gresit.
            raise BusinessError(
                f"{line.product.name} merge pe contul {account}, care în 1C cere articolul de cheltuieli. "
                "Documentul nu a plecat; introdu-l în 1C de mână până legăm articolele."
            )
        lines.append(
            {"product_code": code, "qty": line.qty, "amount": line.amount + line.vat_amount, "vat": line.vat_amount,
             "account": account, "vat_code": _vat_code(line.vat_rate)}
        )
    partner_code = _code(company, "partner", doc.partner_id)
    if not partner_code:
        raise BusinessError(f"Partenerul {doc.partner.name} nu este în 1C.")
    from . import invoice_flow

    # Ce completeaza contabilul pe o factura reala (verificat cu deploy/probes/probe_invoice_fields.py).
    delivery = {} if purchase else {"delivery": invoice_flow.delivery(doc)}
    return {
        **delivery,
        "kind": "sale" if doc.doc_type == "invoice" else "purchase",
        "date": doc.date,
        "seria": source.seria,
        "number": source.number,
        "partner_code": partner_code,
        "warehouse_code": _code(company, "warehouse", doc.warehouse_id),
        "lines": lines,
        # Vanzarea: conturile din schema contabila de vanzare (sau cele alese pe document). La intrare contul marfii
        # e cel de pe server, ca pana acum.
        "revenue_account": sale.get("revenue") or settings.ONEC_REVENUE_ACCOUNT,
        "cost_account": sale.get("cost") or settings.ONEC_COST_ACCOUNT,
        "goods_account": sale.get("goods") or settings.ONEC_GOODS_ACCOUNT,
        "buyer_account": sale.get("buyer", ""),
        # Setarile contabile ale intrarii: conturile din antetul documentului 1C.
        "supplier_account": accounts.get("supplier", ""),
        "default_account": accounts.get("debit", ""),
        "vat_account": accounts.get("vat", "") or sale.get("vat", ""),
    }


def _vat_code(rate):
    """Codul cotei de TVA din „СтавкиНДС” (adus din 1C in lista de cote); 20% fara cod ramane codul 1, ca pana acum."""
    row = VatRate.objects.filter(rate=rate).exclude(code="").order_by("code").first()
    if row:
        return row.code
    return "1" if rate == 20 else ""


def _vat_problem(doc):
    """Cota de pe un rand trebuie sa existe in 1C; altfel documentul ar pleca cu alta cota."""
    for line in doc.lines.all():
        if not _vat_code(line.vat_rate):
            return f"are TVA {line.vat_rate.normalize():f}%, iar cota aceasta nu este în lista de cote adusă din 1C"
    return ""


def _read_back(connector, item, doc, data):
    """Dupa inregistrare DM citeste din 1C ce s-a scris si compara cu ce astepta. Rezultatul ramane pe obiect; o citire
    nereusita nu strica trimiterea, care e deja facuta."""
    from django.utils import timezone

    from documents import accounting

    reader = getattr(connector, "document_entries", None)
    if reader is None:
        return
    try:
        actual = reader(data)
        problems = (
            ["Documentul nu a fost găsit în 1C la citirea înapoi."] if actual is None
            else accounting.compare(accounting.expected_entries(doc), actual)
        )
    except Exception as error:  # Orice eroare de citire se arata, nu se arunca.
        actual, problems = None, [f"Înregistrările nu au putut fi citite din 1C: {str(error)[:200]}"]
    header = None
    header_reader = getattr(connector, "document_header", None)
    if doc.doc_type == "invoice" and header_reader is not None and actual is not None:
        # Antetul facturii: ce a ajuns gol in 1C (adrese, transportator, unitati) se spune la fel ca o inregistrare gresita.
        from . import invoice_flow

        try:
            header = header_reader(data)
            problems = problems + (invoice_flow.header_problems(doc, header) if header else [])
        except Exception as error:  # noqa: BLE001
            problems = problems + [f"Antetul facturii nu a putut fi citit din 1C: {str(error)[:200]}"]
    item.readback = {"actual": actual, "problems": problems, "header": header, "time": timezone.now().isoformat()}
    item.save(update_fields=["readback"])


def _costs_data(doc, data):
    """Cheltuielile intrarii pentru „Дополнительные расходы” din 1C: aceeasi zi, legate de intrare (dupa serie si numar),
    pe contul 539.3 si pe agentul fiecarei cheltuieli, in lei si fara TVA, ca la cele introduse de contabil."""
    from documents.details import COST_KINDS

    rows = ((doc.details or {}).get("costs") or []) if doc.doc_type == "receipt" else []
    lines = []
    for row in rows:
        code = _code(doc.company, "partner", row["partner"])
        if not code:
            name = Partner.objects.filter(pk=row["partner"]).values_list("name", flat=True).first() or row["partner"]
            raise BusinessError(f"Agentul cheltuielii, {name}, nu este în 1C.")
        lines.append({"name": row.get("note") or COST_KINDS[row["kind"]], "partner_code": code, "amount": Decimal(row["amount"])})
    if not lines:
        return None
    return {
        "date": data["date"], "seria": data["seria"], "number": data["number"],
        "account": settings.ONEC_RECEIPT_COST_ACCOUNT or "539.3", "lines": lines,
    }


def _source(doc):
    if doc.doc_type == "invoice":
        return EInvoice.objects.filter(document=doc).first()
    return IncomingInvoice.objects.filter(receipt=doc).first()


def _push_documents(company, connector, result):
    if not (settings.ONEC_REVENUE_ACCOUNT and settings.ONEC_COST_ACCOUNT and settings.ONEC_GOODS_ACCOUNT):
        result["warnings"].append("Documentele nu au plecat: conturile pentru 1C nu sunt configurate pe server.")
        return
    items = ExchangeItem.objects.filter(company=company, kind="document", state__in=OPEN_STATES)
    for item in items.order_by("object_id"):
        doc = Document.objects.select_related("company", "partner").get(pk=item.object_id)
        if doc.doc_type not in ("invoice", "receipt"):
            result["unsupported"] += 1
            continue
        source = _source(doc)
        # Legatura directa trimite cota fiecarui rand; doar o cota necunoscuta in 1C opreste documentul.
        from . import invoice_flow

        problem = invoice_flow.stop_reason(doc, source)
        if problem:
            result["skipped"].append({"number": doc.number, "reason": problem})
            continue
        try:
            data = _document_data(doc, source)
            code = connector.post_document(data)
        except Exception as error:  # Un document refuzat nu le opreste pe celelalte.
            _fail(item, error, result)
            continue
        try:
            costs = _costs_data(doc, data)
            if costs:
                poster = getattr(connector, "post_receipt_costs", None)
                if poster is None:
                    raise BusinessError("legătura cu 1C nu știe să trimită cheltuielile pe intrare")
                poster(costs)
        except Exception as error:  # Intrarea a ajuns; cheltuielile se reiau la urmatoarea trimitere, fara dubluri.
            _fail(item, f"Intrarea a ajuns în 1C, dar cheltuielile nu: {error}", result)
            continue
        _done(item, code, "document")
        result["documents"] += 1
        _read_back(connector, item, doc, data)
        if (item.readback or {}).get("problems"):
            result["warnings"].append(f"{doc.number}: înregistrările din 1C diferă de cele așteptate; vezi fila „1C” a documentului.")


def _push(company, connector):
    collected = services.collect(company)
    result = {
        "partners": 0,
        "products": 0,
        "documents": 0,
        "unsupported": 0,
        "errors": [],
        "skipped": [],
        "warnings": [],
        "waiting": collected["waiting"],
    }
    _push_references(company, connector, "partner", result)
    _push_references(company, connector, "product", result)
    _push_documents(company, connector, result)
    return result
