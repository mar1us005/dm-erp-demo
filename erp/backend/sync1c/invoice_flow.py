"""Drumul unei facturi pana in 1C: eliberare, e-Factura, preluarea numarului si verificarea, apoi transportul.

Aici stau valorile implicite ale facturii in 1C (aceleasi la fiecare factura), verificarea dinaintea trimiterii si
treptele aratate pe document. Scrierea in 1C ramane in direct.py si onec.py.
"""
from decimal import Decimal

from django.conf import settings

from accounts.models import SecuritySetting
from core.exceptions import BusinessError

KEY = "onec_sale_defaults"
# Camp -> lungimea maxima. Codurile sunt cele din nomenclatoarele 1C („Контрагенты”, „Сотрудники”).
FIELDS = {"description": 60, "loading": 200, "carrier_code": 20, "carrier_name": 120, "handed_by_code": 20, "handed_by_name": 120}
CENT = Decimal("0.01")


def defaults():
    """Ce se pune pe fiecare factura trimisa in 1C. Ce nu e salvat din aplicatie vine din setarile serverului."""
    saved = SecuritySetting.get(KEY) or {}
    base = {
        "description": settings.ONEC_SALE_DESCRIPTION, "loading": "", "carrier_code": settings.ONEC_CARRIER_CODE, "carrier_name": "",
        "handed_by_code": settings.ONEC_HANDED_BY_CODE, "handed_by_name": "",
    }
    return {field: saved.get(field, base[field]) if field in saved else base[field] for field in FIELDS}


def save_defaults(data):
    if not isinstance(data, dict):
        raise BusinessError("Valorile implicite ale facturii nu au forma așteptată.")
    clean = {field: str(data.get(field) or "").strip()[:size] for field, size in FIELDS.items()}
    if not clean["description"]:
        raise BusinessError("Descrierea livrării nu poate rămâne goală; pe facturile din 1C este „Marfa”.")
    SecuritySetting.put(KEY, clean)
    return defaults()


def delivery(doc):
    """Datele de livrare ale facturii in 1C: mereu aceleasi, plus adresa clientului. Incarcarea fara valoare salvata
    este adresa firmei."""
    values = defaults()
    details = doc.details or {}
    return {
        "description": values["description"], "loading": values["loading"] or doc.company.address, "unloading": doc.partner.address,
        "carrier_code": values["carrier_code"], "handed_by_code": values["handed_by_code"],
        # Cazurile rare, scrise de mana pe factura: masina, delegatia, documentele anexate.
        "vehicle": details.get("vehicle", ""), "attached_docs": details.get("attached_docs", ""),
        "proxy_number": details.get("proxy_number", ""), "proxy_date": details.get("proxy_date", ""),
        "proxy_person": details.get("proxy_person", ""),
    }


def summary(doc):
    """Ce pleaca in 1C pe langa randuri, in cuvinte, pentru fila „Document”."""
    values, sent = defaults(), delivery(doc)
    return {
        "description": sent["description"], "loading": sent["loading"], "unloading": sent["unloading"],
        "carrier": values["carrier_name"] or (f"codul {values['carrier_code']}" if values["carrier_code"] else ""),
        "handed_by": values["handed_by_name"] or (f"codul {values['handed_by_code']}" if values["handed_by_code"] else ""),
        "delivery_date": doc.date.isoformat(),
    }


def total_problem(doc, einvoice):
    """Factura semnata in e-Factura trebuie sa aiba acelasi total si acelasi TVA ca documentul din DM."""
    if einvoice is None or not einvoice.xml:
        return ""
    from efactura.xml import parse_invoice_xml

    try:
        signed = parse_invoice_xml(einvoice.xml)
    except BusinessError:
        return ""
    if abs(signed["total"] - doc.total) > CENT or abs(signed["vat_total"] - doc.vat_total) > CENT:
        return (
            f"în e-Factura are totalul {signed['total']:.2f} (TVA {signed['vat_total']:.2f}), "
            f"iar în DM {doc.total:.2f} (TVA {doc.vat_total:.2f})"
        )
    return ""


def stop_reason(doc, source):
    """Motivul pentru care documentul nu pleaca in 1C, gol daca poate pleca. Folosit de trimitere si de verificare."""
    from . import direct, services

    reason = services._efactura_problem(doc, source, any_rate=True) or direct._vat_problem(doc)
    if not reason and doc.doc_type == "invoice":
        reason = total_problem(doc, source)
    return reason


