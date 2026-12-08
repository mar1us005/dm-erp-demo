from decimal import Decimal
from xml.etree import ElementTree

import pytest

from cash.models import MoneyAccount
from catalog.models import Product
from core.exceptions import BusinessError
from documents.services import post_document, unpost_document
from efactura import services
from efactura.client import EFacturaClient, EFacturaError
from efactura.models import EInvoice, IncomingInvoice, SupplierProduct
from efactura.xml import build_invoice_xml, parse_invoice_xml

from .conftest import D1, D2

SUPPLIER_IDNO = "1000000000001"
BUYER_IDNO = "1000000000002"
VENDOR_IDNO = "1000000000003"

INCOMING_XML = f"""<Documents><Document><SupplierInfo>
  <DeliveryDate>2026-01-20T00:00:00.000Z</DeliveryDate>
  <Supplier IDNO="{VENDOR_IDNO}" Title="Furnizor SRL"><BankAccount Account="MD00" /></Supplier>
  <Buyer IDNO="{SUPPLIER_IDNO}" />
  <Merchandises>
    <Row Code="F-1" Name="Monitor furnizor" UnitOfMeasure="buc" Quantity="2" UnitPriceWithoutTVA="100.00"
         TotalPriceWithoutTVA="200.00" TVA="20" TotalTVA="40.00" TotalPrice="240.00" />
  </Merchandises>
</SupplierInfo></Document></Documents>"""


def envelope(body):
    return (
        '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body>'
        f'<Response xmlns:a="urn:a"><Result>{body}</Result></Response></s:Body></s:Envelope>'
    )


class FakeSfs:
    """Server SFS simulat. Nu exista trafic real in teste."""

    def __init__(self):
        self.calls = []
        self.answers = {}

    def __call__(self, action, payload):
        name = action.rsplit("/", 1)[-1]
        self.calls.append((name, payload))
        answer = self.answers.get(name)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def post_ok(self):
        self.answers["PostInvoices"] = envelope(
            "<a:RequestId>x</a:RequestId><a:Status>2</a:Status>"
            "<a:TotalInvoices>1</a:TotalInvoices><a:TotalInvoicesPosted>1</a:TotalInvoicesPosted>"
        )

    def search(self, seria="EAA", number="000000123", status=7):
        self.answers["SearchInvoices"] = envelope(
            "<a:Status>2</a:Status><a:Results><a:Invoice>"
            f"<a:Number>{number}</a:Number><a:Seria>{seria}</a:Seria>"
            f"<a:InvoiceStatus>{status}</a:InvoiceStatus></a:Invoice></a:Results>"
        )


@pytest.fixture
def sfs(monkeypatch):
    fake = FakeSfs()
    client = EFacturaClient("https://sfs.test/Service.svc", "utilizator", "parola-secreta", transport=fake)
    monkeypatch.setattr(services, "get_client", lambda: client)
    return fake


@pytest.fixture
def ready(company, client, vendor):
    company.fiscal_code = SUPPLIER_IDNO
    company.save()
    client.fiscal_code = BUYER_IDNO
    client.save()
    vendor.fiscal_code = VENDOR_IDNO
    vendor.save()
    MoneyAccount.objects.create(company=company, name="Banca", kind="bank", iban="MD24AG000000022512345678")


@pytest.fixture
def sale(ready, receipt, invoice):
    receipt(D1, "5", "10")
    return invoice(D2, "2", "100.50")


def body_of(call):
    return ElementTree.fromstring(call[1])


# XML


def test_invoice_xml_follows_sfs_structure(sale, product):
    product.code = "P1"
    root = ElementTree.fromstring(build_invoice_xml(sale, "ERP-1"))
    assert root.tag == "Documents"
    info = root.find("Document/SupplierInfo")
    assert info.find("DeliveryDate").text == "2026-01-20T00:00:00.000Z"
    assert info.find("Supplier").get("IDNO") == SUPPLIER_IDNO
    assert info.find("Supplier/BankAccount").get("Account") == "MD24AG000000022512345678"
    assert info.find("Buyer").get("IDNO") == BUYER_IDNO
    row = info.find("Merchandises/Row")
    assert row.attrib == {
        "Code": "P1",
        "Name": "Monitor",
        "UnitOfMeasure": "buc",
        "Quantity": "2",
        "UnitPriceWithoutTVA": "100.50",
        "TotalPriceWithoutTVA": "201.00",
        "TVA": "0",
        "TotalTVA": "0.00",
        "TotalPrice": "201.00",
    }
    assert root.find("Document/AdditionalInformation/id").text == "ERP-1"


def test_invoice_xml_escapes_special_characters(sale, product):
    product.name = 'Cablu <USB> & "A"'
    product.save()
    row = ElementTree.fromstring(build_invoice_xml(sale, "ERP-1")).find(".//Row")
    assert row.get("Name") == 'Cablu <USB> & "A"'


