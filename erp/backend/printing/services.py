"""Motor unic de print. Un tip nou de document primeste doar un titlu."""
from collections import defaultdict
from decimal import Decimal

from django.template.loader import render_to_string

from cash.models import MoneyAccount
from core.exceptions import BusinessError
from documents.models import Document
from documents.registry import get_handler
from documents.services import line_sums, money
from efactura.models import EInvoice
from stock.models import StockMove, gross_cost

from .forms import render_form, uses_form
from .labels import LABELS, TITLES
from .words import amount_in_words

PARTNER_SELLS = ("receipt", "client_return")


def amount(value):
    text = f"{money(value):,.2f}"
    return text.replace(",", " ").replace(".", ",").replace(" ", ".")


def plain(value):
    return f"{Decimal(value).normalize():f}"


def _company_party(doc):
    company = doc.company
    if doc.money_account_id and doc.money_account.iban:
        account = doc.money_account
    elif company.print_account_id and company.print_account.iban:
        account = company.print_account
    else:
        account = MoneyAccount.objects.filter(company=company, kind="bank").exclude(iban="").first()
    phones = " · ".join(value for value in (company.phone, company.mobile) if value)
    return {
        "name": company.name,
        "fiscal": company.fiscal_code,
        "vat_code": company.vat_code,
        "address": company.address,
        "iban": account.iban if account else "",
        "bank": account.bank_name if account else "",
        "postal": company.postal_address if company.postal_address != company.address else "",
        "phone": phones,
        "email": company.email,
        "website": company.website,
        "director": company.director,
        "accountant": company.accountant,
        "logo": company.logo if company.logo.startswith("data:image/") else "",
        "footer": company.doc_footer,
        "is_company": True,
    }


def _partner_party(partner):
    if partner is None:
        return None
    return {
        "name": partner.name,
        "fiscal": partner.fiscal_code,
        "vat_code": partner.vat_code,
        "address": partner.address,
        "iban": partner.iban,
    }


def _goods(doc, context):
    rows = []
    vat_groups = defaultdict(Decimal)
    without_vat = vat_total = Decimal("0")
    lines = doc.lines.select_related("product").prefetch_related("line_serials")
    # Intrarea in valuta se tipareste in lei, la cursul documentului.
    rate = doc.rate if doc.currency != "MDL" and doc.rate else Decimal("1")
    for index, line in enumerate(lines, start=1):
        # Pretul e cu TVA inclus: suma randului il contine, iar TVA se scoate din ea.
        net, vat, _discount = line_sums(line.qty, line.price, line.vat_rate, line.discount, rate)
        value = net + vat
        without_vat += net
        vat_total += vat
        vat_groups[line.vat_rate] += vat
        book = line.book_qty if line.book_qty is not None else Decimal("0")
        difference_value = StockMove.objects.filter(line=line).aggregate(s=gross_cost())["s"] or Decimal("0")
        rows.append(
            {
                "book": plain(book),
                "difference": plain(line.qty - book) if line.qty != book else "0",
                "difference_value": amount(difference_value),
                "index": index,
                "code": line.product.code,
                "name": line.product.name,
                "unit": line.product.unit,
                "qty": plain(line.qty),
                # Cu reducere se tipareste pretul dupa reducere, ca pret x cantitate sa dea suma randului.
                "price": amount(value / line.qty if (line.discount or rate != 1) and line.qty else line.price),
                "amount": amount(value),
                "vat_rate": plain(line.vat_rate),
                "vat": amount(vat),
                "serials": ", ".join(line.serial_numbers),
            }
        )
    total = without_vat + vat_total
    context.update(
        rows=rows,
        vat_groups=[{"rate": plain(rate), "value": amount(value)} for rate, value in sorted(vat_groups.items())],
        without_vat=amount(without_vat),
        total=amount(total),
        words=amount_in_words(total, context["lang"]),
        shows_prices=doc.doc_type not in ("transfer", "inventory"),
        is_inventory=doc.doc_type == "inventory",
        difference_total=amount(doc.total),
    )
    return "printing/goods.html"


def _money(doc, context):
    context.update(
        total=amount(doc.total),
        words=amount_in_words(doc.total, context["lang"]),
        partner=_partner_party(doc.partner),
        is_order=doc.doc_type == "payment_order",
        is_income=doc.doc_type == "cash_in",
    )
    return "printing/money.html"


def add_months(day, months):
    import calendar

    year, month = divmod(day.month - 1 + months, 12)
    year, month = day.year + year, month + 1
    return day.replace(year=year, month=month, day=min(day.day, calendar.monthrange(year, month)[1]))


