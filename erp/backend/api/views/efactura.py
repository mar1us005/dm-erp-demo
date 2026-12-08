from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from catalog.models import Product, Warehouse
from core.exceptions import BusinessError
from core.models import Company
from documents.models import Document
from efactura import services as efactura
from efactura.models import IncomingInvoice
from partners.models import Partner

from .. import serializers as s
from ..access import can_write_document, needs, role_code
from .common import company_from


class IncomingViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [needs("incoming")]
    queryset = IncomingInvoice.objects.prefetch_related("lines")
    serializer_class = s.IncomingSerializer

    @action(detail=False, methods=["post"])
    def sync(self, request):
        company = get_object_or_404(Company, pk=request.data.get("company"))
        return Response(efactura.sync_incoming(company, request.data.get("date_from"), request.data.get("date_to")))

    @action(detail=True, methods=["get"])
    def pdf(self, request, pk=None):
        return HttpResponse(efactura.incoming_pdf(self.get_object()), content_type="application/pdf")

    @action(detail=True, methods=["get"])
    def match(self, request, pk=None):
        """Produsele recunoscute si cele propuse pentru randurile facturii, la deschiderea ei."""
        from efactura import matching

        return Response(matching.for_invoice(self.get_object()))

    @action(detail=True, methods=["post"])
    def refuse(self, request, pk=None):
        """Omul a ales alt produs decat cel propus: propunerea nu se mai face pentru acest articol al furnizorului."""
        from efactura.models import RefusedMatch

        incoming = self.get_object()
        line = get_object_or_404(incoming.lines, pk=request.data.get("line"))
        product = get_object_or_404(Product, pk=request.data.get("product"))
        RefusedMatch.objects.get_or_create(supplier_idno=incoming.supplier_idno, name=line.name, product=product)
        return Response({"refused": True})

    @action(detail=True, methods=["get"], url_path="cost-targets")
    def cost_targets(self, request, pk=None):
        """Factura unui transportator sau declarant: felul ghicit, suma fara TVA, agentul si intrarile din jurul datei."""
        from efactura import costs

        incoming = self.get_object()
        partner = Partner.objects.filter(fiscal_code=incoming.supplier_idno).values_list("id", flat=True).first()
        return Response({
            "kind": costs.previous_kinds().get(incoming.supplier_idno) or costs.guess_kind(incoming),
            "amount": str(costs.amount_of(incoming)), "partner": partner,
            "linked": costs.linked_receipts().get(incoming.id), "receipts": costs.targets(incoming),
        })

    @action(detail=True, methods=["post"])
    def cost(self, request, pk=None):
        from efactura import costs

        receipt = get_object_or_404(Document, pk=request.data.get("receipt"), doc_type="receipt")
        self._may_change(receipt)
        costs.link(self.get_object(), receipt, request.data.get("kind") or "other")
        return Response({"receipt": receipt.id})

    @action(detail=True, methods=["post"])
    def uncost(self, request, pk=None):
        from efactura import costs

        incoming = self.get_object()
        linked = costs.linked_receipts().get(incoming.id)
        if linked:
            self._may_change(get_object_or_404(Document, pk=linked))
        receipt = costs.unlink(incoming)
        return Response({"receipt": receipt.id if receipt else None})

    def _may_change(self, receipt):
        """Aceleasi reguli ca la redactarea intrarii: dreptul pe intrari si, la operator, doar documentele de azi."""
        user = self.request.user
        if not can_write_document(user, "receipt"):
            raise PermissionDenied("Nu ai drept să schimbi intrările.")
        if role_code(user) == "operator" and receipt.date != timezone.localdate():
            raise BusinessError("Poți lucra doar cu documente cu data de azi. Pentru altă dată cere-i administratorului.")

    @action(detail=True, methods=["post"])
    def receipt(self, request, pk=None):
        warehouse = get_object_or_404(Warehouse, pk=request.data.get("warehouse"))
        doc = efactura.create_receipt(self.get_object(), warehouse, request.data.get("mapping") or {})
        return Response(s.DocumentSerializer(doc).data, status=201)


@api_view(["GET"])
def efactura_status(request):
    return Response({"configured": efactura.is_configured()})


@api_view(["GET", "POST"])
@permission_classes([needs("admin", read="write")])
def efactura_settings(request):
    if request.method == "POST":
        return Response(efactura.save_access(request.data.get("username"), request.data.get("password")))
    return Response(efactura.access_info())


@api_view(["POST"])
@permission_classes([needs("admin", read="write")])
def efactura_check(request):
    return Response(efactura.check_connection(company_from(request)))


@api_view(["GET"])
@permission_classes([needs("efactura")])
def efactura_outgoing(request):
    return Response(efactura.outgoing(company_from(request)))


@api_view(["POST"])
@permission_classes([needs("efactura")])
def efactura_outgoing_refresh(request):
    return Response(efactura.refresh_sent(company_from(request)))


@api_view(["GET"])
@permission_classes([needs("incoming")])
def efactura_awaiting(request):
    params = request.query_params
    return Response(efactura.awaiting_signature(company_from(request), params.get("date_from"), params.get("date_to")))


@api_view(["POST"])
@permission_classes([needs("efactura")])
def efactura_partners_check(request):
    return Response(efactura.check_partners(fill=bool(request.data.get("fill")), only=request.data.get("partner") or None))


@api_view(["GET"])
@permission_classes([needs("admin", read="write")])
def efactura_logs(request):
    return Response(efactura.service_logs(request.query_params.get("date_from"), request.query_params.get("date_to")))


@api_view(["GET"])
def efactura_taxpayer(request):
    return Response(efactura.taxpayer_info(request.query_params.get("code", "")))
