"""Fluxul semi-automatizat: aplicatia trimite factura nesemnata, semnarea se face in portal."""
import base64
import binascii
import os
import uuid
from collections import defaultdict
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from catalog.models import Product
from config.envfile import set_values
from core.exceptions import BusinessError
from documents.details import from_incoming
from documents.models import Document, DocumentLine
from partners.models import Partner

from .client import BUYER, SERVICE_URL, SUPPLIER, EFacturaClient, EFacturaError
from .models import CLOSED_STATUSES, EInvoice, IncomingInvoice, IncomingLine, SupplierProduct
from .xml import build_invoice_xml, parse_invoice_xml

SIGNED_BY_BUYER = 8
SENT_TO_BUYER = 7
REFUSED = 2
BATCH = 50
MAX_ATTACHMENT = 10 * 1024 * 1024


@contextmanager
def _answers():
    """Erorile serviciului ajung la utilizator ca mesaje."""
    try:
        yield
    except EFacturaError as error:
        raise BusinessError(str(error)) from None


def _batches(items):
    return [items[start:start + BATCH] for start in range(0, len(items), BATCH)]


def is_configured():
    return bool(settings.EFACTURA_URL and settings.EFACTURA_USERNAME and settings.EFACTURA_PASSWORD)


def get_client():
    if not is_configured():
        raise BusinessError("Configurează accesul la e-Factura pe server.")
    try:
        return EFacturaClient(settings.EFACTURA_URL, settings.EFACTURA_USERNAME, settings.EFACTURA_PASSWORD)
    except EFacturaError as error:
        raise BusinessError(str(error)) from None


def access_info():
    """Parola nu iese niciodata din server."""
    return {
        "url": settings.EFACTURA_URL or SERVICE_URL,
        "username": settings.EFACTURA_USERNAME,
        "has_password": bool(settings.EFACTURA_PASSWORD),
    }


def save_access(username, password):
    """Parola goala pastreaza parola salvata."""
    username, password = (username or "").strip(), (password or "").strip()
    password = password or settings.EFACTURA_PASSWORD
    if not username or not password:
        raise BusinessError("Completează utilizatorul și parola.")
    if any(mark in username + password for mark in "\r\n"):
        raise BusinessError("Utilizatorul și parola trebuie să fie pe un singur rând.")
    path = Path(os.environ.get("ERP_ENV_FILE", ""))
    if not path.is_file():
        raise BusinessError("Fișierul de setări nu există pe acest calculator.")
    url = settings.EFACTURA_URL or SERVICE_URL
    set_values(path, {"EFACTURA_URL": url, "EFACTURA_USERNAME": username, "EFACTURA_PASSWORD": password})
    settings.EFACTURA_URL, settings.EFACTURA_USERNAME, settings.EFACTURA_PASSWORD = url, username, password
    return access_info()


def check_connection(company):
    if not company.fiscal_code:
        raise BusinessError("Completează codul fiscal al firmei.")
    return taxpayer_info(company.fiscal_code)


def ensure_can_unpost(doc):
    einvoice = EInvoice.objects.filter(document=doc).first()
    if einvoice and einvoice.is_active:
        raise BusinessError("Factura este trimisă la e-Factura. Anuleaz-o întâi acolo.")


def _checked_attachment(attachment):
    """Ghidul cere PDF, maximum 10 MB, codificat Base64."""
    name = (attachment.get("name") or "").strip()
    if not name.lower().endswith(".pdf"):
        raise BusinessError("Atașamentul trebuie să fie un fișier PDF.")
    try:
        content = base64.b64decode(attachment.get("content") or "", validate=True)
    except (binascii.Error, ValueError):
        raise BusinessError("Atașamentul nu a putut fi citit.") from None
    if not content.startswith(b"%PDF"):
        raise BusinessError("Atașamentul trebuie să fie un fișier PDF.")
    if len(content) > MAX_ATTACHMENT:
        raise BusinessError("Atașamentul depășește 10 MB.")
    return {"name": name, "content": attachment["content"]}


