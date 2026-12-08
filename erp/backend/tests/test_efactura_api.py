"""Metodele SIA e-Factura folosite dupa trimitere: stari, refuzuri, parteneri, PDF, QR, jurnal."""
import base64
from datetime import date

import pytest
from rest_framework.test import APIClient

from core.exceptions import BusinessError
from documents.models import Document
from efactura import services
from efactura.client import BUYER, SUPPLIER, EFacturaClient, EFacturaError
from efactura.models import EInvoice, IncomingInvoice
from partners.models import Partner
from printing.services import render_document

from .helpers import session_key, user_with_role

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\nimagine").decode()
PDF = base64.b64encode(b"%PDF-1.4 factura").decode()


def envelope(result):
    return (
        '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body>'
        f'<Response xmlns:a="urn:a"><Result>{result}</Result></Response></s:Body></s:Envelope>'
    )


def invoice(seria, number, status, message=""):
    return f"<a:Invoice><a:Message>{message}</a:Message><a:Number>{number}</a:Number><a:Seria>{seria}</a:Seria><a:InvoiceStatus>{status}</a:InvoiceStatus></a:Invoice>"


def taxpayer(code, name="SFS SRL", address="Chisinau", vat="0000001", actor="true", exists="true"):
    return (
        f"<a:Taxpayer><a:Address>{address}</a:Address><a:CodTVA>{vat}</a:CodTVA><a:ExistInTaxRegistry>{exists}</a:ExistInTaxRegistry>"
        f"<a:IDNO>{code}</a:IDNO><a:IsEFacturaActor>{actor}</a:IsEFacturaActor><a:Name>{name}</a:Name></a:Taxpayer>"
    )


class Sfs:
    """Server SFS simulat. Nu exista trafic real in teste."""

    def __init__(self):
        self.calls = []
        self.answers = {}

    def __call__(self, action, payload):
        name = action.rsplit("/", 1)[-1]
        self.calls.append((name, payload))
        answer = self.answers.get(name, "<a:Status>2</a:Status>")
        return envelope(answer(payload) if callable(answer) else answer)

    def called(self, name):
        return [payload for operation, payload in self.calls if operation == name]


@pytest.fixture
def sfs(monkeypatch):
    server = Sfs()
    monkeypatch.setattr(services, "get_client", lambda: EFacturaClient("https://sfs.test/Service.svc", "u", "p", transport=server))
    return server


@pytest.fixture
def client_sfs(sfs):
    return services.get_client()


@pytest.fixture
def sale(company, client):
    return Document.objects.create(company=company, doc_type="invoice", date=date(2026, 11, 6), partner=client, number="FAC-1", status=Document.POSTED)


@pytest.fixture
def sent(sale):
    return EInvoice.objects.create(document=sale, state="sent", api_id="ERP-1", seria="EAA", number="1", invoice_status=None)


@pytest.fixture
def admin(db):
    api = APIClient()
    user = user_with_role("sef", "admin")
    api.credentials(HTTP_AUTHORIZATION=f"Token {session_key(user)}")
    return api


@pytest.fixture
def operator(db):
    api = APIClient()
    user = user_with_role("operator", "accountant")
    api.credentials(HTTP_AUTHORIZATION=f"Token {session_key(user)}")
    return api


# Clientul SOAP


def test_statuses_asks_by_series_and_number(sfs, client_sfs):
    sfs.answers["CheckInvoicesStatus"] = "<a:Status>2</a:Status>" + invoice("EAA", "1", 8)
    assert client_sfs.statuses([("EAA", "1")])[0]["status"] == 8
    assert "<a:Number>1</a:Number><a:Seria>EAA</a:Seria>" in sfs.called("CheckInvoicesStatus")[0]


def test_rejected_list_carries_the_reason(sfs, client_sfs):
    sfs.answers["GetRejectedInvoices"] = "<a:Status>2</a:Status>" + invoice("EAA", "1", 2, "Pret gresit")
    assert client_sfs.rejected(SUPPLIER)[0]["message"] == "Pret gresit"
    assert f"<a:ActorRole>{SUPPLIER}</a:ActorRole>" in sfs.called("GetRejectedInvoices")[0]


