"""Regulile numaratorii pe scaner. Fiecare scanare se salveaza pe loc, deci numaratoarea se poate intrerupe oricand
si continua mai tarziu, de pe acelasi aparat sau de pe altul."""
import base64
import binascii
from datetime import date as Date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.db.models import Count, Max, Q
from django.utils import timezone

from accounts import context
from catalog.models import Product, ProductGroup
from catalog.tools import last_receipts
from core.exceptions import BusinessError
from core.fuzzy import rank
from core.serials import clean, same_style
from documents.models import Document, DocumentLine, LineSerial

from .models import CountEvent, CountNote, CountProduct, CountSerial, CountSession

MAX_PHOTO = 4 * 1024 * 1024
PHOTO_TYPES = ("image/jpeg", "image/png", "image/webp")
NOTE = "Sold inițial din numărătoare"


def start(company, warehouse, title, user=None):
    title = (title or "").strip()[:120] or f"Inventariere {timezone.localdate():%d.%m.%Y}"
    if warehouse.kind == "onec":
        raise BusinessError(f"{warehouse.name} e depozitul virtual 1C; alege un depozit real.")
    return CountSession.objects.create(company=company, warehouse=warehouse, title=title, created_by=user)


def _open(session):
    if session.status != CountSession.OPEN:
        raise BusinessError("Numărătoarea este închisă. Administratorul o poate redeschide.")


def _item(session, product, create=True):
    if create:
        return CountProduct.objects.get_or_create(session=session, product=product)[0]
    return CountProduct.objects.filter(session=session, product=product).first()


def _counting(session, product):
    """Produsul la care se lucreaza: un produs finalizat se redeschide intai, ca sa nu fie schimbat din greseala."""
    _open(session)
    item = _item(session, product)
    if item.status == CountProduct.DONE:
        raise BusinessError(f"{product.name} este finalizat. Redeschide-l ca să-l modifici.")
    return item


class OddSerial(BusinessError):
    """Seria nu seamana cu prima scanata la produs. Nu e o greseala sigura: ecranul intreaba si o poate adauga oricum."""

    def __init__(self, number, like):
        super().__init__(f"Seria {number} are altă formă decât {like}, prima scanată la acest produs.")
        self.hint = {"number": number, "like": like}


def scan(session, product, number, user=None, force=False):
    """Adauga o serie la produs. Aceeasi serie nu poate fi de doua ori in numaratoare, nici la alt produs.
    O serie cu alta forma decat prima scanata la produs e luata doar cu force (dupa ce omul a confirmat)."""
    number = clean(number)
    if not number or len(number) > 100:
        raise BusinessError("Seria nu este validă.")
    if not product.tracks_serials:
        raise BusinessError(f"{product.name} nu are evidență pe serii. Scrie cantitatea.")
    if number in {clean(value) for value in (product.code, product.barcode) if value}:
        raise BusinessError("Ai scanat codul produsului, nu o serie.")
    item = _counting(session, product)
    existing = CountSerial.objects.filter(session=session, key=number.lower()).select_related("item__product", "user").first()
    if existing:
        where = "la acest produs" if existing.item_id == item.id else f"la {existing.item.product.name}"
        raise BusinessError(f"Seria {existing.number} este deja scanată {where}.")
    first = item.serials.order_by("id").first()
    if first is not None and not force and not same_style(first.number, number):
        raise OddSerial(number, first.number)
    try:
        with transaction.atomic():
            CountSerial.objects.create(session=session, item=item, number=number, key=number.lower(), user=user)
    except IntegrityError:
        raise BusinessError(f"Seria {number} este deja scanată.") from None
    _recount(item)
    return item


def _recount(item):
    item.qty = item.serials.count()
    item.save(update_fields=["qty", "updated_at"])


def remove_serial(session, product, number):
    item = _counting(session, product)
    deleted, _ = item.serials.filter(key=clean(number).lower()).delete()
    if not deleted:
        raise BusinessError("Seria nu este în numărătoare.")
    _recount(item)
    return item


def clear(session, product):
    """Sterge toate seriile produsului, ca sa fie scanat din nou."""
    item = _counting(session, product)
    item.serials.all().delete()
    item.qty = 0
    item.save(update_fields=["qty", "updated_at"])
    return item


def set_quantity(session, product, value):
    if product.tracks_serials:
        raise BusinessError(f"{product.name} se numără pe serii: scanează-le.")
    try:
        qty = Decimal(str(value)).quantize(Decimal("0.001"))
    except (InvalidOperation, ValueError):
        raise BusinessError("Cantitatea nu este un număr.") from None
    if qty < 0 or qty > Decimal("999999999"):
        raise BusinessError("Cantitatea nu este validă.")
    item = _counting(session, product)
    item.qty = qty
    item.save(update_fields=["qty", "updated_at"])
    return item


