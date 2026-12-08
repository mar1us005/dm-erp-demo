from decimal import Decimal

from django.db import transaction
from django.db.models import Count, Sum
from rest_framework import viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from catalog import tools
from catalog.models import Currency, Product, ProductGroup, Unit, VatRate, Warehouse
from core.exceptions import BusinessError
from stock.models import SerialNumber, StockMove, gross_cost

from .. import serializers as s
from ..access import can, can_view, needs
from .removal import remove, remove_group, with_1c_flag


def with_descendants(model, group_id):
    """Grupa aleasa si toate subgrupele ei."""
    children = {}
    for pk, parent in model.objects.values_list("id", "parent_id"):
        children.setdefault(parent, []).append(pk)
    found, pending = [], [int(group_id)]
    while pending:
        current = pending.pop()
        found.append(current)
        pending.extend(children.get(current, []))
    return found


def move_to_group(model, group_model, data):
    """Muta mai multe elemente deodata (tragere in arbore). Fiecare se salveaza, ca sa intre in jurnal."""
    ids = data.get("ids")
    if not isinstance(ids, list) or not ids:
        raise BusinessError("Alege ce muți.")
    group = group_model.objects.filter(pk=data["group"]).first() if data.get("group") else None
    if data.get("group") and group is None:
        raise BusinessError("Grupa nu mai există.")
    moved = 0
    with transaction.atomic():
        for item in model.objects.filter(pk__in=ids).exclude(group=group):
            item.group = group
            item.save(update_fields=["group"])
            moved += 1
    return Response({"moved": moved})


def sync_columns(rows):
    """Starea fata de 1C pe fiecare rand: ok, pending (de trimis), conflict (diferenta de rezolvat), error, excluded (doar DM)."""
    from catalog.services import excluded_product_ids
    from sync1c.models import ExchangeItem, SyncConflict

    excluded = excluded_product_ids()
    blocked = set(SyncConflict.objects.filter(resolved=False).exclude(product=None).values_list("product_id", flat=True))
    items = {
        item["object_id"]: item
        for item in ExchangeItem.objects.filter(kind="product").values("object_id", "state", "message", "code_1c")
    }
    for row in rows:
        item = items.get(row["id"])
        if row["id"] in excluded:
            row["sync"] = "excluded"
        elif row["id"] in blocked:
            row["sync"] = "conflict"
        elif item is None or item["state"] in (ExchangeItem.PENDING, ExchangeItem.SENT):
            row["sync"] = "pending"
        elif item["state"] == ExchangeItem.ERROR:
            row["sync"] = "error"
        else:
            row["sync"] = "ok"
        row["sync_message"] = item["message"] if item else ""
        row["code_1c"] = (item or {}).get("code_1c") or ""
    return rows


def onec_columns(rows, user):
    """Coloana 1C: cantitatea, costul unitar si valoarea cu TVA din contabilitate, la ultima sincronizare."""
    from sync1c.models import OneCBalance

    shows_cost = can_view(user, "products")
    balances = {b.code: b for b in OneCBalance.objects.all()}
    for row in rows:
        balance = balances.get(row.get("code_1c") or row["code"])
        row["onec_qty"] = f"{balance.qty:.3f}" if balance else None
        cost = None
        if balance and balance.qty > 0 and shows_cost:
            rate = Decimal(str(row.get("vat_rate") or 0))
            cost = f"{balance.amount / balance.qty * (1 + rate / 100):.2f}"
        row["onec_cost_vat"] = cost
        # Valoarea cu TVA a soldului din 1C: cantitatea x costul unitar.
        row["onec_value"] = f"{balance.amount * (1 + Decimal(str(row.get('vat_rate') or 0)) / 100):.2f}" if cost else None
    return rows