def test_pdf_is_decoded_and_fields_follow_the_schema_order(sfs, client_sfs):
    sfs.answers["GetInvoicesContentForPrint"] = f"<a:Status>2</a:Status><a:Result><a:Content>{PDF}</a:Content><a:Format>PDF</a:Format></a:Result>"
    assert client_sfs.invoice_pdf("EAA", "1", BUYER).startswith(b"%PDF")
    payload = sfs.called("GetInvoicesContentForPrint")[0]
    assert payload.index("SeriaAndNumbers") < payload.index("ActorRole") < payload.index("Orientation")


def test_missing_pdf_is_an_error(sfs, client_sfs):
    sfs.answers["GetInvoicesContentForPrint"] = "<a:Status>2</a:Status><a:Result><a:Message>Nu exista</a:Message></a:Result>"
    with pytest.raises(EFacturaError, match="Nu exista"):
        client_sfs.invoice_pdf("EAA", "1", SUPPLIER)


def test_qr_codes_are_read(sfs, client_sfs):
    sfs.answers["GetInvoicesQRcodes"] = (
        "<a:Status>2</a:Status><a:InvoiceQRCode><a:Number>1</a:Number><a:Seria>EAA</a:Seria>"
        f"<a:QRCode>{PNG}</a:QRCode><a:QRCodeText>https://x</a:QRCodeText></a:InvoiceQRCode>"
    )
    assert client_sfs.qr_codes([("EAA", "1")])[0] == {"seria": "EAA", "number": "1", "image": PNG, "text": "https://x"}


def test_logs_are_read_for_the_interval(sfs, client_sfs):
    sfs.answers["GetLogs"] = (
        "<a:Status>2</a:Status><a:RequestLog><a:EndDateTime>2026-11-06T10:00:01</a:EndDateTime><a:Error>Rau</a:Error>"
        "<a:Method>PostInvoices</a:Method><a:StartDateTime>2026-11-06T10:00:00</a:StartDateTime><a:Status>3</a:Status><a:Username>Furnicuta</a:Username></a:RequestLog>"
    )
    row = client_sfs.logs("2026-11-01", "2026-11-06")[0]
    assert (row["method"], row["error"], row["status"]) == ("PostInvoices", "Rau", "3")
    assert "<a:From>2026-11-01T00:00:00</a:From><a:To>2026-11-06T23:59:59</a:To>" in sfs.called("GetLogs")[0]


def test_attachment_uses_its_own_operation_and_schema_order(sfs, client_sfs):
    sfs.answers["PostInvoicesWithAttachment"] = "<a:Status>2</a:Status><a:TotalInvoicesPosted>1</a:TotalInvoicesPosted>"
    assert client_sfs.post_invoice("<Documents/>", {"name": "aviz.pdf", "content": PDF})[0] is True
    payload = sfs.called("PostInvoicesWithAttachment")[0]
    assert payload.index("ActorRole") < payload.index("<a:Attachment>") < payload.index("InvoicesXml>")
    assert f"<a:FileContent>{PDF}</a:FileContent><a:FileName>aviz.pdf</a:FileName>" in payload
    assert not sfs.called("PostInvoices")


# Starile facturilor trimise


def test_refresh_updates_status_of_sent_invoice(sfs, company, sent):
    sfs.answers["CheckInvoicesStatus"] = "<a:Status>2</a:Status>" + invoice("EAA", "1", 8)
    result = services.refresh_sent(company)
    sent.refresh_from_db()
    assert sent.invoice_status == 8
    assert (result["checked"], result["changed"]) == (1, 1)


def test_refresh_finds_number_of_invoice_signed_in_portal(sfs, company, sale):
    item = EInvoice.objects.create(document=sale, state="sent", api_id="ERP-9")
    sfs.answers["SearchInvoices"] = "<a:Status>2</a:Status>" + invoice("EAA", "7", 1)
    sfs.answers["CheckInvoicesStatus"] = "<a:Status>2</a:Status>" + invoice("EAA", "7", 7)
    services.refresh_sent(company)
    item.refresh_from_db()
    assert (item.seria, item.number, item.invoice_status) == ("EAA", "7", 7)
    assert "<a:APIeInvoiceId>ERP-9</a:APIeInvoiceId>" in sfs.called("SearchInvoices")[0]