def _numbered(doc, source):
    """Documentul are seria si numarul fiscal: factura semnata in e-Factura, intrarea legata de e-Factura primita."""
    if source is None or not source.seria or not source.number:
        return False
    return doc.doc_type != "invoice" or source.state == "sent"


def _server_on():
    return bool(settings.ONEC_REVENUE_ACCOUNT and settings.ONEC_COST_ACCOUNT and settings.ONEC_GOODS_ACCOUNT)


def _missing_in_1c(doc, lines, sale, direct):
    """Agentul si produsele care nu au inca cod in 1C."""
    stops = []
    if not direct._code(doc.company, "partner", doc.partner_id):
        stops.append(f"{'Clientul' if sale else 'Furnizorul'} {doc.partner.name} nu este în 1C; pleacă întâi la sincronizarea agenților.")
    missing = [line.product.name for line in lines if not direct._code(doc.company, "product", line.product_id)]
    if missing:
        more = f" și încă {len(missing) - 3}" if len(missing) > 3 else ""
        stops.append(f"Produse care nu sunt în 1C: {', '.join(missing[:3])}{more}.")
    return stops


def _account_problems(doc, lines, sale):
    """Conturile lipsa din schema contabila si randul de intrare care in 1C cere articolul de cheltuieli."""
    from documents import accounting

    if sale:
        return [] if all(accounting.of_sale(doc).values()) else ["Lipsește un cont din schema de vânzare; vezi „Setări contabile”."]
    accounts = accounting.of_document(doc)
    stops = [] if all(accounts.values()) else ["Lipsește un cont din schema contabilă a intrării; vezi „Setări contabile”."]
    for line in lines:
        account = accounting.line_account(line, accounts)
        if account and not accounting.is_stock(account):
            stops.append(f"{line.product.name} merge pe contul {account}, care în 1C cere articolul de cheltuieli; se introduce de mână.")
            break
    return stops


def _sale_warnings(doc):
    """Ce lipseste din livrarea facturii: adresele, transportatorul, cine preda marfa."""
    sent, values = delivery(doc), defaults()
    pairs = (
        (sent["loading"], "Adresa de încărcare nu este completată în valorile implicite ale facturii."),
        (sent["unloading"], "Clientul nu are adresă în DM; la descărcare se pune adresa lui din 1C, dacă există."),
        (values["carrier_code"], "Transportatorul nu este ales în valorile implicite ale facturii."),
        (values["handed_by_code"], "Cine predă marfa nu este ales în valorile implicite ale facturii."),
    )
    return [text for present, text in pairs if not present]


def _written_total(details):
    """Totalul scris de mana de pe factura furnizorului; None cand lipseste sau nu e un numar."""
    written = details.get("original_total")
    if written in ("", None):
        return None
    try:
        return Decimal(str(written))
    except ArithmeticError:
        return None


def _receipt_warnings(doc, source):
    """La intrare: totalul diferit de e-Factura sau de factura scrisa de mana si originalul care nu e inca in mana."""
    details = doc.details or {}
    warns = []
    if source is not None and abs(source.total - doc.total) > CENT:
        warns.append(f"În e-Factura primită totalul este {source.total:.2f}, iar intrarea are {doc.total:.2f}.")
    written = _written_total(details) if (doc.currency or "MDL") == "MDL" else None
    if written is not None and abs(written - doc.total) > CENT:
        warns.append(f"Pe factura furnizorului este scris totalul {written:.2f}, iar intrarea are {doc.total:.2f}.")
    if not details.get("in_hand"):
        warns.append("Documentul original al furnizorului nu este încă în mână.")
    return warns


def checks(doc):
    """„Verifica tot”: ce opreste documentul („stop”) si ce pleaca, dar merita stiut („warn”). Fara legatura cu 1C: se
    uita doar la ce stie DM. Ce se vede abia in 1C (unitatea, adresa clientului de acolo) se controleaza dupa trimitere.
    Ce spun deja treptele (lipsa numarului e-Factura) nu se repeta aici."""
    from . import direct

    sale = doc.doc_type == "invoice"
    source = direct._source(doc)
    numbered = _numbered(doc, source)
    lines = list(doc.lines.select_related("product"))
    reason = stop_reason(doc, source) if numbered else direct._vat_problem(doc)
    stops = [f"{'Factura' if sale else 'Intrarea'} {reason}."] if reason else []
    stops += _missing_in_1c(doc, lines, sale, direct)
    stops += _account_problems(doc, lines, sale)
    if numbered and not _server_on():
        stops.append("Trimiterea documentelor în 1C nu este pornită pe server.")
    warns = _sale_warnings(doc) if sale else _receipt_warnings(doc, source)
    return [{"level": "stop", "text": text} for text in stops] + [{"level": "warn", "text": text} for text in warns]