def send_invoice(doc, user=None, attachment=None):
    doc.refresh_from_db()
    if doc.doc_type != "invoice" or doc.status == Document.DRAFT:
        raise BusinessError("Se pot trimite doar facturile înregistrate.")
    existing = EInvoice.objects.filter(document=doc).first()
    if existing and existing.is_active:
        raise BusinessError("Factura este deja trimisă la e-Factura.")
    if attachment:
        attachment = _checked_attachment(attachment)
    api_id = f"ERP-{doc.id}-{uuid.uuid4().hex[:8]}"
    xml = build_invoice_xml(doc, api_id)
    client = get_client()
    try:
        ok, message = client.post_invoice(xml, attachment)
    except EFacturaError as error:
        ok, message = False, str(error)
    einvoice, _ = EInvoice.objects.update_or_create(
        document=doc,
        defaults={
            "state": "sent" if ok else "error",
            "api_id": api_id,
            "seria": "",
            "number": "",
            "invoice_status": None,
            "message": message[:500],
            "xml": xml,
        },
    )
    if not ok:
        raise BusinessError(f"e-Factura a refuzat factura: {message or 'fără detalii'}")
    return einvoice


def refresh_invoice(doc):
    einvoice = EInvoice.objects.filter(document=doc, state="sent").first()
    if einvoice is None:
        raise BusinessError("Factura nu a fost trimisă la e-Factura.")
    try:
        found = get_client().search(SUPPLIER, api_id=einvoice.api_id)
    except EFacturaError as error:
        raise BusinessError(str(error)) from None
    if found:
        einvoice.seria = found[0]["seria"]
        einvoice.number = found[0]["number"]
        einvoice.invoice_status = found[0]["status"]
        einvoice.save()
    return einvoice


def _ask_each(call, pairs, skipped):
    """SFS raspunde cu eroare la tot pachetul daca o factura nu exista la el."""
    rows = []
    for batch in _batches(pairs):
        try:
            rows += call(batch)
        except EFacturaError:
            for pair in batch:
                try:
                    rows += call([pair])
                except EFacturaError:
                    skipped.append(f"{pair[0]} {pair[1]}")
    return rows


def _store_qr(client, items):
    """QR-ul e doar pentru tiparire, deci lipsa lui nu opreste actualizarea starilor."""
    missing = {(item.seria, item.number): item for item in items if not item.qr_image}
    for row in _ask_each(client.qr_codes, list(missing), []):
        item = missing.get((row["seria"], row["number"]))
        if item is not None and row["image"]:
            item.qr_image = row["image"]
            item.save(update_fields=["qr_image", "updated_at"])


def refresh_sent(company):
    """Aduce starile tuturor facturilor trimise si motivele refuzurilor."""
    client = get_client()
    sent = EInvoice.objects.filter(document__company=company, state="sent").select_related("document")
    open_items = list(sent.exclude(invoice_status__in=CLOSED_STATUSES))
    changed = 0
    with _answers():
        for item in open_items:
            if not item.number:
                found = client.search(SUPPLIER, api_id=item.api_id)
                if found:
                    item.seria, item.number, item.invoice_status = found[0]["seria"], found[0]["number"], found[0]["status"]
                    item.save()
                    changed += 1
        numbered = [item for item in open_items if item.number]
        by_key = {(item.seria, item.number): item for item in numbered}
        skipped = []
        for row in _ask_each(client.statuses, list(by_key), skipped):
            item = by_key.get((row["seria"], row["number"]))
            if item is not None and row["status"] is not None and row["status"] != item.invoice_status:
                item.invoice_status = row["status"]
                item.save()
                changed += 1
        refused = client.rejected(SUPPLIER)
        accepted = client.accepted(SUPPLIER)
    all_items = {(item.seria, item.number): item for item in sent.exclude(number="")}
    rejected = []
    for row in refused:
        item = all_items.get((row["seria"], row["number"]))
        if item is not None and (item.invoice_status != REFUSED or item.message != row["message"][:500]):
            changed += item.invoice_status != REFUSED
            item.invoice_status = REFUSED
            item.message = row["message"][:500]
            item.save()
        rejected.append(
            {
                "seria": row["seria"],
                "number": row["number"],
                "message": row["message"],
                "document": item.document.number if item else "",
            }
        )
    known = [item for item in numbered if item.invoice_status not in CLOSED_STATUSES and f"{item.seria} {item.number}" not in skipped]
    _store_qr(client, known)
    return {"checked": len(open_items), "changed": changed, "rejected": rejected, "accepted": len(accepted), "skipped": skipped}