def stock_columns(rows, user):
    """Coloanele Stoc si Cost: cantitatea pe toate depozitele, costul mediu = valoare / cantitate."""
    shows_cost = can_view(user, "products")
    totals = {}
    for row in StockMove.objects.values("lot__product_id", "lot__warehouse__name").annotate(qty=Sum("qty"), value=gross_cost()):
        entry = totals.setdefault(row["lot__product_id"], {"qty": Decimal(0), "value": Decimal(0), "places": []})
        entry["qty"] += row["qty"]
        entry["value"] += row["value"]
        if row["qty"]:
            entry["places"].append({"warehouse": row["lot__warehouse__name"], "qty": f"{row['qty']:.3f}"})
    ranges = _serial_cost_ranges() if shows_cost else {}
    for row in rows:
        entry = totals.get(row["id"], {"qty": Decimal(0), "value": Decimal(0), "places": []})
        row["stock"] = f"{entry['qty']:.3f}"
        row["stock_by_warehouse"] = entry["places"]
        row["avg_cost"] = f"{entry['value'] / entry['qty']:.2f}" if shows_cost and entry["qty"] > 0 else None
        low, high = ranges.get(row["id"], (None, None))
        row["cost_min"] = f"{low:.2f}" if low is not None else None
        row["cost_max"] = f"{high:.2f}" if high is not None else None
    return rows


def _serial_cost_ranges():
    """La produsele cu serii fiecare bucata are costul ei: cel mai mic si cel mai mare cost (cu TVA) din stoc."""
    from django.db.models import DecimalField, ExpressionWrapper, F, Max, Min

    cent = Decimal("0.01")
    unit = ExpressionWrapper(
        F("lot__cost") * F("lot__vat_factor") / F("lot__qty"), output_field=DecimalField(max_digits=18, decimal_places=2)
    )
    rows = (
        SerialNumber.objects.filter(sold_line__isnull=True, lot__qty__gt=0).annotate(unit=unit)
        .values("product_id").annotate(low=Min("unit"), high=Max("unit"))
    )
    return {row["product_id"]: (Decimal(row["low"]).quantize(cent), Decimal(row["high"]).quantize(cent)) for row in rows}


class ProductGroupViewSet(viewsets.ModelViewSet):
    permission_classes = [needs("products", read="any")]
    queryset = ProductGroup.objects.annotate(count=Count("product"))
    serializer_class = s.ProductGroupSerializer

    def perform_destroy(self, group):
        if group.code_1c:
            raise BusinessError("Grupa există ca dosar în 1C și nu se poate șterge din DM. Mută produsele și las-o goală.")
        remove_group(group, Product.objects)

    @action(detail=False, methods=["get", "post"])
    def auto(self, request):
        """Asistentul de grupare: GET propune categoriile, POST le aplica pe cele alese."""
        from catalog import autogroup

        if request.method == "GET":
            return Response(autogroup.proposal())
        return Response(autogroup.apply(request.data.get("items") or [], request.data.get("folders") or []))


class ProductViewSet(viewsets.ModelViewSet):
    permission_classes = [needs("products", read="any")]
    serializer_class = s.ProductSerializer

    def get_queryset(self):
        group = self.request.query_params.get("group")
        products = with_1c_flag(Product.objects.all(), "product")
        # ids=1,2,3: doar produsele de pe un document (stocul si costul randurilor, fara toata lista).
        ids = [int(part) for part in (self.request.query_params.get("ids") or "").split(",") if part.strip().isdigit()]
        if ids:
            products = products.filter(id__in=ids[:500])
        return products.filter(group_id__in=with_descendants(ProductGroup, group)) if group else products

    def perform_destroy(self, product):
        remove(product, "product", "Produsul")

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        sync_columns(response.data)
        if request.query_params.get("stock") or request.query_params.get("onec"):
            stock_columns(response.data, request.user)
            tools.extra_columns(response.data, can_view(request.user, "products"))
        if request.query_params.get("onec"):
            onec_columns(response.data, request.user)
        return response

    def perform_create(self, serializer):
        from sync1c.services import queue_product

        queue_product(serializer.save())

    def perform_update(self, serializer):
        from sync1c.services import queue_product

        queue_product(serializer.save())

    @action(detail=False, methods=["post"])
    def move(self, request):
        return move_to_group(Product, ProductGroup, request.data)

    @action(detail=True, methods=["get"])
    def card(self, request, pk=None):
        user = request.user
        return Response(tools.card(self.get_object(), can_view(user, "products"), can_view(user, "treasury")))

    @action(detail=True, methods=["get"])
    def movement(self, request, pk=None):
        import datetime as dt

        params = request.query_params

        def day(value):
            try:
                return dt.date.fromisoformat(value) if value else None
            except ValueError:
                raise BusinessError("Data nu este validă.") from None

        return Response(tools.movement(
            self.get_object(), day(params.get("date_from")), day(params.get("date_to")),
            params.get("warehouse") or None, can_view(request.user, "products"),
        ))

    @action(detail=False, methods=["get"])
    def reorder(self, request):
        return Response(tools.reorder_rows(can_view(request.user, "products")))

    @action(detail=False, methods=["post"], url_path="reorder/receipt", permission_classes=[IsAuthenticated])
    def reorder_receipt(self, request):
        from partners.models import Partner

        from ..access import writable_documents

        if "receipt" not in writable_documents(request.user):
            raise PermissionDenied("Rolul tău nu poate crea intrări.")
        warehouse = Warehouse.objects.filter(pk=request.data.get("warehouse")).first() or Warehouse.objects.order_by("id").first()
        if warehouse is None:
            raise BusinessError("Nu există niciun depozit.")
        partner = Partner.objects.filter(pk=request.data.get("partner")).first()
        doc = tools.draft_receipt(partner, request.data.get("items") or [], warehouse, warehouse.company, request.user)
        return Response({"id": doc.id}, status=201)

    @action(detail=False, methods=["post"])
    def bulk(self, request):
        ids = [int(pk) for pk in request.data.get("ids") or []]
        return Response(tools.bulk_update(ids, request.data.get("changes") or {}))