def test_incoming_xml_is_parsed():
    data = parse_invoice_xml(INCOMING_XML)
    assert data["supplier_idno"] == VENDOR_IDNO
    assert data["supplier_name"] == "Furnizor SRL"
    assert data["total"] == Decimal("240.00")
    assert data["lines"][0]["qty"] == Decimal("2")
    assert data["lines"][0]["vat_rate"] == Decimal("20")


def test_xml_with_entities_is_refused():
    attack = '<!DOCTYPE d [<!ENTITY x "y">]><Documents><Document>&x;</Document></Documents>'
    with pytest.raises(BusinessError):
        parse_invoice_xml(attack)


# Client SOAP


def test_soap_message_has_security_header_and_escaped_invoice(sfs, sale):
    sfs.post_ok()
    services.send_invoice(sale)
    name, payload = sfs.calls[0]
    assert name == "PostInvoices"
    assert "UsernameToken" in payload and "Timestamp" in payload
    assert "<Documents>" not in payload  # XML-ul facturii este text in mesaj
    root = ElementTree.fromstring(payload)
    values = {el.tag.split("}")[-1]: el.text for el in root.iter()}
    assert values["ActorRole"] == "1"
    assert values["InvoicesXmlStatus"] == "0"
    assert values["InvoicesXml"].startswith("<Documents>")


def test_client_refuses_plain_http():
    with pytest.raises(EFacturaError):
        EFacturaClient("http://sfs.test", "a", "b")


def test_error_never_contains_password(sfs, sale):
    sfs.answers["PostInvoices"] = EFacturaError("Serviciul nu răspunde.")
    with pytest.raises(BusinessError) as error:
        services.send_invoice(sale)
    assert "parola-secreta" not in str(error.value)


def test_missing_configuration_gives_clear_message(settings, sale):
    settings.EFACTURA_URL = ""
    with pytest.raises(BusinessError, match="Configurează"):
        services.send_invoice(sale)


# Trimitere


def test_send_marks_invoice_as_sent(sfs, sale):
    sfs.post_ok()
    einvoice = services.send_invoice(sale)
    assert einvoice.state == "sent"
    assert einvoice.api_id.startswith(f"ERP-{sale.id}-")


def test_draft_invoice_cannot_be_sent(sfs, ready, invoice, receipt):
    receipt(D1, "1", "10")
    with pytest.raises(BusinessError):
        services.send_invoice(invoice(D2, "1", post=False))
    assert sfs.calls == []


def test_invoice_without_client_fiscal_code_is_refused(sfs, sale, client):
    client.fiscal_code = ""
    client.save()
    with pytest.raises(BusinessError, match="codul fiscal"):
        services.send_invoice(sale)
    assert sfs.calls == []


def test_invoice_without_company_iban_is_refused(sfs, sale):
    MoneyAccount.objects.filter(kind="bank").update(iban="")
    with pytest.raises(BusinessError, match="IBAN"):
        services.send_invoice(sale)


def test_sfs_error_is_saved_and_can_be_retried(sfs, sale):
    sfs.answers["PostInvoices"] = envelope(
        "<a:Status>3</a:Status><a:ErrorMessage>XML incorect</a:ErrorMessage>"
        "<a:TotalInvoices>1</a:TotalInvoices><a:TotalInvoicesPosted>0</a:TotalInvoicesPosted>"
    )
    with pytest.raises(BusinessError, match="XML incorect"):
        services.send_invoice(sale)
    assert EInvoice.objects.get(document=sale).state == "error"
    sfs.post_ok()
    assert services.send_invoice(sale).state == "sent"


def test_sent_invoice_cannot_be_sent_twice(sfs, sale):
    sfs.post_ok()
    services.send_invoice(sale)
    with pytest.raises(BusinessError):
        services.send_invoice(sale)
    assert len(sfs.calls) == 1


def test_refresh_saves_series_number_and_status(sfs, sale):
    sfs.post_ok()
    services.send_invoice(sale)
    sfs.search()
    einvoice = services.refresh_invoice(sale)
    assert (einvoice.seria, einvoice.number, einvoice.invoice_status) == ("EAA", "000000123", 7)
    assert einvoice.status_label == "Trimis la cumpărător"
    assert "<a:APIeInvoiceId>" in sfs.calls[-1][1]


def test_sent_invoice_cannot_be_unposted(sfs, sale):
    sfs.post_ok()
    services.send_invoice(sale)
    with pytest.raises(BusinessError, match="e-Factura"):
        unpost_document(sale)


def test_canceled_invoice_can_be_unposted_and_sent_again(sfs, sale):
    sfs.post_ok()
    services.send_invoice(sale)
    sfs.search(status=5)
    services.refresh_invoice(sale)
    assert unpost_document(sale).status == "draft"
    post_document(sale)
    assert services.send_invoice(sale).state == "sent"