def outgoing(company):
    items = EInvoice.objects.filter(document__company=company).select_related("document", "document__partner")
    return [
        {
            "id": item.document_id,
            "document": item.document.number,
            "date": item.document.date,
            "partner": item.document.partner.name if item.document.partner else "",
            "total": item.document.total,
            "seria": item.seria,
            "number": item.number,
            "label": item.status_label,
            "refused": item.invoice_status == REFUSED,
            "state": item.state,
            "message": item.message,
        }
        for item in items.order_by("-document__date", "-id")
    ]


def awaiting_signature(company, date_from, date_to):
    """Facturile primite care inca asteapta semnatura. Nu se salveaza pana nu sunt semnate."""
    client = get_client()
    contents = {}
    with _answers():
        found = client.search(BUYER, status=SENT_TO_BUYER, date_from=date_from, date_to=date_to)
        for pairs in _batches([(row["seria"], row["number"]) for row in found]):
            contents.update(client.invoice_xml(pairs))
    rows = []
    for item in found:
        row = {"seria": item["seria"], "number": item["number"], "issued_on": None, "supplier_name": "", "supplier_idno": "", "total": None}
        try:
            data = parse_invoice_xml(contents.get((item["seria"], item["number"]), ""))
        except BusinessError:
            rows.append(row)
            continue
        partner = Partner.objects.filter(fiscal_code=data["supplier_idno"]).first()
        row.update(
            issued_on=data["issued_on"],
            supplier_name=data["supplier_name"] or (partner.name if partner else ""),
            supplier_idno=data["supplier_idno"],
            total=data["total"],
        )
        rows.append(row)
    return rows


def _fill_blanks(partner, info):
    fields = []
    if not partner.address and info["address"]:
        partner.address = info["address"][:250]
        fields.append("address")
    if not partner.vat_code and info["vat_code"]:
        partner.vat_code = info["vat_code"][:20]
        fields.append("vat_code")
    if fields:
        partner.save(update_fields=fields)
    return bool(fields)


def check_partners(fill=False, only=None):
    """Compara partenerii cu SFS: toti, sau doar cel ales. Denumirea ramane cea din aplicatie."""
    client = get_client()
    by_code = defaultdict(list)
    partners = Partner.objects.exclude(fiscal_code="")
    for partner in partners.filter(pk=only) if only else partners:
        by_code[partner.fiscal_code.strip()].append(partner)
    result = {"checked": 0, "ok": 0, "filled": 0, "rows": [], "errors": []}
    for codes in _batches(sorted(by_code)):
        try:
            found = {info["idno"]: info for info in client.taxpayers(codes)}
        except EFacturaError as error:
            if str(error) not in result["errors"]:
                result["errors"].append(str(error))
            continue
        for code in codes:
            info = found.get(code)
            for partner in by_code[code]:
                result["checked"] += 1
                row = {"id": partner.id, "name": partner.name, "fiscal_code": code, "sfs_name": info["name"] if info else ""}
                if info is None or not info["exists"]:
                    result["rows"].append({**row, "problem": "Nu există la SFS"})
                    continue
                if fill and _fill_blanks(partner, info):
                    result["filled"] += 1
                if not info["is_actor"]:
                    result["rows"].append({**row, "problem": "Nu folosește e-Factura"})
                    continue
                can_fill = (not partner.address and info["address"]) or (not partner.vat_code and info["vat_code"])
                if can_fill:
                    result["rows"].append({**row, "problem": "Are date de completat"})
                    continue
                result["ok"] += 1
    return result


def official_pdf(seria, number, actor):
    if not number:
        raise BusinessError("Factura nu are încă serie și număr de la e-Factura.")
    with _answers():
        return get_client().invoice_pdf(seria, number, actor)