def test_refused_invoice_keeps_the_reason_and_is_no_longer_active(sfs, company, sent):
    sfs.answers["GetRejectedInvoices"] = "<a:Status>2</a:Status>" + invoice("EAA", "1", 2, "Pret gresit")
    result = services.refresh_sent(company)
    sent.refresh_from_db()
    assert sent.invoice_status == 2 and sent.message == "Pret gresit"
    assert sent.is_active is False
    assert result["rejected"] == [{"seria": "EAA", "number": "1", "message": "Pret gresit", "document": "FAC-1"}]


def test_refusal_of_invoice_issued_outside_the_application_is_listed(sfs, company):
    sfs.answers["GetRejectedInvoices"] = "<a:Status>2</a:Status>" + invoice("EAB", "5", 2, "Alt motiv")
    assert services.refresh_sent(company)["rejected"][0]["document"] == ""


def unknown_at_sfs(payload):
    if "TEST" in payload:
        raise EFacturaError("Serverul e-Factura a respins conexiunea: HTTP 500.")
    return "<a:Status>2</a:Status>" + invoice("EAA", "1", 8)


def test_invoice_unknown_at_sfs_does_not_stop_the_others(sfs, company, client, sent):
    other = Document.objects.create(company=company, doc_type="invoice", date=date(2026, 11, 6), partner=client, number="FAC-2", status=Document.POSTED)
    EInvoice.objects.create(document=other, state="sent", api_id="proba", seria="TEST", number="4")
    sfs.answers["CheckInvoicesStatus"] = unknown_at_sfs
    result = services.refresh_sent(company)
    sent.refresh_from_db()
    assert sent.invoice_status == 8
    assert result["skipped"] == ["TEST 4"]


def test_qr_of_unknown_invoice_does_not_stop_the_others(sfs, company, client, sent):
    other = Document.objects.create(company=company, doc_type="invoice", date=date(2026, 11, 6), partner=client, number="FAC-2", status=Document.POSTED)
    EInvoice.objects.create(document=other, state="sent", api_id="proba", seria="TEST", number="4")

    def answer(payload):
        if "TEST" in payload:
            raise EFacturaError("HTTP 500")
        return f"<a:Status>2</a:Status><a:InvoiceQRCode><a:Number>1</a:Number><a:Seria>EAA</a:Seria><a:QRCode>{PNG}</a:QRCode></a:InvoiceQRCode>"

    sfs.answers["GetInvoicesQRcodes"] = answer
    services.refresh_sent(company)
    sent.refresh_from_db()
    assert sent.qr_image == PNG


def test_closed_invoice_is_not_checked_again(sfs, company, sent):
    sent.invoice_status = 5
    sent.save()
    services.refresh_sent(company)
    assert not sfs.called("CheckInvoicesStatus")


def test_refresh_stores_qr_once(sfs, company, sent):
    sfs.answers["GetInvoicesQRcodes"] = f"<a:Status>2</a:Status><a:InvoiceQRCode><a:Number>1</a:Number><a:Seria>EAA</a:Seria><a:QRCode>{PNG}</a:QRCode></a:InvoiceQRCode>"
    services.refresh_sent(company)
    services.refresh_sent(company)
    sent.refresh_from_db()
    assert sent.qr_image == PNG
    assert len(sfs.called("GetInvoicesQRcodes")) == 1


def test_qr_failure_does_not_stop_status_update(sfs, company, sent):
    sfs.answers["CheckInvoicesStatus"] = "<a:Status>2</a:Status>" + invoice("EAA", "1", 8)
    sfs.answers["GetInvoicesQRcodes"] = "<a:Status>3</a:Status><a:Message>Fara QR</a:Message>"
    services.refresh_sent(company)
    sent.refresh_from_db()
    assert sent.invoice_status == 8


def test_print_shows_the_qr_of_a_sent_invoice(sent):
    sent.qr_image = PNG
    sent.save()
    assert f"data:image/png;base64,{PNG}" in render_document(sent.document)


def test_print_without_qr_has_no_image(sale):
    assert "data:image" not in render_document(sale)


# Facturi primite care asteapta semnatura


