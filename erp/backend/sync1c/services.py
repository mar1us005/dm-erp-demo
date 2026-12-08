"""Transfer intr-un singur sens catre 1C, cu confirmare si reconciliere.

Aplicatia este sursa. Pachetul este XML neutru; adaptarea la o configuratie 1C
concreta se face in procesarea de import din 1C, nu aici.
"""
import hashlib
import json
import uuid
from datetime import date as Date
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from xml.etree.ElementTree import Element, SubElement, tostring

from defusedxml import ElementTree as SafeTree
from defusedxml.common import DefusedXmlException
from django.db import transaction
from django.db.models import Max, Sum

from cash.models import Category, MoneyAccount
from cash.services import account_balance
from catalog.models import Product, Warehouse
from catalog.services import synced_products
from core.exceptions import BusinessError
from documents.models import Document
from documents.registry import get_handler
from efactura.models import EInvoice
from efactura.xml import row_attributes
from partners.models import Partner
from settlements.services import partner_balance
from stock.models import StockMove
from stock.services import stock_on_hand

from .models import ExchangeItem, ExchangePackage

# In 1C pleaca doar intrarile si iesirile (facturile); restul documentelor raman in DM.
EXPORTED_TYPES = ("receipt", "invoice")
SIGNED_STATUSES = (1, 3, 6, 7, 8, 10)
ACTIVE = (Document.POSTED, Document.PROTECTED)
PROCESSING_VAT_RATE = Decimal("20")
# 1C 7.7 lucreaza in windows-1251: Ș si Ț devin "?", deci le trimitem fara semne.
ANSI_LETTERS = str.maketrans("ȘșŞşȚțŢţĂăÂâÎî", "SsSsTtTtAaAaIi")
REFERENCE_ORDER = ("warehouse", "money_account", "category", "partner", "product")