def document_pdf(doc):
    item = EInvoice.objects.filter(document=doc, state="sent").first()
    return official_pdf(item.seria if item else "", item.number if item else "", SUPPLIER)


def incoming_pdf(incoming):
    return official_pdf(incoming.seria, incoming.number, BUYER)


def service_logs(date_from, date_to):
    with _answers():
        return get_client().logs(date_from, date_to)


def taxpayer_info(code):
    try:
        info = get_client().taxpayer(code)
    except EFacturaError as error:
        raise BusinessError(str(error)) from None
    if info is None:
        raise BusinessError(f"Codul fiscal {code} nu a fost găsit.")
    return info


def _known_product(partner, data):
    if partner is None:
        return None
    link = SupplierProduct.objects.filter(partner=partner, code=data["code"], name=data["name"]).first()
    return link.product if link else None


def _save_incoming(company, seria, number, xml):
    data = parse_invoice_xml(xml)
    partner = Partner.objects.filter(fiscal_code=data["supplier_idno"]).first()
    with transaction.atomic():
        incoming = IncomingInvoice.objects.create(
            company=company,
            seria=seria,
            number=number,
            issued_on=data["issued_on"],
            supplier_idno=data["supplier_idno"],
            supplier_name=data["supplier_name"] or (partner.name if partner else ""),
            total=data["total"],
            vat_total=data["vat_total"],
            xml=xml,
        )
        for line in data["lines"]:
            IncomingLine.objects.create(invoice=incoming, product=_known_product(partner, line), **line)
    return incoming


def sync_incoming(company, date_from, date_to):
    """Aduce facturile semnate de cumparator care nu exista inca in aplicatie."""
    client = get_client()
    try:
        found = client.search(BUYER, status=SIGNED_BY_BUYER, date_from=date_from, date_to=date_to)
        known = set(IncomingInvoice.objects.filter(company=company).values_list("seria", "number"))
        pairs = [(item["seria"], item["number"]) for item in found]
        pairs = [pair for pair in pairs if pair not in known]
        contents = client.invoice_xml(pairs) if pairs else {}
    except EFacturaError as error:
        raise BusinessError(str(error)) from None
    created, failed = 0, []
    for (seria, number), xml in contents.items():
        try:
            _save_incoming(company, seria, number, xml)
            created += 1
        except BusinessError as error:
            failed.append(f"{seria} {number}: {error}")
    return {"created": created, "failed": failed}


@transaction.atomic
def create_receipt(incoming, warehouse, mapping):
    """Creeaza ciorna de intrare. Omul verifica si inregistreaza documentul."""
    if incoming.receipt_id:
        raise BusinessError("Intrarea este deja creată din această factură.")
    partner = Partner.objects.filter(fiscal_code=incoming.supplier_idno).first()
    if partner is None:
        raise BusinessError(f"Adaugă furnizorul cu codul fiscal {incoming.supplier_idno}.")
    lines = list(incoming.lines.all())
    chosen = {}
    for line in lines:
        product_id = mapping.get(line.id) or mapping.get(str(line.id)) or line.product_id
        if not product_id:
            raise BusinessError(f"Alege produsul pentru: {line.name}.")
        chosen[line.id] = Product.objects.get(pk=product_id)
    receipt = Document.objects.create(
        company=incoming.company,
        doc_type="receipt",
        date=incoming.issued_on or timezone.localdate(),
        partner=partner,
        warehouse=warehouse,
        note=f"e-Factura {incoming.seria} {incoming.number}",
        details=from_incoming(incoming),
    )
    for line in lines:
        product = chosen[line.id]
        DocumentLine.objects.create(
            document=receipt, product=product, qty=line.qty, vat_rate=line.vat_rate,
            # e-Factura da pretul fara TVA; in document pretul este cu TVA inclus.
            price=(line.price * (100 + line.vat_rate) / 100).quantize(Decimal("0.0001")),
        )
        line.product = product
        line.save(update_fields=["product"])
        SupplierProduct.objects.update_or_create(
            partner=partner, code=line.code, name=line.name, defaults={"product": product}
        )
    incoming.receipt = receipt
    incoming.save(update_fields=["receipt"])
    return receipt
