"""Grile de pret si fisa clientului (contacte, note, istoric)."""
from decimal import Decimal, InvalidOperation

from django.shortcuts import get_object_or_404
from rest_framework import serializers, viewsets
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from catalog.models import PriceList, Product, ProductPrice
from catalog.prices import grid_of
from core.exceptions import BusinessError
from documents.models import Document
from partners.models import Partner, PartnerContact, PartnerNote

from ..access import needs


class PriceListSerializer(serializers.ModelSerializer):
    partners = serializers.SerializerMethodField()

    class Meta:
        model = PriceList
        fields = ["id", "name", "discount", "is_default", "order", "partners"]
        read_only_fields = ["is_default"]

    def get_partners(self, grid):
        return Partner.objects.filter(price_list=grid).count()

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Scrie denumirea grilei.")
        return value

    def validate_discount(self, value):
        if not 0 <= value <= 100:
            raise serializers.ValidationError("Reducerea este între 0 și 100%.")
        return value


class PriceListViewSet(viewsets.ModelViewSet):
    permission_classes = [needs("products", read="any")]
    queryset = PriceList.objects.all()
    serializer_class = PriceListSerializer

    def perform_destroy(self, grid):
        if grid.is_default:
            raise BusinessError("Grila Retail nu se șterge.")
        grid.delete()


def _grid_payload(grid):
    if grid is None:
        return {"id": None, "name": "", "discount": "0", "is_default": True, "prices": {}}
    prices = {str(pid): f"{price:.2f}" for pid, price in grid.prices.values_list("product_id", "price")}
    return {"id": grid.id, "name": grid.name, "discount": f"{grid.discount}", "is_default": grid.is_default, "prices": prices}


@api_view(["GET"])
@permission_classes([needs("partners", read="any")])
def grid_for_partner(request):
    partner = Partner.objects.filter(pk=request.query_params.get("partner") or 0).first()
    return Response(_grid_payload(grid_of(partner)))


@api_view(["GET"])
@permission_classes([needs("products", read="any")])
def grid_prices(request, pk):
    return Response(_grid_payload(get_object_or_404(PriceList, pk=pk)))


@api_view(["POST"])
@permission_classes([needs("products")])
def set_price(request):
    """Retail = pretul produsului; celelalte grile = pret fixat sau gol (se calculeaza din reducere)."""
    product = get_object_or_404(Product, pk=request.data.get("product"))
    grid = get_object_or_404(PriceList, pk=request.data.get("price_list"))
    _set_price(product, grid, request.data.get("price"))
    return Response({"ok": True})


MAX_BULK = 5000


@api_view(["POST"])
@permission_classes([needs("products")])
def set_prices(request):
    """Mai multe preturi pe aceeasi grila, intr-o singura cerere: ori se salveaza toate, ori niciunul."""
    from django.db import transaction

    grid = get_object_or_404(PriceList, pk=request.data.get("price_list"))
    items = request.data.get("items")
    if not isinstance(items, list) or not items or len(items) > MAX_BULK:
        raise BusinessError(f"Trimite între 1 și {MAX_BULK} de prețuri.")
    if any(not isinstance(item, (list, tuple)) or len(item) != 2 for item in items):
        raise BusinessError("Fiecare rând are produsul și prețul lui.")
    products = Product.objects.in_bulk([item[0] for item in items])
    with transaction.atomic():
        for pk, raw in items:
            if pk not in products:
                raise BusinessError("Un produs din listă nu mai există.")
            _set_price(products[pk], grid, raw)
    return Response({"saved": len(items)})


def _set_price(product, grid, raw):
    try:
        price = None if raw in (None, "") else Decimal(str(raw))
    except InvalidOperation:
        raise BusinessError("Prețul nu este un număr.") from None
    if price is not None and (price < 0 or not price.is_finite()):
        raise BusinessError("Prețul nu poate fi negativ.")
    if grid.is_default:
        product.sale_price = price or Decimal("0")
        product.save(update_fields=["sale_price"])
    else:
        from accounts.audit import record

        from .lists import GRID_MODEL

        old = ProductPrice.objects.filter(price_list=grid, product=product).values_list("price", flat=True).first()
        if price is None:
            ProductPrice.objects.filter(price_list=grid, product=product).delete()
        else:
            ProductPrice.objects.update_or_create(price_list=grid, product=product, defaults={"price": price})
        shown = lambda value: "" if value is None else f"{value:.2f}"  # noqa: E731
        if shown(old) != shown(price):
            record("update", GRID_MODEL, product.pk, product.name, {grid.name: [shown(old) or "calculat", shown(price) or "calculat"]})


class ContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = PartnerContact
        fields = ["id", "name", "role", "phone", "email"]


class NoteSerializer(serializers.ModelSerializer):
    author = serializers.SerializerMethodField()

    class Meta:
        model = PartnerNote
        fields = ["id", "kind", "text", "author", "created_at"]

    def get_author(self, note):
        return (note.author.get_full_name() or note.author.username) if note.author else ""


@api_view(["GET", "POST"])
@permission_classes([needs("partners", read="view")])
def contacts(request, pk):
    partner = get_object_or_404(Partner, pk=pk)
    if request.method == "POST":
        serializer = ContactSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(partner=partner)
        return Response(serializer.data, status=201)
    return Response(ContactSerializer(partner.contacts.all(), many=True).data)


@api_view(["PATCH", "DELETE"])
@permission_classes([needs("partners")])
def contact_detail(request, pk, contact):
    item = get_object_or_404(PartnerContact, pk=contact, partner_id=pk)
    if request.method == "DELETE":
        item.delete()
        return Response(status=204)
    serializer = ContactSerializer(item, data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data)


@api_view(["GET", "POST"])
@permission_classes([needs("partners", read="view")])
def notes(request, pk):
    partner = get_object_or_404(Partner, pk=pk)
    if request.method == "POST":
        if not (request.data.get("text") or "").strip():
            raise BusinessError("Scrie nota.")
        serializer = NoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(partner=partner, author=request.user)
        return Response(serializer.data, status=201)
    return Response(NoteSerializer(partner.notes.select_related("author"), many=True).data)


@api_view(["GET"])
@permission_classes([needs("partners", read="view")])
def open_invoices(request, pk):
    """Facturile neplatite ale partenerului, pentru fereastra de incasare."""
    from partners.services import open_invoices as rows

    return Response(rows(get_object_or_404(Partner, pk=pk)))


@api_view(["GET"])
@permission_classes([needs("partners", read="view")])
def card(request, pk):
    """Fisa clientului: sold, limita, grila, contacte, note si ultimele documente."""
    from partners.services import summary
    from settlements.services import partner_balance

    partner = get_object_or_404(Partner, pk=pk)
    documents = Document.objects.filter(partner=partner).order_by("-date", "-id")[:100]
    grid = grid_of(partner)
    return Response({
        "id": partner.id,
        "name": partner.name,
        "fiscal_code": partner.fiscal_code,
        "phone": partner.phone,
        "email": partner.email,
        "address": partner.address,
        "balance": f"{partner_balance(partner):.2f}",
        "credit_limit": partner.credit_limit,
        **summary(partner),
        "price_list": grid.name if grid else "",
        "contacts": ContactSerializer(partner.contacts.all(), many=True).data,
        "notes": NoteSerializer(partner.notes.select_related("author")[:200], many=True).data,
        "documents": [
            {
                "id": d.id, "doc_type": d.doc_type, "number": d.number, "date": d.date,
                "total": f"{d.total:.2f}", "status": d.status, "paid": d.paid,
            }
            for d in documents
        ],
    })
