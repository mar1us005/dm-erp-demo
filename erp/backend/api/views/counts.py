"""Numaratoarea de inventar pe scaner. Cine poate scana numara; numaratoarea o porneste administratorul sau operatorul,
iar inchiderea si soldul initial raman ale administratorului."""
import base64

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from catalog.models import Product, Warehouse
from core.exceptions import BusinessError
from core.models import Company
from core.serials import clean
from inventory import counting
from inventory.models import CountNote, CountSession

from .. import serializers as s
from ..access import can, role_code
from .warehouse import CanScan

PRICE_FIELDS = ("sale_price", "vat", "vat_rate", "currency", "min_stock", "sync_1c", "disabled")
# Ce poate schimba la un produs care exista deja cine nu lucreaza cu nomenclatorul (depozitarul, de pe scaner).
SCANNER_FIELDS = ("barcode",)


def _session(pk):
    return get_object_or_404(CountSession.objects.select_related("warehouse", "created_by"), pk=pk)


def _admin(request, what):
    if role_code(request.user) != "admin":
        raise BusinessError(f"{what} o face doar administratorul.")


@api_view(["GET", "POST"])
@permission_classes([CanScan])
def sessions(request):
    if request.method == "POST":
        if role_code(request.user) not in ("admin", "operator"):
            raise BusinessError("Numărătoarea o pornește administratorul sau operatorul.")
        warehouse = get_object_or_404(Warehouse, pk=request.data.get("warehouse"))
        company = warehouse.company if getattr(warehouse, "company_id", None) else Company.objects.order_by("id").first()
        session = counting.start(company, warehouse, request.data.get("title"), request.user)
        counting.record(session, request.user, "Inventariere pornită")
        return Response(counting.summary(_session(session.pk)), status=201)
    rows = CountSession.objects.select_related("warehouse", "created_by")[:100]
    return Response([counting.summary(session) for session in rows])


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([CanScan])
def session(request, pk):
    item = _session(pk)
    if request.method == "DELETE":
        _admin(request, "Ștergerea inventarierii")
        counting.delete(item)
        return Response(status=204)
    if request.method == "PATCH":
        _admin(request, "Modificarea inventarierii")
        warehouse = get_object_or_404(Warehouse, pk=request.data["warehouse"]) if request.data.get("warehouse") else None
        item = counting.edit(item, request.data.get("title"), warehouse)
        counting.record(item, request.user, f"Inventariere modificată: {item.title}, {item.warehouse.name}")
    return Response({**counting.summary(item), "stamp": counting.stamp(item), "counted": counting.counted_rows(item)})


@api_view(["GET"])
@permission_classes([CanScan])
def stamp(request, pk):
    """Ieftin de intrebat la cateva secunde: se schimba doar cand s-a schimbat ceva in numaratoare."""
    return Response({"stamp": counting.stamp(_session(pk))})


@api_view(["GET"])
@permission_classes([CanScan])
def browse(request, pk):
    group = request.query_params.get("group") or None
    if group is not None and not group.isdigit():
        raise BusinessError("Grupa nu este validă.")
    return Response(counting.browse(_session(pk), int(group) if group else None))


@api_view(["GET"])
@permission_classes([CanScan])
def products(request, pk):
    return Response(counting.search_products(_session(pk), request.query_params.get("q", "")))