def _hash(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _product(item):
    data = {
        "code": item.code, "name": item.name, "barcode": item.barcode, "unit": item.unit,
        "vat_rate": f"{item.vat_rate:.2f}", "tracks_serials": item.tracks_serials,
    }
    # Campurile noi intra doar cand sunt completate, ca produsele deja trimise sa nu plece din nou in 1C.
    if item.kind != Product.GOODS:
        data["kind"] = item.kind
    if item.vat_id:
        data["vat"] = item.vat.code
    if item.currency_id:
        data["currency"] = item.currency.code
    return data


def _partner(item):
    data = {
        "name": item.name, "fiscal_code": item.fiscal_code, "vat_code": item.vat_code, "address": item.address,
        "iban": item.iban,
    }
    # Campurile noi intra in amprenta doar cand au valoare: partenerii deja trimisi nu pleaca din nou degeaba.
    extra = {
        "kind": item.kind if item.kind != "organization" else "",
        "postal_address": item.postal_address, "phone": item.phone, "city": item.city,
        "non_resident": item.non_resident or "",
        "accounts": [
            [a.name, a.account, a.account2, a.bank.code_1c if a.bank else "", a.main] for a in item.accounts.select_related("bank")
        ] if item.pk else [],
    }
    data.update({key: value for key, value in extra.items() if value})
    return data


def _references(company):
    yield "warehouse", Warehouse.objects.filter(company=company, kind=Warehouse.REAL), lambda w: {"name": w.name}
    yield "money_account", MoneyAccount.objects.filter(company=company), lambda a: {
        "name": a.name, "kind": a.kind, "iban": a.iban,
    }
    yield "category", Category.objects.all(), lambda c: {"name": c.name, "kind": c.kind}
    yield "partner", Partner.objects.all(), _partner
    yield "product", synced_products().select_related("vat", "currency"), _product


def _queue(company, kind, obj, data, label):
    item, _ = ExchangeItem.objects.get_or_create(
        company=company, kind=kind, object_id=obj.pk, defaults={"label": str(label)[:250]}
    )
    if item.payload_hash != _hash(data) and item.state != ExchangeItem.PENDING:
        item.state = ExchangeItem.PENDING
        item.label = str(label)[:250]
        item.save(update_fields=["state", "label", "updated_at"])
    return item


def _invoice_ready(doc):
    if not doc.company.sync_requires_efactura:
        return True, False
    einvoice = EInvoice.objects.filter(document=doc).first()
    if einvoice and einvoice.invoice_status in SIGNED_STATUSES:
        return True, False
    closed = einvoice is not None and einvoice.state == "sent" and einvoice.invoice_status in (2, 5)
    return False, not closed


def queue_references(company, kinds=("partner", "product")):
    """Pune in coada doar nomenclatoarele (fara documente), pentru sincronizarea din lista."""
    for kind, objects, payload in _references(company):
        if kind in kinds:
            for obj in objects:
                _queue(company, kind, obj, payload(obj), obj)


def queue_product(product):
    """Dupa o modificare in aplicatie: produsul asteapta sa plece in 1C."""
    from core.models import Company

    if product.pk not in set(synced_products().filter(pk=product.pk).values_list("id", flat=True)):
        return
    for company in Company.objects.all():
        _queue(company, "product", product, _product(product), product)


@transaction.atomic
def collect(company):
    """Pune in coada tot ce s-a schimbat si poate pleca in 1C."""
    for kind, objects, payload in _references(company):
        for obj in objects:
            _queue(company, kind, obj, payload(obj), obj)
    waiting = []
    documents = Document.objects.filter(company=company, doc_type__in=EXPORTED_TYPES, status__in=ACTIVE)
    # Documentele pe contracte „Numerar” raman doar in DM; cele pe „Bancă” pleaca in 1C ca documente simple.
    cash = documents.filter(contract__kind="cash")
    ExchangeItem.objects.filter(
        company=company, kind="document", state=ExchangeItem.PENDING, object_id__in=cash.values("id")
    ).delete()
    documents = documents.exclude(contract__kind="cash")
    # Ce a ramas in coada din felurile care nu mai pleaca (sau ce nu e document DM) iese din coada.
    ExchangeItem.objects.filter(company=company, kind="document", state__in=(ExchangeItem.PENDING, ExchangeItem.ERROR)).exclude(
        object_id__in=Document.objects.filter(doc_type__in=EXPORTED_TYPES).values("id")
    ).delete()
    for doc in documents.select_related("company").order_by("date", "id"):
        if doc.doc_type == "invoice":
            ready, wait = _invoice_ready(doc)
            if not ready:
                if wait:
                    waiting.append(doc.number)
                continue
        ExchangeItem.objects.get_or_create(
            company=company, kind="document", object_id=doc.pk, defaults={"label": str(doc.number)}
        )
    pending = ExchangeItem.objects.filter(company=company, state=ExchangeItem.PENDING).count()
    return {"pending": pending, "waiting": waiting}


def _uid(company, kind, object_id):
    if object_id is None:
        return ""
    item = ExchangeItem.objects.filter(company=company, kind=kind, object_id=object_id).first()
    return str(item.uid) if item else ""


def _plain(value):
    return f"{Decimal(value).normalize():f}"


def _document_node(parent, item, doc):
    company = doc.company
    attributes = {
        "uid": str(item.uid),
        "version": str(item.version),
        "type": doc.doc_type,
        "title": get_handler(doc.doc_type).title,
        "number": doc.number,
        "date": doc.date.isoformat(),
        "total": f"{doc.total:.2f}",
        "vat": f"{doc.vat_total:.2f}",
        "partner": _uid(company, "partner", doc.partner_id),
        "warehouse": _uid(company, "warehouse", doc.warehouse_id),
        "toWarehouse": _uid(company, "warehouse", doc.to_warehouse_id),
        "account": _uid(company, "money_account", doc.money_account_id),
        "toAccount": _uid(company, "money_account", doc.to_money_account_id),
        "category": _uid(company, "category", doc.category_id),
        "source": _uid(company, "document", doc.source_id),
    }
    einvoice = EInvoice.objects.filter(document=doc).first()
    if einvoice:
        attributes.update(fiscalSeries=einvoice.seria, fiscalNumber=einvoice.number)
    node = SubElement(parent, "Document", {key: value for key, value in attributes.items() if value})
    for line in doc.lines.all():
        cost = StockMove.objects.filter(line=line).aggregate(s=Sum("cost"))["s"] or Decimal("0")
        SubElement(
            node,
            "Line",
            product=_uid(company, "product", line.product_id),
            qty=_plain(line.qty),
            price=f"{line.net_price:.4f}",
            vatRate=_plain(line.vat_rate),
            amount=f"{line.amount:.2f}",
            vat=f"{line.vat_amount:.2f}",
            cost=f"{abs(cost):.2f}",
        )


def _next_package(company):
    last = ExchangePackage.objects.filter(company=company).aggregate(n=Max("number"))["n"] or 0
    return last + 1


@transaction.atomic
def build_package(company):
    items = list(ExchangeItem.objects.select_for_update().filter(company=company, state=ExchangeItem.PENDING))
    if not items:
        raise BusinessError("Nu există date noi pentru 1C.")
    number = _next_package(company)
    root = Element("Exchange", version="1", package=str(number), company=company.fiscal_code)
    references = SubElement(root, "References")
    documents = SubElement(root, "Documents")
    sources = {kind: (objects, payload) for kind, objects, payload in _references(company)}
    by_kind = {}
    for item in items:
        by_kind.setdefault(item.kind, []).append(item)
    for kind in REFERENCE_ORDER:
        objects, payload = sources[kind]
        for item in by_kind.get(kind, []):
            obj = objects.get(pk=item.object_id)
            data = payload(obj)
            item.version += 1
            item.payload_hash = _hash(data)
            node = SubElement(references, "Item", kind=kind, uid=str(item.uid), version=str(item.version))
            for name, value in data.items():
                SubElement(node, "Field", name=name).text = str(value)
    for item in sorted(by_kind.get("document", []), key=lambda i: i.object_id):
        doc = Document.objects.select_related("company").get(pk=item.object_id)
        item.version += 1
        item.payload_hash = "document"
        _document_node(documents, item, doc)
    package = ExchangePackage.objects.create(company=company, number=number, xml=tostring(root, encoding="unicode"))
    for item in items:
        item.state = ExchangeItem.SENT
        item.package = package
        item.message = ""
        item.save()
    return package


def _efactura_problem(doc, einvoice, any_rate=False):
    if einvoice is None or not einvoice.seria or not einvoice.number:
        return "nu are serie și număr e-Factura"
    if not doc.partner.fiscal_code:
        return "cumpărătorul nu are cod fiscal"
    if not any_rate and any(line.vat_rate != PROCESSING_VAT_RATE for line in doc.lines.all()):
        return "are TVA diferit de 20%, iar procesarea din 1C pune mereu cota 20%"
    return ""


def _ansi(text):
    return text.translate(ANSI_LETTERS)


def _efactura_node(root, doc, einvoice):
    info = SubElement(SubElement(root, "Document"), "SupplierInfo")
    SubElement(info, "Seria").text = einvoice.seria
    SubElement(info, "Number").text = einvoice.number
    SubElement(info, "DeliveryDate").text = doc.date.isoformat()
    SubElement(info, "Supplier", IDNO=doc.company.fiscal_code, Title=_ansi(doc.company.name))
    SubElement(info, "Buyer", IDNO=doc.partner.fiscal_code, Title=_ansi(doc.partner.name))
    SubElement(info, "Total").text = f"{doc.total:.2f}"
    SubElement(info, "TotalTVA").text = f"{doc.vat_total:.2f}"
    rows = SubElement(info, "Merchandises")
    for line in doc.lines.select_related("product"):
        attributes = row_attributes(line)
        attributes["Name"] = _ansi(attributes["Name"])
        SubElement(rows, "Row", attributes)


@transaction.atomic
def build_efactura_file(company):
    """Fisier pentru procesarea existenta ZagruzkaEFactura.ert din 1C 7.7."""
    if not company.fiscal_code:
        raise BusinessError("Completează codul fiscal al firmei.")
    items = ExchangeItem.objects.select_for_update().filter(company=company, kind="document", state=ExchangeItem.PENDING)
    root = Element("Documents")
    exported, skipped = [], []
    for item in items.order_by("object_id"):
        doc = Document.objects.select_related("company", "partner").get(pk=item.object_id)
        if doc.doc_type != "invoice":
            continue
        einvoice = EInvoice.objects.filter(document=doc).first()
        problem = _efactura_problem(doc, einvoice)
        if problem:
            skipped.append({"number": doc.number, "reason": problem})
            continue
        _efactura_node(root, doc, einvoice)
        exported.append(item)
    if not exported:
        reasons = "; ".join(f"{row['number']} {row['reason']}" for row in skipped)
        raise BusinessError(reasons or "Nu există facturi semnate noi.")
    xml = '<?xml version="1.0" encoding="UTF-8"?>' + tostring(root, encoding="unicode")
    package = ExchangePackage.objects.create(company=company, number=_next_package(company), format="efactura", xml=xml)
    for item in exported:
        item.version += 1
        item.payload_hash = "document"
        item.state = ExchangeItem.SENT
        item.package = package
        item.message = ""
        item.save()
    return {"package": package, "count": len(exported), "skipped": skipped}


def mark_loaded(package):
    """Procesarea din 1C nu scrie raspuns, deci operatorul confirma incarcarea."""
    items = ExchangeItem.objects.filter(package=package, state=ExchangeItem.SENT)
    return items.update(state=ExchangeItem.CONFIRMED)


def _parse(xml, message):
    try:
        return SafeTree.fromstring(xml, forbid_dtd=True)
    except (DefusedXmlException, SyntaxError, ValueError, TypeError):
        raise BusinessError(message) from None


def _valid_uid(value):
    try:
        return uuid.UUID(value)
    except (ValueError, TypeError, AttributeError):
        return None


@transaction.atomic
def confirm(company, xml):
    """Citeste raspunsul din 1C. Un raspuns vechi nu atinge o versiune mai noua."""
    root = _parse(xml, "Fișierul de confirmare este incorect.")
    number = root.get("package", "")
    package = None
    if number.isdecimal():
        package = ExchangePackage.objects.filter(company=company, number=int(number)).first()
    if package is None:
        raise BusinessError("Pachetul din confirmare nu există.")
    result = {"confirmed": 0, "errors": 0, "ignored": 0}
    for node in root.findall("Item"):
        uid = _valid_uid(node.get("uid"))
        item = None
        if uid:
            item = ExchangeItem.objects.filter(uid=uid, package=package, state=ExchangeItem.SENT).first()
        if item is None:
            result["ignored"] += 1
            continue
        if node.get("status") == "ok":
            item.state = ExchangeItem.CONFIRMED
            item.code_1c = node.get("code", "")[:50]
            item.message = ""
            result["confirmed"] += 1
        else:
            item.state = ExchangeItem.ERROR
            item.message = node.get("message", "")[:500]
            result["errors"] += 1
        item.save()
    return result


def retry_errors(company, item=None):
    """Pune din nou la trimis obiectele refuzate de 1C: toate, sau doar cel ales."""
    refused = ExchangeItem.objects.filter(company=company, state=ExchangeItem.ERROR)
    if item:
        refused = refused.filter(pk=item)
    return refused.update(state=ExchangeItem.PENDING)


def guard_unpost(doc):
    """Un document ajuns in 1C se corecteaza printr-un document nou, nu pe ascuns."""
    item = ExchangeItem.objects.filter(kind="document", object_id=doc.pk).first()
    if item is None:
        return
    if item.state in (ExchangeItem.SENT, ExchangeItem.CONFIRMED):
        raise BusinessError("Documentul este transferat în 1C. Corectează-l printr-un retur sau alt document.")
    item.delete()


def _number(value):
    try:
        return Decimal(value)
    except (InvalidOperation, TypeError):
        raise BusinessError("Fișierul cu solduri are valori incorecte.") from None


def _row(kind, name, app, other, places):
    difference = app - other
    if difference == 0:
        return None
    return {
        "kind": kind,
        "name": name,
        "app": f"{app:.{places}f}",
        "other": f"{other:.{places}f}",
        "difference": f"{difference:.{places}f}",
    }


def _object(company, kind, uid):
    uid = _valid_uid(uid)
    item = ExchangeItem.objects.filter(company=company, kind=kind, uid=uid).first() if uid else None
    if item is None:
        return None
    model = {"product": Product, "partner": Partner, "warehouse": Warehouse, "money_account": MoneyAccount}[kind]
    return model.objects.filter(pk=item.object_id).first()


def reconcile(company, xml):
    """Compara soldurile din 1C cu aplicatia, la aceeasi data."""
    root = _parse(xml, "Fișierul cu solduri este incorect.")
    try:
        at = Date.fromisoformat(root.get("date", ""))
    except ValueError:
        raise BusinessError("Fișierul cu solduri nu are dată.") from None
    rows = []
    seen = set()
    for node in root.findall("Stock"):
        product = _object(company, "product", node.get("product"))
        warehouse = _object(company, "warehouse", node.get("warehouse"))
        if product is None or warehouse is None:
            rows.append({"kind": "unknown", "name": node.get("product", ""), "app": "", "other": node.get("qty", ""), "difference": ""})
            continue
        seen.add((product.pk, warehouse.pk))
        rows.append(_row("stock", f"{product.name}, {warehouse.name}", stock_on_hand(product, warehouse, at), _number(node.get("qty")), 3))
    moved = StockMove.objects.filter(lot__warehouse__company=company, date__lte=at)
    totals = moved.values("lot__product_id", "lot__warehouse_id").annotate(q=Sum("qty")).exclude(q=0)
    for total in totals:
        key = (total["lot__product_id"], total["lot__warehouse_id"])
        if key not in seen:
            product = Product.objects.get(pk=key[0])
            warehouse = Warehouse.objects.get(pk=key[1])
            rows.append(_row("stock", f"{product.name}, {warehouse.name}", total["q"], Decimal("0"), 3))
    next_day = at + timedelta(days=1)
    for node in root.findall("Partner"):
        partner = _object(company, "partner", node.get("uid"))
        if partner is None:
            rows.append({"kind": "unknown", "name": node.get("uid", ""), "app": "", "other": node.get("balance", ""), "difference": ""})
            continue
        rows.append(_row("partner", partner.name, partner_balance(partner, before=next_day), _number(node.get("balance")), 2))
    for node in root.findall("Account"):
        account = _object(company, "money_account", node.get("uid"))
        if account is None:
            rows.append({"kind": "unknown", "name": node.get("uid", ""), "app": "", "other": node.get("balance", ""), "difference": ""})
            continue
        rows.append(_row("account", account.name, account_balance(account, before=next_day), _number(node.get("balance")), 2))
    return [row for row in rows if row]


def summary(company):
    items = ExchangeItem.objects.filter(company=company)
    counts = {state: items.filter(state=state).count() for state in ("pending", "sent", "confirmed", "error")}
    errors = items.filter(state=ExchangeItem.ERROR).order_by("-updated_at")[:50]
    packages = ExchangePackage.objects.filter(company=company)[:10]
    return {
        "counts": counts,
        "errors": [
            {
                "id": item.pk, "label": item.label, "kind": item.kind, "object": item.object_id, "message": item.message,
                "time": item.updated_at,
            }
            for item in errors
        ],
        "packages": [
            {
                "id": p.id,
                "number": p.number,
                "format": p.format,
                "created_at": p.created_at,
                "items": p.exchangeitem_set.count(),
                "unconfirmed": p.exchangeitem_set.filter(state=ExchangeItem.SENT).count(),
            }
            for p in packages
        ],
    }


def queue_category(category):
    """Dupa o redenumire in aplicatie: articolul asteapta sa plece in 1C, ca orice alta schimbare."""
    from core.models import Company

    for company in Company.objects.all():
        _queue(company, "category", category, {"name": category.name, "kind": category.kind}, category)