def _components(product, numbers):
    """Componentele calculatorului asamblat de noi: din documentul de asamblare care a creat seria lui."""
    from stock.models import SerialNumber

    assemblies = (
        SerialNumber.objects.filter(product=product, number__in=numbers, origin_lot__document__doc_type="assembly")
        .values_list("origin_lot__document_id", flat=True)
    )
    rows = []
    for document_id in sorted(set(assemblies)):
        lines = Document.objects.get(pk=document_id).lines.filter(role="consume").select_related("product")
        for part in lines.prefetch_related("line_serials"):
            if part.product.kind == "service":
                continue
            rows.append({
                "code": part.product.code, "name": part.product.name,
                "qty": plain(part.qty), "serials": ", ".join(part.serial_numbers),
            })
    return rows


def _warranty(doc, context):
    """Certificatul de garantie: fiecare produs vandut, cu seriile, lunile de garantie si componentele."""
    rows = []
    for line in doc.lines.select_related("product").prefetch_related("line_serials"):
        months = line.product.warranty_months
        rows.append({
            "components": _components(line.product, line.serial_numbers) if line.product.tracks_serials else [],
            "code": line.product.code,
            "name": line.product.name,
            "qty": plain(line.qty),
            "serials": ", ".join(line.serial_numbers),
            "months": months,
            "until": f"{add_months(doc.date, months):%d.%m.%Y}" if months else "",
        })
    context.update(rows=rows, title=TITLES[context["lang"]]["warranty"])
    return "printing/warranty.html"


LETTERHEAD = ("offer", "proforma", "reservation", "invoice")


RATE_WORD = {"ro": "Curs", "ru": "Курс", "en": "Rate"}


def _rate_line(doc, lang):
    """Cursul documentului in valuta si tipul lui („1 USD = 18,3175 lei, BNM”); gol la documentele in lei."""
    from insights import rate_types

    if not doc.currency or doc.currency == "MDL" or not doc.rate:
        return ""
    rate = f"{doc.rate.normalize():f}".replace(".", ",")
    kind = rate_types.name_of(doc.rate_type) if doc.rate_type else ""
    return f"{RATE_WORD.get(lang, 'Curs')}: 1 {doc.currency} = {rate} lei" + (f", {kind}" if kind else "")


def render_document(doc, lang="ro", form=""):
    if lang not in LABELS:
        raise BusinessError("Limbă necunoscută pentru tipărire.")
    if form == "warranty" and doc.doc_type != "invoice":
        raise BusinessError("Certificatul de garanție se tipărește din factură.")
    handler = get_handler(doc.doc_type)
    company = _company_party(doc)
    partner = _partner_party(doc.partner)
    partner_sells = doc.doc_type in PARTNER_SELLS
    context = {
        "doc": doc,
        "lang": lang,
        "t": LABELS[lang],
        "title": TITLES[lang].get(doc.doc_type, handler.title),
        "date": f"{doc.date:%d.%m.%Y}",
        "due_date": f"{doc.due_date:%d.%m.%Y}" if doc.due_date else "",
        "is_draft": doc.status == Document.DRAFT,
        "rate_line": _rate_line(doc, lang),
        "company": company,
        "seller": partner if partner_sells else company,
        "buyer": company if partner_sells else partner,
        # Antetul cu logo si contacte si textul de la subsol: pe oferte, conturi de plata, rezervari si facturi.
        "letterhead": doc.doc_type in LETTERHEAD,
    }
    if uses_form(doc, lang, form):
        return render_form(doc, context)
    context["einvoice"] = EInvoice.objects.filter(document=doc, state="sent").exclude(qr_image="").first()
    if form == "warranty":
        template = _warranty(doc, context)
    else:
        template = _goods(doc, context) if handler.uses_lines else _money(doc, context)
    return render_to_string(template, context)


def render_many(docs, lang="ro"):
    """Mai multe documente pe aceeasi foaie de tipar, fiecare de la o pagina noua. Stilurile fiecarui fel de document
    se pun o singura data; corpul fiecaruia sta in sectiunea lui."""
    import re

    styles, bodies = [], []
    for doc in docs:
        html = render_document(doc, lang)
        for style in re.findall(r"<style[^>]*>.*?</style>", html, flags=re.S):
            if style not in styles:
                styles.append(style)
        body = re.search(r"<body[^>]*>(.*)</body>", html, flags=re.S)
        bodies.append(f'<section class="dm-sheet">{body.group(1) if body else html}</section>')
    return (
        '<!doctype html><html lang="ro"><head><meta charset="utf-8">'
        f"<title>Documente ({len(bodies)})</title>{''.join(styles)}"
        "<style>.dm-sheet { break-after: page; position: relative; } .dm-sheet:last-child { break-after: auto; }</style>"
        f"</head><body>{''.join(bodies)}</body></html>"
    )