def finish(session, product, user=None):
    _open(session)
    item = _item(session, product)
    item.status, item.done_by, item.done_at = CountProduct.DONE, user, timezone.now()
    item.save(update_fields=["status", "done_by", "done_at", "updated_at"])
    return item


def reopen_product(session, product):
    _open(session)
    item = _item(session, product)
    item.status, item.done_by, item.done_at = CountProduct.COUNTING, None, None
    item.save(update_fields=["status", "done_by", "done_at", "updated_at"])
    return item


def remove_product(session, product):
    """Scoate produsul din numaratoare, cu seriile, pozele si comentariile lui."""
    _open(session)
    CountProduct.objects.filter(session=session, product=product).delete()


def add_note(session, product, text="", serial="", photo="", photo_type="", user=None):
    _open(session)
    text = (text or "").strip()[:500]
    data = None
    if photo:
        if photo_type not in PHOTO_TYPES:
            raise BusinessError("Fotografia trebuie să fie JPEG, PNG sau WebP.")
        try:
            data = base64.b64decode(photo, validate=True)
        except (binascii.Error, ValueError):
            raise BusinessError("Fotografia nu a ajuns întreagă. Încearcă din nou.") from None
        if not data or len(data) > MAX_PHOTO:
            raise BusinessError("Fotografia este prea mare (cel mult 4 MB).")
    if not text and data is None:
        raise BusinessError("Scrie un comentariu sau adaugă o fotografie.")
    return CountNote.objects.create(
        item=_item(session, product), serial=clean(serial)[:100], text=text, photo=data,
        photo_type=photo_type if data else "", user=user,
    )


def remove_note(session, note_id):
    _open(session)
    CountNote.objects.filter(pk=note_id, item__session=session).delete()


def close(session):
    _open(session)
    session.status, session.closed_at = CountSession.CLOSED, timezone.now()
    session.save(update_fields=["status", "closed_at"])
    return session


def reopen(session):
    if session.document_id and Document.objects.filter(pk=session.document_id).exclude(status=Document.DRAFT).exists():
        raise BusinessError("Soldul inițial făcut din această numărătoare este deja înregistrat.")
    session.status, session.closed_at = CountSession.OPEN, None
    session.save(update_fields=["status", "closed_at"])
    return session


def summary(session):
    counted = session.products.aggregate(
        products=Count("id"), done=Count("id", filter=Q(status=CountProduct.DONE)),
    )
    return {
        "id": session.id, "title": session.title, "status": session.status, "warehouse": session.warehouse_id,
        "warehouse_name": session.warehouse.name, "created_at": session.created_at, "closed_at": session.closed_at,
        "created_by": _name(session.created_by), "products": counted["products"], "done": counted["done"],
        "serials": session.serials.count(), "document": session.document_id,
    }


def _name(user):
    return (user.get_full_name() or user.username) if user else ""


def _qty(item):
    return f"{item.qty.normalize():f}" if item is not None and item.qty else "0"


def _row(product, item=None):
    """Un produs intr-o lista a numaratorii; starea e goala cat timp nu a fost numarat."""
    return {
        "product": product.id, "code": product.code, "name": product.name, "unit": product.unit,
        "tracks_serials": product.tracks_serials, "status": item.status if item is not None else "", "qty": _qty(item),
    }


def product_row(item):
    return {**_row(item.product, item), "done_by": _name(item.done_by), "done_at": item.done_at}


def counted_rows(session, limit=500):
    """Produsele numarate, cu cine a scanat ultimul si cate comentarii sau poze au: fila „Scanate”."""
    items = list(session.products.select_related("product", "done_by").annotate(note_count=Count("notes"))[:limit])
    last = {}
    for serial in CountSerial.objects.filter(session=session, user__isnull=False).select_related("user").order_by("id"):
        last[serial.item_id] = serial.user
    return [
        {**product_row(item), "by": _name(item.done_by or last.get(item.id)), "at": item.updated_at, "notes": item.note_count}
        for item in items
    ]