@api_view(["GET", "POST"])
@permission_classes([CanScan])
def product(request, pk, product_id):
    """GET: ce s-a numarat la produs. POST: o actiune pe produs (scan, remove, clear, quantity, finish, reopen, drop, note).
    Fiecare actiune reusita intra in jurnalul numaratorii."""
    session_row, item = _session(pk), get_object_or_404(Product, pk=product_id)
    if request.method == "POST":
        data, action = request.data, request.data.get("action")
        number = clean(data.get("number"))
        if action == "scan":
            elsewhere = counting.locate(session_row, item, data.get("number"))
            if elsewhere:
                return Response({**counting.product_detail(session_row, item), **elsewhere})
            try:
                counting.scan(session_row, item, data.get("number"), request.user, force=bool(data.get("force")))
            except counting.OddSerial as odd:
                return Response({**counting.product_detail(session_row, item), "odd": odd.hint})
            text = f"Serie scanată: {number}"
        elif action == "remove":
            counting.remove_serial(session_row, item, data.get("number"))
            text = f"Serie ștearsă: {number}"
        elif action == "clear":
            before = counting.product_detail(session_row, item)["serials"]
            counting.clear(session_row, item)
            text = f"Toate seriile șterse ({len(before)})"
        elif action == "quantity":
            row = counting.set_quantity(session_row, item, data.get("qty"))
            text = f"Cantitate: {counting.product_row(row)['qty']}"
        elif action == "finish":
            counting.finish(session_row, item, request.user)
            text = "Produs finalizat"
        elif action == "reopen":
            counting.reopen_product(session_row, item)
            text = "Produs redeschis"
        elif action == "drop":
            text = counting.dropped_text(session_row, item)
            counting.remove_product(session_row, item)
        elif action == "note":
            note = counting.add_note(
                session_row, item, data.get("text"), data.get("serial"), data.get("photo"), data.get("photo_type"), request.user,
            )
            kind = "Comentariu cu poză" if note.photo_type and note.text else "Poză" if note.photo_type else "Comentariu"
            text = f"{kind}: {note.text}" if note.text else kind
            if note.serial:
                text += f" (la {note.serial})"
        elif action == "remove-note":
            counting.remove_note(session_row, data.get("note"))
            text = "Comentariu sau poză ștearsă"
        else:
            raise BusinessError("Acțiune necunoscută.")
        counting.record(session_row, request.user, text, item)
    return Response(counting.product_detail(session_row, item))


@api_view(["GET"])
@permission_classes([CanScan])
def photo(request, pk, note_id):
    note = get_object_or_404(CountNote, pk=note_id, item__session_id=pk)
    if note.photo is None:
        raise BusinessError("Comentariul nu are fotografie.")
    if request.query_params.get("inline"):
        return Response({"type": note.photo_type, "data": base64.b64encode(bytes(note.photo)).decode("ascii")})
    return HttpResponse(bytes(note.photo), content_type=note.photo_type)


@api_view(["POST"])
@permission_classes([CanScan])
def close(request, pk):
    _admin(request, "Închiderea numărătorii")
    item = counting.close(_session(pk))
    counting.record(item, request.user, "Numărătoare închisă")
    return Response(counting.summary(item))


@api_view(["GET"])
@permission_classes([CanScan])
def log(request, pk):
    """Jurnalul numaratorii, cele mai noi operatiuni primele. Il vede doar administratorul."""
    _admin(request, "Jurnalul inventarierii")
    return Response(counting.journal(_session(pk)))


@api_view(["POST"])
@permission_classes([CanScan])
def reopen(request, pk):
    _admin(request, "Redeschiderea numărătorii")
    item = counting.reopen(_session(pk))
    counting.record(item, request.user, "Numărătoare redeschisă")
    return Response(counting.summary(item))


@api_view(["POST"])
@permission_classes([CanScan])
def make_document(request, pk):
    _admin(request, "Soldul inițial")
    item = _session(pk)
    doc = counting.make_document(item, request.user)
    counting.record(item, request.user, "Sold inițial creat")
    return Response({"document": doc.id, "doc_type": doc.doc_type}, status=201)


@api_view(["POST"])
@permission_classes([CanScan])
def save_product(request, product_id=None):
    """Produs nou sau modificat direct din numaratoare. Cine nu lucreaza cu nomenclatorul (depozitarul) adauga un produs
    gasit pe raft, fara pret si TVA, iar la un produs care exista deja schimba doar codul de bare."""
    from sync1c.services import queue_product

    instance = get_object_or_404(Product, pk=product_id) if product_id else None
    data = request.data
    if not can(request.user, "products"):
        # Depozitarul descrie produsul; pretul, TVA si regulile lui de evidenta raman la operator si administrator.
        data = {name: value for name, value in data.items() if name not in PRICE_FIELDS and (instance is None or name in SCANNER_FIELDS)}
    serializer = s.ProductSerializer(instance, data=data, partial=instance is not None, context={"request": request})
    serializer.is_valid(raise_exception=True)
    saved = serializer.save()
    queue_product(saved)
    return Response(s.ProductSerializer(saved, context={"request": request}).data, status=200 if instance else 201)


@api_view(["GET"])
@permission_classes([CanScan])
def product_data(request, product_id):
    """Fisa produsului pentru modificare, cu toate campurile."""
    data = dict(s.ProductSerializer(get_object_or_404(Product, pk=product_id), context={"request": request}).data)
    # Formularul de pe scaner spune din capul locului ce se poate schimba.
    data["barcode_only"] = not can(request.user, "products")
    return Response(data)
