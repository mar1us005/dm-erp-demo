from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from sync1c import direct as sync1c_direct
from sync1c import services as sync1c
from sync1c.models import ExchangePackage

from ..access import needs
from .common import company_from


@api_view(["GET"])
@permission_classes([needs("sync1c")])
def sync1c_summary(request):
    company = company_from(request)
    return Response({**sync1c.summary(company), **sync1c_direct.status(company)})


@api_view(["POST"])
@permission_classes([needs("sync1c")])
def sync1c_job(request):
    job = sync1c_direct.request_job(company_from(request), request.data.get("action"))
    return Response({"id": job.id}, status=201)


@api_view(["GET", "PUT"])
@permission_classes([needs("sync1c")])
def sync1c_invoice_defaults(request):
    """Ce se pune pe fiecare factura trimisa in 1C: descrierea, adresa de incarcare, transportatorul, cine preda marfa."""
    from core.exceptions import BusinessError
    from sync1c import invoice_flow

    from ..access import role_code

    if request.method == "PUT":
        if role_code(request.user) != "admin":
            raise BusinessError("Valorile implicite ale facturii în 1C le schimbă administratorul.")
        return Response(invoice_flow.save_defaults(request.data))
    return Response(invoice_flow.defaults())


@api_view(["POST"])
@permission_classes([needs("sync1c")])
def sync1c_collect(request):
    return Response(sync1c.collect(company_from(request)))


@api_view(["POST"])
@permission_classes([needs("sync1c")])
def sync1c_package(request):
    package = sync1c.build_package(company_from(request))
    return Response({"id": package.id, "number": package.number}, status=201)


@api_view(["GET"])
@permission_classes([needs("sync1c")])
def sync1c_download(request, pk):
    package = get_object_or_404(ExchangePackage, pk=pk)
    response = HttpResponse(package.xml, content_type="application/xml; charset=utf-8")
    name = "facturi-1c" if package.format == "efactura" else "pachet-1c"
    response["Content-Disposition"] = f'attachment; filename="{name}-{package.number}.xml"'
    return response


@api_view(["POST"])
@permission_classes([needs("sync1c")])
def sync1c_efactura_file(request):
    company = company_from(request)
    sync1c.collect(company)
    result = sync1c.build_efactura_file(company)
    package = result["package"]
    return Response({"id": package.id, "number": package.number, "count": result["count"], "skipped": result["skipped"]}, status=201)


@api_view(["POST"])
@permission_classes([needs("sync1c")])
def sync1c_loaded(request, pk):
    return Response({"confirmed": sync1c.mark_loaded(get_object_or_404(ExchangePackage, pk=pk))})


@api_view(["POST"])
@permission_classes([needs("sync1c")])
def sync1c_confirm(request):
    return Response(sync1c.confirm(company_from(request), request.data.get("xml", "")))


@api_view(["POST"])
@permission_classes([needs("sync1c")])
def sync1c_retry(request):
    return Response({"retried": sync1c.retry_errors(company_from(request), request.data.get("id") or None)})


@api_view(["POST"])
@permission_classes([needs("sync1c")])
def sync1c_reconcile(request):
    return Response({"differences": sync1c.reconcile(company_from(request), request.data.get("xml", ""))})