AWAITING_XML = (
    '&lt;Document&gt;&lt;SupplierInfo&gt;&lt;DeliveryDate&gt;2026-11-05T00:00:00&lt;/DeliveryDate&gt;&lt;Supplier IDNO="100" Title="Furnizor"/&gt;'
    '&lt;Merchandises&gt;&lt;Row Name="A" Quantity="1" UnitPriceWithoutTVA="10" TVA="20" TotalTVA="2.00" TotalPrice="12.00"/&gt;&lt;/Merchandises&gt;&lt;/SupplierInfo&gt;&lt;/Document&gt;'
)


def test_awaiting_lists_invoices_to_sign_without_saving(sfs, company):
    sfs.answers["SearchInvoices"] = "<a:Status>2</a:Status>" + invoice("EAA", "9", 7)
    sfs.answers["GetInvoicesBySeriaNumber"] = f"<a:Status>2</a:Status><a:XmlInvoice><a:Number>9</a:Number><a:Seria>EAA</a:Seria><a:Xml>{AWAITING_XML}</a:Xml></a:XmlInvoice>"
    rows = services.awaiting_signature(company, "2026-11-01", "2026-11-30")
    assert rows[0]["supplier_name"] == "Furnizor"
    assert rows[0]["total"] == 12
    assert "<a:InvoiceStatus>7</a:InvoiceStatus>" in sfs.called("SearchInvoices")[0]
    assert f"<a:ActorRole>{BUYER}</a:ActorRole>" in sfs.called("SearchInvoices")[0]
    assert not IncomingInvoice.objects.exists()


def test_awaiting_keeps_invoice_it_cannot_read(sfs, company):
    sfs.answers["SearchInvoices"] = "<a:Status>2</a:Status>" + invoice("EAA", "9", 7)
    sfs.answers["GetInvoicesBySeriaNumber"] = "<a:Status>2</a:Status><a:XmlInvoice><a:Number>9</a:Number><a:Seria>EAA</a:Seria><a:Xml>rau</a:Xml></a:XmlInvoice>"
    assert services.awaiting_signature(company, "2026-11-01", "2026-11-30")[0]["number"] == "9"


# Parteneri


def test_check_reports_problems_without_changing_partners(sfs, db):
    good = Partner.objects.create(name="Bun", fiscal_code="1", address="x", vat_code="y")
    Partner.objects.create(name="Lipsa", fiscal_code="2")
    Partner.objects.create(name="Fara e-Factura", fiscal_code="3", address="x", vat_code="y")
    sfs.answers["GetTaxpayersInfo"] = "<a:Status>2</a:Status>" + taxpayer("1") + taxpayer("3", actor="false")
    result = services.check_partners()
    assert result["checked"] == 3 and result["ok"] == 1
    assert {row["name"]: row["problem"] for row in result["rows"]} == {"Lipsa": "Nu există la SFS", "Fara e-Factura": "Nu folosește e-Factura"}
    good.refresh_from_db()
    assert good.address == "x"


def test_fill_changes_only_empty_fields_of_every_partner_with_that_code(sfs, db):
    first = Partner.objects.create(name="Depozit", fiscal_code="1", address="Adresa mea")
    second = Partner.objects.create(name="Magazin", fiscal_code="1")
    sfs.answers["GetTaxpayersInfo"] = "<a:Status>2</a:Status>" + taxpayer("1")
    assert services.check_partners(fill=True)["filled"] == 2
    first.refresh_from_db()
    second.refresh_from_db()
    assert (first.name, first.address, first.vat_code) == ("Depozit", "Adresa mea", "0000001")
    assert (second.name, second.address, second.vat_code) == ("Magazin", "Chisinau", "0000001")


def test_rejected_batch_does_not_stop_the_check(sfs, db):
    for code in range(60):
        Partner.objects.create(name=f"P{code}", fiscal_code=f"{code:03d}")
    sfs.answers["GetTaxpayersInfo"] = lambda payload: "<a:Status>3</a:Status><a:Message>Prea multe</a:Message>" if "<b:string>000<" in payload else "<a:Status>2</a:Status>"
    result = services.check_partners()
    assert result["errors"] == ["e-Factura a raportat o eroare: Prea multe"]
    assert result["checked"] == 10


