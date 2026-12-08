"""Comportamente cerute de ghidul de integrare SIA e-Factura (2025)."""
import io

import pytest

from efactura import client as client_module
from efactura import services
from efactura.client import BUYER, EFacturaClient, EFacturaError
from efactura.models import IncomingInvoice
from efactura.xml import parse_invoice_xml


def answering(result):
    answer = (
        '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body>'
        f'<Response xmlns:a="urn:a"><Result>{result}</Result></Response></s:Body></s:Envelope>'
    )
    return EFacturaClient("https://sfs.test/Service.svc", "u", "p", transport=lambda action, payload: answer)


FAILED = "<a:Status>3</a:Status><a:Message>Eroare la executare</a:Message>"


@pytest.mark.parametrize(
    "call",
    [
        lambda client: client.search(BUYER),
        lambda client: client.invoice_xml([("EAA", "1")]),
        lambda client: client.taxpayer("1"),
    ],
)
def test_status_3_is_an_error_not_an_empty_result(call):
    with pytest.raises(EFacturaError, match="Eroare la executare"):
        call(answering(FAILED))


def test_status_3_without_message_is_still_an_error():
    with pytest.raises(EFacturaError):
        answering("<a:Status>3</a:Status>").search(BUYER)


def test_post_keeps_the_error_message_from_sfs():
    client = answering("<a:Status>3</a:Status><a:ErrorMessage>XML incorect</a:ErrorMessage>")
    assert client.post_invoice("<Documents/>") == (False, "XML incorect")


ROW = 'Name="Marfa" Quantity="2" UnitPriceWithoutTVA="10.00" TotalPriceWithoutTVA="20.00" TVA="20" TotalTVA="4.00" TotalPrice="24.00"'


def test_reads_invoice_whose_root_is_supplier_info():
    data = parse_invoice_xml(
        f'<SupplierInfo><Supplier IDNO="100" Title="Furnizor"/><Merchandises><Row {ROW}/></Merchandises></SupplierInfo>'
    )
    assert data["supplier_idno"] == "100"
    assert data["total"] == 24


def test_reads_invoice_kept_with_its_signatures():
    data = parse_invoice_xml(
        f'<Documents><Document><SupplierInfo><Supplier IDNO="100"/><Merchandises><Row {ROW}/></Merchandises></SupplierInfo>'
        "<Signatures/></Document></Documents>"
    )
    assert data["supplier_idno"] == "100"


def test_issue_date_wins_over_delivery_date():
    data = parse_invoice_xml(
        '<SupplierInfo><IssuedDate>2025-05-29T15:32:08+03:00</IssuedDate><DeliveryDate>2025-06-02T00:00:00</DeliveryDate>'
        '<Supplier IDNO="100"/></SupplierInfo>'
    )
    assert data["issued_on"] == "2025-05-29"


def test_delivery_date_is_used_when_issue_date_is_empty():
    data = parse_invoice_xml('<SupplierInfo><IssuedDate/><DeliveryDate>2025-06-02T00:00:00</DeliveryDate><Supplier IDNO="100"/></SupplierInfo>')
    assert data["issued_on"] == "2025-06-02"


def test_requests_name_the_application_as_agreed_with_sfs(monkeypatch):
    sent = []

    def answer(request, timeout):
        sent.append(request)
        return io.BytesIO(b"<x/>")

    monkeypatch.setattr(client_module.urllib.request, "urlopen", answer)
    EFacturaClient("https://sfs.test/Service.svc", "u", "p")._http("action", "<x/>")
    assert sent[0].get_header("User-agent") == "DM-ERP/1.0 (DemoTrade SRL)"


def test_reads_real_invoice_with_document_root():
    data = parse_invoice_xml(f'<Document><SupplierInfo><Supplier IDNO="100"/><Merchandises><Row {ROW}/></Merchandises></SupplierInfo></Document>')
    assert data["supplier_idno"] == "100"


def test_dash_means_no_vat_rate():
    row = ROW.replace('TVA="20"', 'TVA="-"').replace('TotalTVA="4.00"', 'TotalTVA="0.00"')
    data = parse_invoice_xml(f'<Document><SupplierInfo><Supplier IDNO="100"/><Merchandises><Row {row}/></Merchandises></SupplierInfo></Document>')
    assert data["lines"][0]["vat_rate"] == 0


def test_unknown_vat_value_is_still_refused():
    row = ROW.replace('TVA="20"', 'TVA="abc"')
    with pytest.raises(Exception, match="TVA"):
        parse_invoice_xml(f'<Document><SupplierInfo><Supplier IDNO="100"/><Merchandises><Row {row}/></Merchandises></SupplierInfo></Document>')


class FakeSfs:
    good = f'<Document><SupplierInfo><Supplier IDNO="100"/><Merchandises><Row {ROW}/></Merchandises></SupplierInfo></Document>'
    bad = f'<Document><SupplierInfo><Supplier IDNO="100"/><Merchandises><Row {ROW.replace(chr(34) + "20" + chr(34), chr(34) + "abc" + chr(34))}/></Merchandises></SupplierInfo></Document>'

    def search(self, *args, **kwargs):
        return [{"seria": "EAA", "number": n} for n in ("1", "2", "3")]

    def invoice_xml(self, pairs):
        return {("EAA", "1"): self.good, ("EAA", "2"): self.bad, ("EAA", "3"): self.good}


def test_one_bad_invoice_does_not_stop_the_others(company, monkeypatch):
    monkeypatch.setattr(services, "get_client", FakeSfs)
    result = services.sync_incoming(company, "2026-01-01", "2026-12-31")
    assert result["created"] == 2
    assert len(result["failed"]) == 1 and "EAA 2" in result["failed"][0]
    assert IncomingInvoice.objects.filter(company=company).count() == 2