class UnitViewSet(viewsets.ReadOnlyModelViewSet):
    """Listele vin din 1C la import; in aplicatie doar se aleg."""

    permission_classes = [needs("products", read="any")]
    queryset = Unit.objects.all()
    serializer_class = s.UnitSerializer


class VatRateViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [needs("products", read="any")]
    queryset = VatRate.objects.all()
    serializer_class = s.VatRateSerializer


class CurrencyViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [needs("products", read="any")]
    queryset = Currency.objects.all()
    serializer_class = s.CurrencySerializer


@api_view(["GET"])
@permission_classes([needs("products", read="write")])
def next_product_code(request):
    from catalog.services import next_code

    return Response({"code": next_code()})


class WarehouseViewSet(viewsets.ModelViewSet):
    # Depozitele le alege oricine in documente, dar le adauga, le schimba si le sterge doar administratorul.
    permission_classes = [needs("admin", read="any")]
    queryset = Warehouse.objects.all()
    serializer_class = s.WarehouseSerializer

    def perform_destroy(self, warehouse):
        from django.db.models import ProtectedError

        try:
            warehouse.delete()
        except ProtectedError:
            raise BusinessError(f"Depozitul {warehouse.name} are documente sau marfă; nu se poate șterge.") from None


def serial_status(item):
    if not item.sold_line_id:
        return "În stoc"
    return "Casat" if item.sold_line.document.doc_type == "inventory" else "Vândut"


@api_view(["GET"])
def line_accounts(request):
    """Conturile contabile pentru randurile de intrare: cel implicit de marfa si cele folosite pana acum."""
    from django.conf import settings

    from documents.models import DocumentLine

    used = DocumentLine.objects.exclude(account="").values_list("account", flat=True).distinct()
    return Response({"default": settings.ONEC_GOODS_ACCOUNT or "217.1", "used": sorted(set(used))})


@api_view(["GET", "PUT"])
def accounting_schemes(request):
    """Schemele contabile ale intrarilor (Marfă, Servicii…): conturile furnizorului, de debit si de TVA. Le schimba
    doar cine tine contabilitatea."""
    from documents import accounting

    if request.method == "PUT":
        # „Vede tot” (directorul) nu e de ajuns: schimba doar cine lucreaza cu banii.
        if not can(request.user, "treasury"):
            raise BusinessError("Schemele contabile le schimbă contabilul sau administratorul.")
        return Response(accounting.save_schemes(request.data))
    return Response(accounting.schemes())


