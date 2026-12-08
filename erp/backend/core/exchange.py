"""Export in Excel si import de produse si agenti dintr-un fisier Excel, cu previzualizare inainte de scriere."""
from decimal import Decimal, InvalidOperation
from io import BytesIO

from django.db import transaction
from django.db.models import Sum

from core.exceptions import BusinessError

MAX_ROWS = 5000
MAX_SIZE = 5 * 1024 * 1024
RISKY = ("=", "+", "-", "@", "\t", "\r")


def safe(value):
    """Un text care incepe cu = + - sau @ ar fi citit de Excel ca formula; apostroful il lasa text."""
    return f"'{value}" if isinstance(value, str) and value.startswith(RISKY) else value


def workbook(headers, rows, title="Date"):
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = title[:31]
    sheet.append(headers)
    for row in rows:
        sheet.append([safe(cell) for cell in row])
    for index, header in enumerate(headers, start=1):
        sheet.column_dimensions[sheet.cell(row=1, column=index).column_letter].width = max(12, min(48, len(str(header)) + 6))
    out = BytesIO()
    book.save(out)
    return out.getvalue()


# Export


def _yes(value):
    return "da" if value else "nu"


def _products(**_):
    from catalog.models import Product

    headers = ["Cod", "Denumire", "Cod de bare", "Unitate", "Grupă", "TVA %", "Preț de vânzare", "Evidență pe serii", "Scos din uz"]
    rows = [
        [p.code, p.name, p.barcode, p.unit, p.group.name if p.group else "", float(p.vat_rate), float(p.sale_price),
         _yes(p.tracks_serials), _yes(p.disabled)]
        for p in Product.objects.select_related("group").order_by("code")
    ]
    return headers, rows


def _partners(**_):
    from partners.models import Partner

    headers = ["Denumire", "Cod fiscal", "Cod TVA", "Adresă", "Oraș", "Telefon", "E-mail", "Grupă", "Blocat"]
    rows = [
        [p.name, p.fiscal_code, p.vat_code, p.address, p.city, p.phone, p.email, p.group.name if p.group else "", _yes(p.blocked)]
        for p in Partner.objects.select_related("group").order_by("name")
    ]
    return headers, rows


def _documents(company=None, date_from="", date_to="", doc_types=None, **_):
    from documents.models import Document
    from documents.registry import get_handler

    docs = Document.objects.select_related("partner", "warehouse").order_by("date", "id")
    if company is not None:
        docs = docs.filter(company=company)
    if date_from:
        docs = docs.filter(date__gte=date_from)
    if date_to:
        docs = docs.filter(date__lte=date_to)
    if doc_types is not None:
        docs = docs.filter(doc_type__in=doc_types)
    states = dict(Document.STATUSES)
    headers = ["Tip", "Număr", "Data", "Partener", "Depozit", "Total", "TVA", "Valută", "Stare", "Notă"]
    rows = [
        [get_handler(d.doc_type).title, d.number, d.date.isoformat(), d.partner.name if d.partner else "",
         d.warehouse.name if d.warehouse else "", float(d.total), float(d.vat_total), d.currency, states.get(d.status, d.status), d.note]
        for d in docs[:20000]
    ]
    return headers, rows


def _stock(**_):
    from stock.models import StockMove

    lines = (
        StockMove.objects.values("lot__product__code", "lot__product__name", "lot__warehouse__name")
        .annotate(qty=Sum("qty")).order_by("lot__product__name", "lot__warehouse__name")
    )
    headers = ["Cod", "Denumire", "Depozit", "Cantitate"]
    rows = [[r["lot__product__code"], r["lot__product__name"], r["lot__warehouse__name"], float(r["qty"])] for r in lines if r["qty"]]
    return headers, rows


