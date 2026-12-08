"""Client SOAP pentru SIA e-Factura.

Autentificarea este UsernameToken peste HTTPS, conform WSDL-ului public.
Parola nu ajunge niciodata in mesaje de eroare sau jurnale.
"""
import base64
import binascii
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape

from defusedxml import ElementTree as SafeTree
from defusedxml.common import DefusedXmlException

SOAP_NS = "http://schemas.xmlsoap.org/soap/envelope/"
WSSE_NS = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"
WSU_NS = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd"
PASSWORD_TEXT = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordText"
MODEL_NS = "http://schemas.datacontract.org/2004/07/AX.EFactura.Model.ApiModel"
ARRAYS_NS = "http://schemas.microsoft.com/2003/10/Serialization/Arrays"
SUPPLIER, BUYER = 1, 2
OK, FAILED = "2", "3"
SERVICE_URL = "https://efactura-api.sfs.md/Service.svc"
USER_AGENT = "DM-ERP/1.0 (DemoTrade SRL)"  # Identificarea convenita cu SFS.


class EFacturaError(Exception):
    """Serviciul nu a raspuns sau a raspuns cu eroare."""


def _local(element):
    return element.tag.rsplit("}", 1)[-1]


def _child(node, name):
    return next((item for item in node if _local(item) == name), None)


def _text(node, name):
    item = _child(node, name)
    return (item.text or "") if item is not None else ""


def _nodes(node, name):
    return [item for item in node.iter() if _local(item) == name]


def _found(result):
    rows = []
    for invoice in _nodes(result, "Invoice"):
        status = _text(invoice, "InvoiceStatus")
        rows.append(
            {
                "seria": _text(invoice, "Seria"),
                "number": _text(invoice, "Number"),
                "status": int(status) if status else None,
                "message": _text(invoice, "Message"),
            }
        )
    return rows


def _pairs(pairs):
    items = "".join(
        f"<a:InvoiceIndentificator><a:Number>{escape(number)}</a:Number><a:Seria>{escape(seria)}</a:Seria>"
        "</a:InvoiceIndentificator>"
        for seria, number in pairs
    )
    return f"<a:SeriaAndNumbers>{items}</a:SeriaAndNumbers>"


def _taxpayer(item):
    return {
        "idno": _text(item, "IDNO"),
        "name": _text(item, "Name"),
        "address": _text(item, "Address"),
        "vat_code": _text(item, "CodTVA"),
        "is_actor": _text(item, "IsEFacturaActor") == "true",
        "exists": _text(item, "ExistInTaxRegistry") == "true",
    }


