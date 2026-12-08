"""Nomenclatoarele mici: codurile produselor la furnizori si istoricul preturilor."""
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from accounts.audit import record
from accounts.models import ChangeEntry
from catalog.models import Product
from core.exceptions import BusinessError
from efactura import matching
from efactura.models import SupplierProduct

from ..access import needs

PRICE_FIELD = "preț de vânzare"
GRID_MODEL = "Preț pe grilă"


def _supplier_row(link):
    return {
        "id": link.pk, "partner": link.partner_id, "partner_name": link.partner.name, "code": link.code, "name": link.name,
        "product": link.product_id, "product_code": link.product.code, "product_name": link.product.name,
        # Legatura invatata candva, dar articolul si produsul nu au niciun cuvant adevarat in comun: de verificat.
        "doubtful": not matching._link_fits(link, link.product.name),
    }


def _add_supplier_product(data):
    """Legatura facuta de mana: furnizorul, cum numeste el produsul si produsul din DM."""
    from partners.models import Partner

    partner = Partner.objects.filter(pk=data.get("partner") or 0).first()
    product = Product.objects.filter(pk=data.get("product") or 0).first()
    code, name = str(data.get("code") or "").strip()[:60], str(data.get("name") or "").strip()[:250]
    if partner is None:
        raise BusinessError("Alege furnizorul.")
    if product is None:
        raise BusinessError("Alege produsul din DM.")
    if not name:
        raise BusinessError("Scrie denumirea de la furnizor.")
    if SupplierProduct.objects.filter(partner=partner, code=code, name=name).exists():
        raise BusinessError("Legătura aceasta există deja.")
    link = SupplierProduct.objects.create(partner=partner, code=code, name=name, product=product)
    record("create", "Cod de furnizor", link.pk, f"{partner.name}: {code or name}", {"produs": ["", product.name]})
    return link


@api_view(["GET", "POST"])
@permission_classes([needs("products", read="view")])
def supplier_products(request):
    """Ce produs din DM corespunde fiecarui articol al furnizorului: invatat din facturile e-Factura primite sau adaugat de mana."""
    if request.method == "POST":
        return Response(_supplier_row(_add_supplier_product(request.data)), status=201)
    links = SupplierProduct.objects.select_related("partner", "product").order_by("partner__name", "name")
    if request.query_params.get("partner"):
        links = links.filter(partner_id=request.query_params["partner"])
    return Response([_supplier_row(link) for link in links[:5000]])


@api_view(["PATCH", "DELETE"])
@permission_classes([needs("products")])
def supplier_product(request, pk):
    link = get_object_or_404(SupplierProduct.objects.select_related("partner", "product"), pk=pk)
    title = f"{link.partner.name}: {link.code or link.name}"
    if request.method == "DELETE":
        record("delete", "Cod de furnizor", link.pk, title, {"produs": [link.product.name, ""]})
        link.delete()
        return Response(status=204)
    product = Product.objects.filter(pk=request.data.get("product")).first()
    if product is None:
        raise BusinessError("Alege produsul din DM.")
    if product.pk != link.product_id:
        record("update", "Cod de furnizor", link.pk, title, {"produs": [link.product.name, product.name]})
        link.product = product
        link.save(update_fields=["product"])
    return Response(_supplier_row(link))


@api_view(["GET"])
@permission_classes([needs("products", read="view")])
def price_history(request, pk):
    """Cine a schimbat pretul produsului si cand: pretul de vanzare si preturile fixate pe grile."""
    product = get_object_or_404(Product, pk=pk)
    entries = ChangeEntry.objects.filter(Q(model="Produs") | Q(model=GRID_MODEL), object_id=str(product.pk)).select_related("user")
    rows = []
    for entry in entries[:500]:
        for field, (before, after) in (entry.changes or {}).items():
            if entry.model == GRID_MODEL or field == PRICE_FIELD:
                rows.append({
                    "time": entry.created_at, "user": entry.user.username if entry.user else "",
                    "grid": "Retail" if field == PRICE_FIELD else field, "before": before, "after": after,
                })
    return Response({"product": product.name, "rows": rows[:200]})
