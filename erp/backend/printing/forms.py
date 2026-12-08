"""Oferta comerciala si contul de plata pe formele firmei: structura formelor din Excel folosite pana acum,
in stilul „linia rosie” (o linie rosie langa datele firmei, data, valabilitate si totaluri; circuit discret in colturi).
Doar in romana (contul are si textele in rusa, ca forma veche); celelalte limbi raman pe forma generala."""
from decimal import Decimal

from django.template.loader import render_to_string

from documents.services import line_sums
from partners.models import Bank

from .words import amount_in_words

FORMS = ("offer", "proforma")
MONTHS = ["ianuarie", "februarie", "martie", "aprilie", "mai", "iunie", "iulie", "august", "septembrie",
          "octombrie", "noiembrie", "decembrie"]
DAYS_RO = ["", "O", "DOUĂ", "TREI", "PATRU", "CINCI", "ȘASE", "ȘAPTE", "OPT", "NOUĂ", "ZECE"]
DAYS_RU = ["", "ОДНОГО", "ДВУХ", "ТРЕХ", "ЧЕТЫРЕХ", "ПЯТИ", "ШЕСТИ", "СЕМИ", "ВОСЬМИ", "ДЕВЯТИ", "ДЕСЯТИ"]
CENT = Decimal("0.01")


def uses_form(doc, lang, form=""):
    """Oferta si contul au o singura forma (contul e deja in romana si rusa), oricare ar fi limba aleasa."""
    return not form and doc.doc_type in FORMS


def _money(value):
    text = f"{Decimal(value).quantize(CENT):,.2f}"
    return text.replace(",", " ").replace(".", ",").replace(" ", ".")


def _bic(iban):
    """Codul bancii (MFO/BIC) dupa IBAN-ul moldovenesc: literele 5-6 sunt inceputul codului bancii."""
    iban = (iban or "").replace(" ", "").upper()
    if not iban.startswith("MD") or len(iban) < 6:
        return ""
    bank = Bank.objects.filter(bic__istartswith=iban[4:6]).exclude(bic="").order_by("id").first()
    return bank.bic if bank else ""


def _payer(partner):
    if partner is None:
        return {}
    account = partner.accounts.select_related("bank").order_by("-main", "id").first()
    iban = account.account if account else partner.iban
    bic = account.bank.bic if account and account.bank and account.bank.bic else _bic(iban)
    return {"name": partner.name, "fiscal": partner.fiscal_code, "iban": iban, "bic": bic, "address": partner.address}


def _validity(doc):
    days = (doc.due_date - doc.date).days if doc.due_date and doc.due_date > doc.date else 3
    if days < len(DAYS_RO):
        ro = "O zi" if days == 1 else f"{DAYS_RO[days]} zile"
        ru = f"{DAYS_RU[days]} {'банковского дня' if days == 1 else 'банковских дней'}"
    else:
        ro, ru = f"{days} zile", f"{days} банковских дней"
    return ro, ru


def _rows(doc):
    rate = doc.rate if doc.currency != "MDL" and doc.rate else Decimal("1")
    rows, total, total_list, vat_total = [], Decimal("0"), Decimal("0"), Decimal("0")
    for index, line in enumerate(doc.lines.select_related("product").order_by("id"), start=1):
        net, vat, _discount = line_sums(line.qty, line.price, line.vat_rate, line.discount, rate)
        value = net + vat
        special = (value / line.qty) if line.qty else Decimal("0")
        if line.list_price:
            listed = line.list_price * rate
        elif line.discount:
            listed = line.price * rate
        elif line.product.sale_price and line.product.sale_price > special.quantize(CENT):
            listed = line.product.sale_price
        else:
            listed = special
        total += value
        total_list += listed * line.qty
        vat_total += vat
        rows.append({
            "index": index, "code": line.product.code, "name": line.product.name, "unit": line.product.unit or "buc",
            "qty": f"{line.qty.normalize():f}", "listed": _money(listed), "special": _money(special),
            "amount": _money(value), "differs": listed.quantize(CENT) != special.quantize(CENT),
        })
    return rows, total, total_list, vat_total


def render_form(doc, context):
    company = context["company"]
    account_bic = _bic(company.get("iban"))
    rows, total, total_list, vat_total = _rows(doc)
    validity_ro, validity_ru = _validity(doc)
    context.update(
        rows=rows,
        has_special=any(row["differs"] for row in rows),
        total=_money(total),
        total_list=_money(total_list),
        vat_total=_money(vat_total),
        words=amount_in_words(total, "ro"),
        words_short=f"{_money(total).split(',')[0]}-{_money(total).split(',')[1]}",
        long_date=f"{doc.date.day} {MONTHS[doc.date.month - 1]} {doc.date.year}",
        short_date=f"{doc.date:%d.%m.%y}",
        company_bic=account_bic,
        payer=_payer(doc.partner),
        validity_ro=validity_ro,
        validity_ru=validity_ru,
        office=company.get("postal") or "",
    )
    template = "printing/offer.html" if doc.doc_type == "offer" else "printing/proforma.html"
    return render_to_string(template, context)