@api_view(["GET", "PATCH"])
@permission_classes([needs("sync1c")])
def sync1c_products(request):
    """Starea sincronizarii nomenclatorului: ce asteapta, exceptii, diferente, ultima rulare."""
    from accounts.models import SecuritySetting
    from catalog.models import Product, ProductGroup
    from catalog.services import excluded_product_ids
    from partners.services import AUTO_SEND
    from sync1c import base as sync1c_base
    from sync1c import catalog_sync
    from sync1c.models import ExchangeItem, OneCBalance, SyncConflict, SyncJob

    company = company_from(request)
    if request.method == "PATCH" and "auto_new" in request.data:
        SecuritySetting.put(catalog_sync.AUTO_NEW, bool(request.data["auto_new"]))
    if request.method == "PATCH" and "auto_send" in request.data:
        SecuritySetting.put(AUTO_SEND, bool(request.data["auto_send"]))
    excluded = excluded_product_ids()
    items = ExchangeItem.objects.filter(company=company, kind="product")
    known = set(items.values_list("object_id", flat=True))
    pending = items.filter(state__in=(ExchangeItem.PENDING, ExchangeItem.SENT)).exclude(object_id__in=excluded).count()
    pending += Product.objects.exclude(pk__in=known | excluded).count()
    job = SyncJob.objects.filter(company=company, action="sync").first()
    # Noutatile din 1C: ce a gasit ultima verificare, daca de atunci nu s-a sincronizat.
    check = SyncJob.objects.filter(company=company, action="check", state=SyncJob.DONE).first()
    fresh = check is not None and (job is None or check.id > job.id)
    working = SyncJob.objects.filter(company=company, state__in=(SyncJob.QUEUED, SyncJob.RUNNING)).first()
    last = SyncJob.objects.filter(company=company, action__in=("sync", "send"), state__in=(SyncJob.DONE, SyncJob.ERROR)).first()
    errors = items.filter(state=ExchangeItem.ERROR).exclude(object_id__in=excluded).count()
    folders = ProductGroup.objects.filter(in_1c=True).values("onec_dirty", "code_1c")
    pending_groups = sum(1 for group in folders if group["onec_dirty"] or not group["code_1c"])
    pending_partners = ExchangeItem.objects.filter(
        company=company, kind="partner", state__in=(ExchangeItem.PENDING, ExchangeItem.SENT, ExchangeItem.ERROR)).count()
    balance = OneCBalance.objects.order_by("-read_at").first()
    conflicts = SyncConflict.objects.filter(company=company, resolved=False).select_related("product")
    return Response({
        "base": sync1c_base.name(),
        "pending": pending,
        "errors": errors,
        "pending_groups": pending_groups,
        "pending_partners": pending_partners,
        "waiting": pending + errors + pending_groups + pending_partners,
        "news": sum(check.result.values()) if fresh else 0,
        "news_detail": check.result if fresh else {},
        "checked_at": max(filter(None, [check and check.finished_at, job and job.finished_at]), default=None),
        "running_action": working.action if working else "",
        # Ultima trimitere sau citire incheiata, pentru mesajul de dupa.
        "last_job": last and {"action": last.action, "state": last.state, "message": last.message, "result": last.result},
        "excluded": len(excluded),
        "excluded_products": list(Product.objects.filter(sync_1c=False).values("id", "code", "name")),
        "excluded_groups": list(ProductGroup.objects.filter(sync_1c=False).values("id", "name")),
        "auto_new": catalog_sync.auto_new(),
        "auto_send": bool(SecuritySetting.get(AUTO_SEND, False)),
        "balances_at": balance.read_at if balance else None,
        "running": SyncJob.objects.filter(company=company, state__in=(SyncJob.QUEUED, SyncJob.RUNNING)).exists(),
        "job": job and {
            "id": job.id, "state": job.state, "message": job.message, "result": job.result,
            "created_at": job.created_at, "finished_at": job.finished_at,
        },
        "conflicts": [
            {
                "id": c.id, "kind": c.kind, "code_1c": c.code_1c, "name_1c": c.name_1c,
                "product": c.product and {"id": c.product.id, "code": c.product.code, "name": c.product.name},
            }
            for c in conflicts
        ],
    })


@api_view(["POST"])
@permission_classes([needs("sync1c")])
def sync1c_conflict(request, pk):
    from sync1c import catalog_sync
    from sync1c.models import SyncConflict

    conflict = get_object_or_404(SyncConflict, pk=pk, resolved=False)
    product = catalog_sync.resolve(conflict, request.data.get("choice"))
    return Response({"ok": True, "product": product.pk if product else None})


@api_view(["POST"])
@permission_classes([needs("sync1c")])
def sync1c_opening(request):
    """Ciorna de inventariere cu soldul din 1C, pe depozitul ales."""
    from catalog.models import Warehouse
    from sync1c.opening import opening_draft

    warehouse = get_object_or_404(Warehouse, pk=request.data.get("warehouse"))
    doc, missing = opening_draft(warehouse, request.user)
    return Response({"id": doc.id, "lines": doc.lines.count(), "missing": missing}, status=201)
