from django.db.models import Max
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from accounts.audit import record
from catalog.models import Product
from core.exceptions import BusinessError
from insights import competitors, quote_prices
from insights.models import CompetitorOffer

from ..access import can, can_view, can_write_document, needs, role_of

SEES = needs("products", read="view")


@api_view(["GET"])
@permission_classes([SEES])
def summary(request):
    """Cel mai mic pret de la concurenti pentru fiecare produs urmarit, si site-urile urmarite."""
    sites = [{"code": code, "title": site["title"]} for code, site in competitors.SITES.items()]
    read_at = CompetitorOffer.objects.aggregate(last=Max("seen_at"))["last"]
    return Response({"sites": sites, "products": competitors.summary(), "running": competitors.running(), "read_at": read_at})


@api_view(["GET", "POST"])
@permission_classes([SEES])
def product(request, pk):
    """GET: paginile gasite pentru produs. POST: cauta acum, in listele de adrese deja citite."""
    item = get_object_or_404(Product, pk=pk)
    result = None
    if request.method == "POST":
        result = competitors.look_now(item)
        record("check", "Prețurile concurenților", item.pk, item.name, {"citite": ["", str(result["read"])]})
    return Response({"offers": competitors.offers_of(item), "result": result})


@api_view(["PATCH"])
@permission_classes([needs("products")])
def offer(request, pk):
    """Omul hotaraste: pagina e produsul nostru (confirmed) sau nu (refused). Hotararea ramane la citirile urmatoare."""
    found = get_object_or_404(CompetitorOffer, pk=pk)
    state = request.data.get("state")
    if state not in ("confirmed", "refused"):
        raise BusinessError("Alege: este produsul nostru sau nu este.")
    found.state = state
    found.save(update_fields=["state"])
    return Response({"id": found.id, "state": found.state})


@api_view(["GET", "PUT"])
@permission_classes([needs("partners", read="any")])
def quote(request):
    """GET ?products=1,2: pretul propus pe oferta pentru fiecare produs, din piata. PUT: regula (lei sub piata, adaosul
    minim, rotunjirea la 9), doar pentru cine stabileste preturile."""
    if request.method == "PUT":
        if not can(request.user, "products"):
            return Response({"detail": "Regula o schimbă cine stabilește prețurile."}, status=403)
        before = quote_prices.rule()
        now = quote_prices.save_rule(request.data)
        changes = {key: [str(before[key]), str(now[key])] for key in now if before[key] != now[key]}
        record("update", "Regula prețului pe ofertă", None, "", changes)
        return Response({"rule": now})
    if not (can_write_document(request.user, "offer") or can_write_document(request.user, "proforma")):
        return Response({"detail": "Rolul tău nu face oferte."}, status=403)
    ids = [int(part) for part in (request.query_params.get("products") or "").split(",") if part.strip().isdigit()][:500]
    prices, rule = quote_prices.suggest(ids), quote_prices.rule()
    if not can_view(request.user, "products"):
        # Cine nu vede costurile nu afla nici ca pretul a stat la cost + adaosul minim, nici adaosul: din ele s-ar socoti costul.
        for row in prices.values():
            row.pop("cost", None)
            row.pop("source", None)
        rule = {key: value for key, value in rule.items() if key != "min_markup"}
    # Ce a primit clientul: doar din felurile de documente pe care rolul le vede, si doar pentru cine vede partenerii.
    partner = request.query_params.get("partner") or ""
    kinds = [kind for kind in ("offer", "proforma", "invoice") if role_of(request.user).sees_all or can_write_document(request.user, kind)]
    last = quote_prices.last_prices(int(partner), ids, kinds) if partner.isdigit() and can_view(request.user, "partners") else {}
    return Response({"rule": rule, "prices": {str(pid): row for pid, row in prices.items()},
                     "last": {str(pid): row for pid, row in last.items()}})
