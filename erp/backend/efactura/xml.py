"""XML-ul facturii, conform ghidului de integrare SIA e-Factura."""
from decimal import Decimal, InvalidOperation
from xml.etree.ElementTree import Element, SubElement, tostring

from defusedxml import ElementTree as SafeTree
from defusedxml.common import DefusedXmlException

from cash.models import MoneyAccount
from core.exceptions import BusinessError


def _plain(value):
    return f"{value.normalize():f}"


def _company_iban(company):
    account = MoneyAccount.objects.filter(company=company, kind="bank").exclude(iban="").first()
    if account is None:
        raise BusinessError("Completează IBAN-ul unui cont bancar al firmei.")
    return account.iban


def row_attributes(line):
    return {
        "Code": line.product.code,
        "Name": line.product.name,
        "UnitOfMeasure": line.product.unit,
        "Quantity": _plain(line.qty),
        "UnitPriceWithoutTVA": f"{line.net_price:.2f}",
        "TotalPriceWithoutTVA": f"{line.amount:.2f}",
        "TVA": _plain(line.vat_rate),
        "TotalTVA": f"{line.vat_amount:.2f}",
        "TotalPrice": f"{line.amount + line.vat_amount:.2f}",
    }


def build_invoice_xml(doc, api_id):
    if not doc.company.fiscal_code:
        raise BusinessError("Completează codul fiscal al firmei.")
    if not doc.partner.fiscal_code:
        raise BusinessError(f"Completează codul fiscal pentru {doc.partner.name}.")
    root = Element("Documents")
    document = SubElement(root, "Document")
    info = SubElement(document, "SupplierInfo")
    SubElement(info, "DeliveryDate").text = f"{doc.date.isoformat()}T00:00:00.000Z"
    supplier = SubElement(info, "Supplier", IDNO=doc.company.fiscal_code)
    SubElement(supplier, "BankAccount", Account=_company_iban(doc.company))
    buyer = SubElement(info, "Buyer", IDNO=doc.partner.fiscal_code)
    if doc.partner.iban:
        SubElement(buyer, "BankAccount", Account=doc.partner.iban)
    rows = SubElement(info, "Merchandises")
    for line in doc.lines.select_related("product"):
        SubElement(rows, "Row", row_attributes(line))
    extra = SubElement(document, "AdditionalInformation")
    SubElement(extra, "id").text = api_id
    return tostring(root, encoding="unicode")


def _vat_rate(row):
    """SFS scrie "-" la randurile fara cota de TVA."""
    return Decimal("0") if row.get("TVA", "").strip() == "-" else _decimal(row, "TVA")


def _decimal(row, name):
    try:
        return Decimal(row.get(name, "0"))
    except InvalidOperation:
        raise BusinessError(f"Valoare incorectă în factura primită: {name}.") from None


def parse_invoice_xml(xml):
    """Citeste o factura primita. XML-ul vine din exterior, deci se parseaza protejat."""
    try:
        root = SafeTree.fromstring(xml, forbid_dtd=True)
    except (DefusedXmlException, SyntaxError, ValueError):
        raise BusinessError("Factura primită are un XML incorect.") from None
    info = root if root.tag == "SupplierInfo" else root.find(".//SupplierInfo")
    supplier = None if info is None else info.find("Supplier")
    if supplier is None or not supplier.get("IDNO"):
        raise BusinessError("Factura primită nu are furnizor.")
    lines = []
    total = vat = Decimal("0")
    for row in info.findall("Merchandises/Row"):
        line_vat = _decimal(row, "TotalTVA")
        line_total = _decimal(row, "TotalPrice")
        lines.append(
            {
                "code": row.get("Code", ""),
                "name": row.get("Name", ""),
                "unit": row.get("UnitOfMeasure", ""),
                "qty": _decimal(row, "Quantity"),
                "price": _decimal(row, "UnitPriceWithoutTVA"),
                "vat_rate": _vat_rate(row),
            }
        )
        total += line_total
        vat += line_vat
    issued = info.findtext("IssuedDate") or info.findtext("DeliveryDate") or ""
    return {
        "supplier_idno": supplier.get("IDNO"),
        "supplier_name": supplier.get("Title", ""),
        "issued_on": issued[:10] or None,
        "total": total,
        "vat_total": vat,
        "lines": lines,
    }