def test_partners_without_fiscal_code_are_skipped(sfs, db):
    Partner.objects.create(name="Fara cod")
    assert services.check_partners()["checked"] == 0
    assert not sfs.called("GetTaxpayersInfo")


# Atasament


@pytest.mark.parametrize(
    "attachment",
    [
        {"name": "poza.png", "content": PDF},
        {"name": "aviz.pdf", "content": base64.b64encode(b"nu e pdf").decode()},
        {"name": "aviz.pdf", "content": "%%%"},
        {"name": "", "content": PDF},
    ],
)
def test_bad_attachment_is_refused_before_sending(sfs, sale, company, attachment, monkeypatch):
    monkeypatch.setattr(services, "build_invoice_xml", lambda doc, api_id: "<Documents/>")
    with pytest.raises(BusinessError):
        services.send_invoice(sale, attachment=attachment)
    assert not sfs.calls


def test_attachment_over_10_mb_is_refused(sfs, sale, monkeypatch):
    monkeypatch.setattr(services, "MAX_ATTACHMENT", 10)
    monkeypatch.setattr(services, "build_invoice_xml", lambda doc, api_id: "<Documents/>")
    with pytest.raises(BusinessError, match="10 MB"):
        services.send_invoice(sale, attachment={"name": "aviz.pdf", "content": PDF})


def test_send_passes_attachment(sfs, sale, monkeypatch):
    monkeypatch.setattr(services, "build_invoice_xml", lambda doc, api_id: "<Documents/>")
    sfs.answers["PostInvoicesWithAttachment"] = "<a:Status>2</a:Status><a:TotalInvoicesPosted>1</a:TotalInvoicesPosted>"
    assert services.send_invoice(sale, attachment={"name": "aviz.pdf", "content": PDF}).state == "sent"


# API


def test_api_outgoing_lists_sent_invoices(operator, company, sent):
    row = operator.get(f"/api/efactura/outgoing/?company={company.id}").data[0]
    assert (row["document"], row["seria"], row["number"]) == ("FAC-1", "EAA", "1")
    assert row["label"]


def test_api_refresh(operator, sfs, company, sent):
    response = operator.post("/api/efactura/outgoing/refresh/", {"company": company.id}, format="json")
    assert response.data["checked"] == 1


def test_api_awaiting(operator, sfs, company):
    response = operator.get(f"/api/efactura/awaiting/?company={company.id}&date_from=2026-11-01&date_to=2026-11-30")
    assert response.data == []


def test_api_partner_check(operator, sfs):
    assert operator.post("/api/efactura/partners/check/", {"fill": False}, format="json").data["checked"] == 0


def test_api_logs_are_for_administrators(operator, admin, sfs):
    url = "/api/efactura/logs/?date_from=2026-11-01&date_to=2026-11-06"
    assert operator.get(url).status_code == 403
    assert admin.get(url).status_code == 200


def test_api_official_pdf_of_sent_invoice(operator, sfs, sent):
    sfs.answers["GetInvoicesContentForPrint"] = f"<a:Status>2</a:Status><a:Result><a:Content>{PDF}</a:Content></a:Result>"
    response = operator.get(f"/api/documents/{sent.document_id}/efactura-pdf/")
    assert response["Content-Type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")
    assert f"<a:ActorRole>{SUPPLIER}</a:ActorRole>" in sfs.called("GetInvoicesContentForPrint")[0]


def test_api_pdf_needs_a_number_from_sfs(operator, sfs, sale):
    assert operator.get(f"/api/documents/{sale.id}/efactura-pdf/").status_code == 400


def test_api_official_pdf_of_incoming_invoice(operator, sfs, company):
    incoming = IncomingInvoice.objects.create(company=company, seria="EAA", number="3", supplier_idno="1", total=1, vat_total=0, xml="<x/>")
    sfs.answers["GetInvoicesContentForPrint"] = f"<a:Status>2</a:Status><a:Result><a:Content>{PDF}</a:Content></a:Result>"
    response = operator.get(f"/api/efactura/incoming/{incoming.id}/pdf/")
    assert response.content.startswith(b"%PDF")
    assert f"<a:ActorRole>{BUYER}</a:ActorRole>" in sfs.called("GetInvoicesContentForPrint")[0]