def stamp(session):
    """Se schimba la orice modificare a numaratorii. Ecranele il intreaba des si reincarca doar cand difera."""
    products = session.products.aggregate(n=Count("id"), last=Max("updated_at"))
    serials = session.serials.aggregate(n=Count("id"), last=Max("id"))
    notes = CountNote.objects.filter(item__session=session).aggregate(n=Count("id"), last=Max("id"))
    moment = products["last"].timestamp() if products["last"] else 0
    counts = (products["n"], moment, serials["n"], serials["last"] or 0, notes["n"], notes["last"] or 0)
    parts = (session.status, session.document_id or 0, *counts)
    return ".".join(str(part) for part in parts)


def browse(session, group_id=None, limit=500):
    """Nomenclatorul pe grupe: calea pana la grupa, subgrupele (cu cate produse au si cate sunt numarate) si produsele ei."""
    groups = {g["id"]: g for g in ProductGroup.objects.values("id", "name", "parent_id")}
    if group_id is not None and group_id not in groups:
        raise BusinessError("Grupa nu mai există.")
    children = {}
    for group in groups.values():
        children.setdefault(group["parent_id"], []).append(group)
    active = Product.objects.filter(disabled=False)
    total = dict(active.values_list("group_id").annotate(n=Count("id")))
    counted = dict(
        CountProduct.objects.filter(session=session, product__disabled=False).values_list("product__group_id").annotate(n=Count("id"))
    )

    def subtree(group, numbers):
        return numbers.get(group["id"], 0) + sum(subtree(child, numbers) for child in children.get(group["id"], []))

    path, step = [], groups.get(group_id)
    while step is not None and len(path) < 50:
        path.insert(0, {"id": step["id"], "name": step["name"]})
        step = groups.get(step["parent_id"])
    products = list(active.filter(group_id=group_id).order_by("name")[:limit])
    items = {item.product_id: item for item in CountProduct.objects.filter(session=session, product__in=products)}
    return {
        "group": group_id, "path": path,
        "groups": [
            {"id": g["id"], "name": g["name"], "products": subtree(g, total), "counted": subtree(g, counted)}
            for g in sorted(children.get(group_id, []), key=lambda g: g["name"].lower())
        ],
        "products": [_row(product, items.get(product.id)) for product in products],
    }


def locate(session, product, number):
    """Unde duce un cod scanat la produsul deschis, daca nu e o serie noua a lui: codul altui produs inseamna „treci la
    el”, iar o serie scanata deja la alt produs spune unde este. None = se scaneaza ca de obicei."""
    number = (number or "").strip()
    if not number:
        return None
    other = Product.objects.filter(Q(barcode__iexact=number) | Q(code__iexact=number), disabled=False).exclude(pk=product.pk).first()
    if other is not None:
        return {"switch": other.id}
    serial = (
        CountSerial.objects.filter(session=session, key=clean(number).lower()).exclude(item__product=product)
        .select_related("item__product").first()
    )
    if serial is not None:
        return {"found": {"product": serial.item.product_id, "name": serial.item.product.name, "number": serial.number}}
    return None


def record(session, user, text, product=None):
    """Un rand in jurnalul numaratorii."""
    label = f"{product.code} · {product.name}"[:250] if product is not None else ""
    return CountEvent.objects.create(session=session, user=user, product=label, text=text[:600], device=context.device()[:60])


def journal(session, limit=2000):
    return [
        {"id": event.id, "at": event.created_at, "by": _name(event.user), "product": event.product, "text": event.text,
         "device": event.device}
        for event in session.events.select_related("user")[:limit]
    ]


def dropped_text(session, product):
    """Ce se pierde cand produsul e scos din numaratoare, pentru jurnal."""
    item = _item(session, product, create=False)
    if item is None:
        return "Scanare anulată"
    serials = item.serials.count()
    if serials:
        return f"Scanare anulată ({serials} {'serie' if serials == 1 else 'serii'})"
    return f"Scanare anulată (cantitate {_qty(item)})" if item.qty else "Scanare anulată"


def edit(session, title=None, warehouse=None):
    """Administratorul schimba denumirea sau depozitul. Depozitul nu se mai schimba dupa ce s-a facut soldul initial."""
    fields = []
    if title is not None:
        title = str(title).strip()[:120]
        if not title:
            raise BusinessError("Scrie denumirea inventarierii.")
        session.title = title
        fields.append("title")
    if warehouse is not None and warehouse.id != session.warehouse_id:
        if warehouse.kind == "onec":
            raise BusinessError(f"{warehouse.name} e depozitul virtual 1C; alege un depozit real.")
        if session.document_id and Document.objects.filter(pk=session.document_id).exists():
            raise BusinessError("Soldul inițial a fost deja creat pe depozitul vechi. Șterge-l întâi din jurnalul de documente.")
        session.warehouse = warehouse
        fields.append("warehouse")
    if fields:
        session.save(update_fields=fields)
    return session