def _prices(**_):
    """Pretul fiecarui produs pe fiecare grila: cel implicit al produsului, apoi cele fixate. Gol = se calculeaza din reducere."""
    from catalog.models import PriceList, Product, ProductPrice

    grids = list(PriceList.objects.all())
    fixed = {(price.product_id, price.price_list_id): price.price for price in ProductPrice.objects.all()}
    headers = ["Cod", "Denumire", *[grid.name for grid in grids]]
    rows = [
        [p.code, p.name, *[float(p.sale_price) if grid.is_default else (float(fixed[(p.pk, grid.pk)]) if (p.pk, grid.pk) in fixed else "")
                           for grid in grids]]
        for p in Product.objects.order_by("code")
    ]
    return headers, rows


def _serials(**_):
    from stock.models import SerialNumber

    def state(serial):
        if serial.sold_line_id:
            return "vândută"
        return "la furnizor, în garanție" if serial.rma_at else "în stoc"

    headers = ["Cod", "Denumire", "Serie", "Depozit", "Stare"]
    serials = SerialNumber.objects.select_related("product", "lot__warehouse").order_by("product__code", "number")
    rows = [[s.product.code, s.product.name, s.number, s.lot.warehouse.name, state(s)] for s in serials[:50000]]
    return headers, rows


# cod: (denumire, domeniul de care are nevoie rolul, ce citeste)
EXPORTS = {
    "products": ("Produse", "products", _products),
    "prices": ("Prețuri pe grile", "products", _prices),
    "serials": ("Serii", "products", _serials),
    "partners": ("Agenți", "partners", _partners),
    "documents": ("Documente", None, _documents),
    "stock": ("Stoc pe depozite", "products", _stock),
}


def export(kind, **filters):
    if kind not in EXPORTS:
        raise BusinessError("Alege ce exporți: produse, agenți, documente sau stoc.")
    title, _area, read = EXPORTS[kind]
    headers, rows = read(**filters)
    return workbook(headers, rows, title), title


# Import


def _text(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))  # Excel tine codurile numerice ca 1001.0
    return str(value).strip()


def _key(header):
    return " ".join(_text(header).lower().replace("ă", "a").replace("â", "a").replace("î", "i").replace("ș", "s").replace("ț", "t").split())


def read_sheet(upload):
    """Prima foaie a fisierului: [{antet normalizat: text}], fara randurile goale."""
    name = (upload.name or "").lower()
    if upload.size > MAX_SIZE:
        raise BusinessError("Fișierul este prea mare. Limita este 5 MB.")
    try:
        if name.endswith(".xlsx"):
            from openpyxl import load_workbook

            lines = [list(row) for row in load_workbook(upload, read_only=True, data_only=True).active.iter_rows(values_only=True)]
        elif name.endswith(".xls"):
            import xlrd

            sheet = xlrd.open_workbook(file_contents=upload.read()).sheet_by_index(0)
            lines = [sheet.row_values(index) for index in range(sheet.nrows)]
        else:
            raise BusinessError("Alege un fișier Excel (.xlsx sau .xls).")
    except BusinessError:
        raise
    except Exception:  # Un fisier stricat nu trebuie sa dea eroare de server.
        raise BusinessError("Fișierul nu a putut fi citit. Salvează-l din Excel ca .xlsx și încearcă din nou.") from None
    lines = [line for line in lines if any(_text(cell) for cell in line)]
    if len(lines) < 2:
        raise BusinessError("Fișierul nu are rânduri sub antet.")
    if len(lines) - 1 > MAX_ROWS:
        raise BusinessError(f"Fișierul are peste {MAX_ROWS} de rânduri. Împarte-l în mai multe fișiere.")
    headers = [_key(cell) for cell in lines[0]]
    return [{header: _text(cell) for header, cell in zip(headers, line, strict=False) if header} for line in lines[1:]]


def _number(value, label):
    try:
        return str(Decimal(value.replace(" ", "").replace(",", ".")))
    except InvalidOperation:
        raise BusinessError(f"„{value}” nu este un număr la {label}.") from None


def _bool(value):
    return value.strip().lower() in ("da", "1", "true", "x", "yes")