class EFacturaClient:
    def __init__(self, url, username, password, transport=None):
        if not url.startswith("https://"):
            raise EFacturaError("Adresa e-Factura trebuie să folosească HTTPS.")
        self.url = url
        self.username = username
        self.password = password
        self.transport = transport or self._http

    def _http(self, action, payload):
        request = urllib.request.Request(
            self.url,
            data=payload.encode("utf-8"),
            headers={"Content-Type": "text/xml; charset=utf-8", "SOAPAction": f'"{action}"', "User-Agent": USER_AGENT},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            body = error.read().decode("utf-8", "replace").strip()
            page = body[:15].lower().startswith(("<!doctype", "<html"))
            if body.startswith("<") and not page:
                return body
            detail = f" ({body[:60]})" if body and not page else ""
            raise EFacturaError(f"Serverul e-Factura a respins conexiunea: HTTP {error.code}{detail}.") from None
        except OSError:
            raise EFacturaError("Serviciul e-Factura nu răspunde.") from None

    def _envelope(self, operation, body):
        now = datetime.now(timezone.utc)
        created = now.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        expires = (now + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        return (
            f'<s:Envelope xmlns:s="{SOAP_NS}" xmlns:u="{WSU_NS}"><s:Header>'
            f'<o:Security s:mustUnderstand="1" xmlns:o="{WSSE_NS}">'
            f'<u:Timestamp u:Id="_0"><u:Created>{created}</u:Created><u:Expires>{expires}</u:Expires></u:Timestamp>'
            f"<o:UsernameToken><o:Username>{escape(self.username)}</o:Username>"
            f'<o:Password Type="{PASSWORD_TEXT}">{escape(self.password)}</o:Password></o:UsernameToken>'
            "</o:Security></s:Header><s:Body>"
            f'<{operation} xmlns="http://tempuri.org/"><request xmlns:a="{MODEL_NS}" '
            f'xmlns:i="http://www.w3.org/2001/XMLSchema-instance">'
            f"<a:RequestId>{uuid.uuid4()}</a:RequestId>{body}</request></{operation}>"
            "</s:Body></s:Envelope>"
        )

    def _call(self, operation, body, check=True):
        answer = self.transport(f"http://tempuri.org/IService/{operation}", self._envelope(operation, body))
        try:
            root = SafeTree.fromstring(answer or "", forbid_dtd=True)
        except (DefusedXmlException, SyntaxError, ValueError):
            raise EFacturaError("Răspuns necunoscut de la e-Factura.") from None
        faults = _nodes(root, "Fault")
        if faults:
            raise EFacturaError("e-Factura a refuzat cererea. Verifică utilizatorul API.")
        bodies = _nodes(root, "Body")
        if not bodies or not len(bodies[0]) or not len(bodies[0][0]):
            raise EFacturaError("Răspuns gol de la e-Factura.")
        result = bodies[0][0][0]
        if check and _text(result, "Status") == FAILED:
            raise EFacturaError(f"e-Factura a raportat o eroare: {_text(result, 'Message') or 'fără detalii'}")
        return result

    def post_invoice(self, xml, attachment=None):
        # In schema serviciului, fisierul sta in elementul Attachment.
        extra = (
            f"<a:Attachment><a:FileContent>{escape(attachment['content'])}</a:FileContent>"
            f"<a:FileName>{escape(attachment['name'])}</a:FileName></a:Attachment>"
            if attachment
            else ""
        )
        result = self._call(
            "PostInvoicesWithAttachment" if attachment else "PostInvoices",
            f"<a:ActorRole>{SUPPLIER}</a:ActorRole>{extra}<a:InvoicesXml>{escape(xml)}</a:InvoicesXml>"
            "<a:InvoicesXmlStatus>0</a:InvoicesXmlStatus>",
            check=False,
        )
        ok = _text(result, "Status") == OK and _text(result, "TotalInvoicesPosted") not in ("", "0")
        return ok, _text(result, "ErrorMessage")

    def search(self, actor, api_id=None, status=None, date_from=None, date_to=None):
        # Ordinea campurilor este cea din schema serviciului.
        parts = []
        if api_id:
            parts.append(f"<a:APIeInvoiceId>{escape(api_id)}</a:APIeInvoiceId>")
        if status is not None:
            parts.append(f"<a:InvoiceStatus>{int(status)}</a:InvoiceStatus>")
        if date_from and date_to:
            parts.append(
                f"<a:IssuedOn><a:EndDate>{date_to}T23:59:59</a:EndDate>"
                f"<a:StartDate>{date_from}T00:00:00</a:StartDate></a:IssuedOn>"
            )
        result = self._call(
            "SearchInvoices", f"<a:ActorRole>{actor}</a:ActorRole><a:Parameters>{''.join(parts)}</a:Parameters>"
        )
        return _found(result)

    def statuses(self, pairs):
        return _found(self._call("CheckInvoicesStatus", _pairs(pairs)))

    def accepted(self, actor):
        return _found(self._call("GetAcceptedInvoices", f"<a:ActorRole>{actor}</a:ActorRole>"))

    def rejected(self, actor):
        return _found(self._call("GetRejectedInvoices", f"<a:ActorRole>{actor}</a:ActorRole>"))

    def invoice_xml(self, pairs):
        result = self._call("GetInvoicesBySeriaNumber", _pairs(pairs))
        return {(_text(item, "Seria"), _text(item, "Number")): _text(item, "Xml") for item in _nodes(result, "XmlInvoice")}

    def invoice_pdf(self, seria, number, actor):
        result = self._call(
            "GetInvoicesContentForPrint",
            f"{_pairs([(seria, number)])}<a:ActorRole>{actor}</a:ActorRole><a:Orientation>0</a:Orientation>",
        )
        contents = [item for item in _nodes(result, "Content") if item.text]
        if not contents:
            messages = [item.text for item in _nodes(result, "Message") if item.text]
            raise EFacturaError(messages[0] if messages else "e-Factura nu a returnat PDF-ul.")
        try:
            return base64.b64decode(contents[0].text)
        except (binascii.Error, ValueError):
            raise EFacturaError("Răspuns necunoscut de la e-Factura.") from None

    def qr_codes(self, pairs):
        result = self._call("GetInvoicesQRcodes", _pairs(pairs))
        return [
            {
                "seria": _text(item, "Seria"),
                "number": _text(item, "Number"),
                "image": _text(item, "QRCode"),
                "text": _text(item, "QRCodeText"),
            }
            for item in _nodes(result, "InvoiceQRCode")
        ]

    def logs(self, date_from, date_to):
        result = self._call("GetLogs", f"<a:From>{date_from}T00:00:00</a:From><a:To>{date_to}T23:59:59</a:To>")
        return [
            {
                "started": _text(item, "StartDateTime"),
                "method": _text(item, "Method"),
                "status": _text(item, "Status"),
                "error": _text(item, "Error"),
                "username": _text(item, "Username"),
            }
            for item in _nodes(result, "RequestLog")
        ]

    def taxpayers(self, codes):
        items = "".join(f"<b:string>{escape(code)}</b:string>" for code in codes)
        result = self._call("GetTaxpayersInfo", f'<a:FiscalCodes xmlns:b="{ARRAYS_NS}">{items}</a:FiscalCodes>')
        return [_taxpayer(item) for item in _nodes(result, "Taxpayer")]

    def taxpayer(self, code):
        found = self.taxpayers([code])
        return found[0] if found else None