def header_problems(doc, header):
    """Ce a ajuns gol sau altfel in antetul facturii din 1C, ca propozitii. `header` vine din onec.document_header."""
    problems = []
    if header.get("delivery_date") != doc.date.isoformat():
        problems.append("În 1C data livrării nu este data facturii.")
    if not header.get("description"):
        problems.append("În 1C lipsește descrierea livrării.")
    if not header.get("loading"):
        problems.append("În 1C lipsește adresa de încărcare.")
    if not header.get("unloading"):
        problems.append("În 1C lipsește adresa de descărcare: clientul nu are adresă nici în 1C, nici în DM.")
    values = defaults()
    if values["carrier_code"] and header.get("carrier") != values["carrier_code"]:
        problems.append("În 1C transportatorul nu este cel ales în valorile implicite.")
    if values["handed_by_code"] and header.get("handed_by") != values["handed_by_code"]:
        problems.append("În 1C lipsește cine a predat marfa sau este altcineva.")
    if header.get("no_unit"):
        problems.append(f"În 1C {header['no_unit']} rânduri nu au unitate de măsură: produsele nu au unitate în nomenclatorul 1C.")
    if header.get("no_price"):
        problems.append(f"În 1C {header['no_price']} rânduri nu au preț.")
    return problems


def steps(doc):
    """Treptele documentului pana in 1C. Factura: eliberata, e-Factura, numar preluat, 1C. Intrarea: inregistrata,
    e-Factura primita, 1C. Starea: done, now, wait sau error."""
    from .direct import _source
    from .models import ExchangeItem

    sale = doc.doc_type == "invoice"
    source = _source(doc)
    posted = doc.status in ("posted", "protected")
    numbered = _numbered(doc, source)
    item = ExchangeItem.objects.filter(company=doc.company, kind="document", object_id=doc.pk).first()
    in_onec = bool(item and item.state == "confirmed")
    readback = (item.readback if item else None) or {}

    def state(done, ready, failed=False):
        return "error" if failed else "done" if done else "now" if ready else "wait"

    stops = [row["text"] for row in checks(doc) if row["level"] == "stop"] if numbered and not in_onec else []
    matches = "Înregistrările și antetul se potrivesc." if sale else "Înregistrările din 1C se potrivesc."
    onec_note = (
        (matches if "actual" in readback and not readback.get("problems") else
         "Trimisă; vezi fila „1C” pentru diferențe." if readback.get("problems") else f"În 1C cu numărul {item.code_1c}.") if in_onec
        else (item.message or "Refuzată de 1C.") if item and item.state == "error"
        else stops[0] if stops
        else "Verificată; pleacă la următoarea trimitere în 1C." if numbered
        else ""
    )
    onec = {"key": "onec", "title": "1C", "note": onec_note,
            "state": state(in_onec, numbered and posted, bool(item and item.state == "error") or bool(stops))}
    if not sale:
        return [
            {"key": "posted", "title": "Înregistrată", "state": state(posted, True), "note": doc.number if posted else "Încă ciornă."},
            {"key": "efactura", "title": "e-Factura primită", "state": state(numbered, posted),
             "note": f"{source.seria} {source.number}" if numbered else ("Leagă intrarea de e-Factura primită." if posted else "")},
            onec,
        ]
    sent = bool(source and source.state == "sent")
    return [
        {"key": "posted", "title": "Eliberată", "state": state(posted, True), "note": doc.number if posted else "Încă ciornă."},
        {"key": "efactura", "title": "e-Factura", "state": state(sent, posted, bool(source and source.state == "error")),
         "note": source.status_label if source else ("De trimis la e-Factura." if posted else "")},
        {"key": "number", "title": "Număr preluat", "state": state(numbered, sent),
         "note": f"{source.seria} {source.number}, din {doc.date:%d.%m.%Y}" if numbered
         else ("Așteaptă semnarea în portal." if sent else "")},
        onec,
    ]


def auto():
    """Trimiterea in 1C este pornita pe server: bifa de mana „Introdus în 1C” nu mai are rost."""
    return _server_on()