def _product_data(row):
    from catalog.models import ProductGroup

    data = {}
    texts = (("cod", "code"), ("denumire", "name"), ("denumire ru", "name_ru"), ("cod de bare", "barcode"), ("unitate", "unit"))
    for header, field in texts:
        if row.get(header):
            data[field] = row[header]
    if row.get("grupa"):
        group = ProductGroup.objects.filter(name__iexact=row["grupa"]).first()
        if group is None:
            raise BusinessError(f"Grupa „{row['grupa']}” nu există. Creeaz-o întâi în Produse.")
        data["group"] = group.pk
    for header in ("tva %", "tva"):
        if row.get(header):
            data["vat_rate"] = _number(row[header], "TVA")
    for header in ("pret de vanzare", "pret"):
        if row.get(header):
            data["sale_price"] = _number(row[header], "preț")
    for header in ("evidenta pe serii", "serii"):
        if row.get(header):
            data["tracks_serials"] = _bool(row[header])
    return data


def _partner_data(row):
    data = {}
    pairs = (("denumire", "name"), ("cod fiscal", "fiscal_code"), ("cod tva", "vat_code"), ("adresa", "address"), ("oras", "city"),
             ("telefon", "phone"), ("e-mail", "email"), ("email", "email"))
    for header, field in pairs:
        if row.get(header):
            data[field] = row[header]
    return data


def _find_product(data):
    from catalog.models import Product

    return Product.objects.filter(code=data["code"]).first() if data.get("code") else None


def _find_partner(data):
    from partners.models import Partner

    if data.get("fiscal_code"):
        found = Partner.objects.filter(fiscal_code=data["fiscal_code"]).first()
        if found:
            return found
    return Partner.objects.filter(name__iexact=data.get("name", "")).first() if data.get("name") else None


def _kinds():
    from api import serializers as s

    return {
        "products": ("Produse", _product_data, _find_product, s.ProductSerializer, "Denumire"),
        "partners": ("Agenți", _partner_data, _find_partner, s.PartnerSerializer, "Denumire"),
    }


def _errors(serializer):
    parts = []
    for field, messages in serializer.errors.items():
        label = serializer.fields[field].label if field in serializer.fields else field
        parts.append(f"{label}: {' '.join(str(m) for m in messages)}")
    return "; ".join(parts)


def _shown(value):
    if isinstance(value, bool):
        return _yes(value)
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    return "" if value is None else str(value)


def _price_plan(rows):
    """Preturile pe grile: produsul se gaseste dupa cod, coloanele sunt numele grilelor. O celula goala nu schimba nimic."""
    from catalog.models import PriceList, Product, ProductPrice

    grids = {_key(grid.name): grid for grid in PriceList.objects.all()}
    result = []
    for index, row in enumerate(rows, start=2):
        line = {"line": index, "name": row.get("denumire", ""), "status": "error", "message": "", "changes": {}, "data": None, "id": None}
        try:
            code = row.get("cod", "")
            product = Product.objects.filter(code=code).first() if code else None
            if product is None:
                raise BusinessError(f"Produsul cu codul „{code}” nu există." if code else "Rândul nu are cod de produs.")
            fixed = {price.price_list_id: price.price for price in ProductPrice.objects.filter(product=product)}
            changes, data = {}, {}
            for header, grid in grids.items():
                if not row.get(header):
                    continue
                price = Decimal(_number(row[header], grid.name))
                if price < 0:
                    raise BusinessError(f"Prețul nu poate fi negativ la {grid.name}.")
                before = product.sale_price if grid.is_default else fixed.get(grid.pk)
                if before is None or Decimal(before) != price:
                    changes[grid.name] = [_shown(Decimal(before)) if before is not None else "", _shown(price)]
                    data[grid.pk] = str(price)
            line.update(status="changed" if changes else "same", changes=changes, data=data, id=product.pk, name=product.name)
        except BusinessError as error:
            line["message"] = str(error)
        result.append(line)
    return result