@api_view(["GET", "PUT"])
def sale_schemes(request):
    """Schemele contabile ale vanzarilor: contul cumparatorului, al venitului, al costului, al marfii si al TVA."""
    from documents import accounting

    if request.method == "PUT":
        if not can(request.user, "treasury"):
            raise BusinessError("Schemele contabile le schimbă contabilul sau administratorul.")
        return Response(accounting.save_sale_schemes(request.data))
    return Response(accounting.sale_schemes())


def serial_shape(number):
    """Forma unei serii: literele devin A, cifrele 9, restul ramane. „SN12-AB” -> „AA99-AA”."""
    return "".join("9" if ch.isdigit() else "A" if ch.isalpha() else ch for ch in number)


@api_view(["POST"])
def serial_check(request):
    """Verificarea seriilor scrise pe un rand de intrare, inainte de inregistrare: care au mai fost in evidenta
    (la orice produs), care stau deja pe alta ciorna si ce forma au avut pana acum seriile acestui produs."""
    from collections import Counter

    from django.db.models.functions import Lower

    from core.serials import clean
    from documents.models import Document, LineSerial

    numbers = [number for number in (clean(n) for n in (request.data.get("numbers") or [])) if number][:2000]
    product_id = request.data.get("product")
    document_id = request.data.get("document")
    wanted = {n.lower() for n in numbers}
    known = (
        SerialNumber.objects.annotate(low=Lower("number")).filter(low__in=wanted)
        .select_related("product", "origin_lot__document", "sold_line__document")
    )
    existing = [
        {
            "number": item.number, "product": item.product_id, "product_name": item.product.name,
            "same_product": str(item.product_id) == str(product_id), "status": serial_status(item),
            "receipt": item.origin_lot.document.number, "sale": item.sold_line.document.number if item.sold_line_id else "",
        }
        for item in known[:200]
    ]
    drafts = LineSerial.objects.annotate(low=Lower("number")).filter(low__in=wanted, line__document__status=Document.DRAFT)
    if document_id:
        drafts = drafts.exclude(line__document_id=document_id)
    pending = [
        {"number": item.number, "document": item.line.document_id, "doc_type": item.line.document.doc_type,
         "product_name": item.line.product.name}
        for item in drafts.select_related("line__document", "line__product")[:200]
    ]
    shapes = Counter()
    if product_id:
        for number in SerialNumber.objects.filter(product_id=product_id).order_by("-id").values_list("number", flat=True)[:300]:
            shapes[serial_shape(number)] += 1
    return Response({
        "existing": existing, "pending": pending,
        "shapes": [{"shape": shape, "count": count} for shape, count in shapes.most_common(3)],
    })


@api_view(["GET"])
def serial_search(request):
    serials = SerialNumber.objects.select_related(
        "product", "lot__warehouse", "origin_lot__document", "sold_line__document"
    ).filter(number__icontains=request.query_params.get("q", ""))
    return Response(
        [
            {
                "number": item.number,
                "product": item.product_id,
                "product_name": item.product.name,
                "warehouse_name": item.lot.warehouse.name,
                "status": serial_status(item),
                "receipt": item.origin_lot.document.number,
                "sale": item.sold_line.document.number if item.sold_line_id else "",
            }
            for item in serials[:100]
        ]
    )


@api_view(["GET"])
def stock_report(request):
    params = request.query_params
    shows_cost = can_view(request.user, "products")
    moves = StockMove.objects.all()
    if params.get("at"):
        moves = moves.filter(date__lte=params["at"])
    if params.get("warehouse"):
        moves = moves.filter(lot__warehouse_id=params["warehouse"])
    if params.get("group"):
        moves = moves.filter(lot__product__group_id__in=with_descendants(ProductGroup, params["group"]))
    rows = (
        moves.values("lot__product_id", "lot__product__name", "lot__product__code", "lot__warehouse__name")
        .annotate(qty=Sum("qty"), value=gross_cost())
        .order_by("lot__product__name", "lot__warehouse__name")
    )
    return Response(
        [
            {
                "product": row["lot__product_id"],
                "product_code": row["lot__product__code"],
                "product_name": row["lot__product__name"],
                "warehouse_name": row["lot__warehouse__name"],
                "qty": f"{Decimal(row['qty']):.3f}",
                "value": f"{Decimal(row['value']):.2f}" if shows_cost else None,
            }
            for row in rows
            if row["qty"] != 0
        ]
    )