def delete(session):
    """Sterge numaratoarea cu tot ce s-a scanat. Dupa ce soldul initial e inregistrat, ramane ca dovada."""
    if session.document_id and Document.objects.filter(pk=session.document_id).exclude(status=Document.DRAFT).exists():
        raise BusinessError("Soldul inițial făcut din această numărătoare este înregistrat; inventarierea nu se mai șterge.")
    session.delete()


def product_detail(session, product):
    """Tot ce s-a numarat la un produs: seriile, cantitatea, comentariile si fotografiile."""
    item = _item(session, product, create=False)
    base = {
        "product": product.id, "code": product.code, "name": product.name, "unit": product.unit, "barcode": product.barcode,
        "tracks_serials": product.tracks_serials, "status": CountProduct.COUNTING, "qty": "0", "serials": [], "notes": [],
    }
    if item is None:
        return base
    return {
        **base, **product_row(item),
        "serials": [{"number": s.number, "by": _name(s.user), "at": s.created_at} for s in item.serials.select_related("user")],
        "notes": [
            {"id": n.id, "serial": n.serial, "text": n.text, "photo": bool(n.photo_type), "by": _name(n.user), "at": n.created_at}
            for n in item.notes.select_related("user").defer("photo")
        ],
    }


def search_products(session, text, limit=40):
    """Produsele pentru alegere pe scaner: dupa cod, cod de bare sau cuvinte din denumire. Cele numarate au starea lor."""
    products = Product.objects.filter(disabled=False)
    words = (text or "").split()
    exact = products.filter(Q(barcode__iexact=text.strip()) | Q(code__iexact=text.strip())) if text and text.strip() else products.none()
    if exact.exists():
        rows = list(exact.order_by("name")[:limit])
    elif words:
        # Cu greseli iertate, ca in liste: cele mai potrivite primele.
        found = rank(products.order_by("name").values("id", "code", "name", "barcode"), text, ("code", "name", "barcode"))[:limit]
        by_id = Product.objects.in_bulk([row["id"] for row in found])
        rows = [by_id[row["id"]] for row in found]
    else:
        rows = list(products.order_by("name")[:limit])
    counted = {item.product_id: item for item in CountProduct.objects.filter(session=session, product__in=rows)}
    return [_row(product, counted.get(product.id)) for product in rows]


def _proposed_cost(product, last, balances):
    """Costul propus pe randul soldului initial, cu TVA: ultima intrare din DM, altfel costul din 1C."""
    line = last.get(product.id)
    if line is not None and line.price:
        return line.price
    balance = balances.get(product.code)
    if balance is not None and balance.qty:
        return (balance.amount / balance.qty * (100 + product.vat_rate) / 100).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    return Decimal("0")


@transaction.atomic
def make_document(session, user=None, day=None):
    """Soldul initial: o inventariere in ciorna cu produsele, cantitatile si seriile numarate. Ramane de verificat costul."""
    from sync1c.models import OneCBalance
    from sync1c.opening import _category

    if session.status != CountSession.CLOSED:
        raise BusinessError("Închide întâi numărătoarea.")
    if session.document_id and Document.objects.filter(pk=session.document_id).exists():
        raise BusinessError("Soldul inițial a fost deja creat din această numărătoare. Deschide-l din jurnal.")
    items = list(session.products.filter(qty__gt=0).select_related("product").prefetch_related("serials").order_by("product__name"))
    if not items:
        raise BusinessError("Numărătoarea nu are nimic numărat.")
    waiting = session.products.filter(status=CountProduct.COUNTING, qty__gt=0).select_related("product")[:3]
    unfinished = [item.product.name for item in waiting]
    if unfinished:
        raise BusinessError("Mai sunt produse nefinalizate: " + ", ".join(unfinished) + ".")
    last = last_receipts([item.product_id for item in items])
    balances = {b.code: b for b in OneCBalance.objects.filter(code__in=[item.product.code for item in items])}
    doc = Document.objects.create(
        company=session.company, doc_type="inventory", date=day or Date.today(), warehouse=session.warehouse,
        category=_category(), note=f"{NOTE}: {session.title}"[:500], seller=user,
    )
    for item in items:
        cost = _proposed_cost(item.product, last, balances)
        line = DocumentLine.objects.create(document=doc, product=item.product, qty=item.qty, price=cost)
        LineSerial.objects.bulk_create(LineSerial(line=line, number=serial.number) for serial in item.serials.all())
    session.document = doc
    session.save(update_fields=["document"])
    return doc