# Contribuabili


def test_taxpayer_info_is_read(sfs):
    sfs.answers["GetTaxpayersInfo"] = envelope(
        "<a:Status>2</a:Status><a:Results><a:Taxpayer><a:Address>Chișinău</a:Address>"
        "<a:CodTVA>123</a:CodTVA><a:ExistInTaxRegistry>true</a:ExistInTaxRegistry>"
        f"<a:IDNO>{BUYER_IDNO}</a:IDNO><a:IsEFacturaActor>true</a:IsEFacturaActor>"
        "<a:Name>Client SRL</a:Name></a:Taxpayer></a:Results>"
    )
    info = services.taxpayer_info(BUYER_IDNO)
    assert info == {
        "idno": BUYER_IDNO,
        "name": "Client SRL",
        "address": "Chișinău",
        "vat_code": "123",
        "is_actor": True,
        "exists": True,
    }


# Facturi primite


def sync_one(sfs, company):
    sfs.search(seria="EAB", number="000000777", status=8)
    sfs.answers["GetInvoicesBySeriaNumber"] = envelope(
        "<a:Status>2</a:Status><a:Results><a:XmlInvoice><a:Number>000000777</a:Number><a:Seria>EAB</a:Seria>"
        f"<a:Xml>{INCOMING_XML.replace('<', '&lt;').replace('>', '&gt;')}</a:Xml></a:XmlInvoice></a:Results>"
    )
    services.sync_incoming(company, D1, D2)
    return IncomingInvoice.objects.get(number="000000777")


def test_sync_saves_incoming_invoice(sfs, ready, company):
    incoming = sync_one(sfs, company)
    assert incoming.supplier_idno == VENDOR_IDNO
    assert incoming.total == Decimal("240.00")
    assert incoming.lines.count() == 1
    assert "<a:ActorRole>2</a:ActorRole>" in sfs.calls[0][1]


def test_sync_does_not_duplicate(sfs, ready, company):
    sync_one(sfs, company)
    sync_one(sfs, company)
    assert IncomingInvoice.objects.count() == 1


def test_receipt_is_created_as_draft_from_mapped_lines(sfs, ready, company, warehouse, product, vendor):
    incoming = sync_one(sfs, company)
    line = incoming.lines.first()
    receipt = services.create_receipt(incoming, warehouse, {line.id: product.id})
    assert receipt.status == "draft"
    assert receipt.partner == vendor
    assert receipt.source is None
    made = receipt.lines.first()
    assert (made.product, made.qty, made.price, made.vat_rate) == (product, Decimal("2"), Decimal("120"), Decimal("20"))  # pretul din e-Factura e fara TVA; in intrare, cu TVA
    assert "EAB 000000777" in receipt.note
    # Datele facturii furnizorului vin din e-Factura, fara sa le scrie nimeni.
    assert (receipt.details["original_kind"], receipt.details["original_series"], receipt.details["original_number"]) == ("invoice", "EAB", "000000777")
    assert receipt.details["original_total"] == f"{incoming.total:.2f}"


def test_unmapped_line_is_refused(sfs, ready, company, warehouse):
    incoming = sync_one(sfs, company)
    with pytest.raises(BusinessError, match="Monitor furnizor"):
        services.create_receipt(incoming, warehouse, {})


def test_unknown_supplier_is_refused(sfs, ready, company, warehouse, product, vendor):
    vendor.fiscal_code = ""
    vendor.save()
    incoming = sync_one(sfs, company)
    with pytest.raises(BusinessError, match=VENDOR_IDNO):
        services.create_receipt(incoming, warehouse, {incoming.lines.first().id: product.id})


def test_mapping_is_remembered_for_next_invoice(sfs, ready, company, warehouse, product, vendor):
    incoming = sync_one(sfs, company)
    services.create_receipt(incoming, warehouse, {incoming.lines.first().id: product.id})
    assert SupplierProduct.objects.get(partner=vendor, code="F-1").product == product
    IncomingInvoice.objects.all().delete()
    assert sync_one(sfs, company).lines.first().product == product


def test_receipt_cannot_be_created_twice(sfs, ready, company, warehouse, product):
    incoming = sync_one(sfs, company)
    mapping = {incoming.lines.first().id: product.id}
    services.create_receipt(incoming, warehouse, mapping)
    with pytest.raises(BusinessError):
        services.create_receipt(incoming, warehouse, mapping)


def test_receipt_lines_can_use_different_product_than_invoice_name(sfs, ready, company, warehouse, vendor):
    other = Product.objects.create(code="ALT", name="Nume intern")
    incoming = sync_one(sfs, company)
    receipt = services.create_receipt(incoming, warehouse, {incoming.lines.first().id: other.id})
    assert receipt.lines.first().product == other