def _apply_prices(lines):
    from accounts.audit import record
    from catalog.models import PriceList, Product, ProductPrice

    grids = {grid.pk: grid for grid in PriceList.objects.all()}
    for line in lines:
        if line["status"] != "changed":
            continue
        product = Product.objects.get(pk=line["id"])
        for grid_id, price in line["data"].items():
            if grids[grid_id].is_default:
                product.sale_price = Decimal(price)
                product.save(update_fields=["sale_price"])
            else:
                # Ca la schimbarea din ecranul Preturi: pretul pe grila ramane in jurnal, cu valoarea veche si cea noua.
                grid, new = grids[grid_id], Decimal(price)
                old = ProductPrice.objects.filter(price_list=grid, product=product).values_list("price", flat=True).first()
                ProductPrice.objects.update_or_create(price_list=grid, product=product, defaults={"price": new})
                before = "calculat" if old is None else f"{old:.2f}"
                record("update", "Preț pe grilă", product.pk, product.name, {grid.name: [before, f"{new:.2f}"]})


def plan(kind, rows, request=None):
    """Ce ar face importul, rand cu rand: new, changed, same sau error. Nu scrie nimic."""
    if kind == "prices":
        return _price_plan(rows)
    kinds = _kinds()
    if kind not in kinds:
        raise BusinessError("Se importă produse, agenți sau prețuri pe grile.")
    _title, build, find, serializer_class, _name = kinds[kind]
    context = {"request": request} if request is not None else {}
    result = []
    for index, row in enumerate(rows, start=2):
        line = {"line": index, "name": row.get("denumire", ""), "status": "error", "message": "", "changes": {}, "data": None, "id": None}
        try:
            data = build(row)
            if not data.get("name") and not data.get("code"):
                raise BusinessError("Rândul nu are nici denumire, nici cod.")
            existing = find(data)
            if existing is None and not data.get("name"):
                raise BusinessError("Un rând nou are nevoie de denumire.")
            serializer = serializer_class(existing, data=data, partial=existing is not None, context=context)
            if not serializer.is_valid():
                raise BusinessError(_errors(serializer))
            if existing is None:
                line.update(status="new", data=data)
            else:
                changes = {}
                for field, value in serializer.validated_data.items():
                    before = getattr(existing, field)
                    if before != value:
                        changes[str(serializer.fields[field].label)] = [_shown(before), _shown(value)]
                line.update(status="changed" if changes else "same", changes=changes, data=data, id=existing.pk,
                            name=line["name"] or str(existing))
        except BusinessError as error:
            line["message"] = str(error)
        result.append(line)
    return result


def summary(lines):
    counts = {status: 0 for status in ("new", "changed", "same", "error")}
    for line in lines:
        counts[line["status"]] += 1
    return counts


def apply(kind, rows, request):
    """Scrie randurile noi si cele schimbate, toate sau niciunul. Cu erori in fisier nu se scrie nimic."""
    from accounts.audit import record

    lines = plan(kind, rows, request)
    counts = summary(lines)
    if counts["error"]:
        raise BusinessError(f"{counts['error']} rânduri au greșeli. Corectează fișierul și încarcă-l din nou.")
    if kind == "prices":
        with transaction.atomic():
            _apply_prices(lines)
            record("create", "Import din fișier", "", "Prețuri pe grile", {"rânduri schimbate": ["", str(counts["changed"])]})
        return counts
    title, _build, find, serializer_class, _name = _kinds()[kind]
    saved = []
    with transaction.atomic():
        for line in lines:
            if line["status"] not in ("new", "changed"):
                continue
            existing = find(line["data"]) if line["id"] else None
            serializer = serializer_class(existing, data=line["data"], partial=existing is not None, context={"request": request})
            serializer.is_valid(raise_exception=True)
            saved.append(serializer.save())
        if kind == "products":
            from sync1c.services import queue_product

            for product in saved:
                queue_product(product)
        done = {"rânduri noi": ["", str(counts["new"])], "rânduri schimbate": ["", str(counts["changed"])]}
        record("create", "Import din fișier", "", title, done)
    return counts
