"""Ecranul depozitarului: documentele trimise la depozit si scanarea seriilor lor. Fara preturi, costuri sau solduri."""
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from documents import flow
from documents.models import Document
from documents.registry import get_handler

from ..access import can_scan


class CanScan(BasePermission):
    message = "Rolul tău nu permite scanarea."

    def has_permission(self, request, view):
        return can_scan(request.user)


def _row(doc):
    return {
        "id": doc.id, "doc_type": doc.doc_type, "title": get_handler(doc.doc_type).title, "number": doc.number,
        "date": doc.date, "partner_name": doc.partner.name if doc.partner_id else "",
        "warehouse_name": doc.warehouse.name if doc.warehouse_id else "", "note": doc.note, "flow": doc.flow,
        "lines": [
            {
                "id": line.id, "product": line.product_id, "code": line.product.code, "name": line.product.name,
                "barcode": line.product.barcode, "unit": line.product.unit, "qty": f"{line.qty.normalize():f}",
                "tracks_serials": line.product.tracks_serials, "serials": line.serial_numbers,
            }
            for line in doc.lines.all()
        ],
    }


def _doc(pk):
    return get_object_or_404(flow.queue(), pk=pk)


@api_view(["GET"])
@permission_classes([CanScan])
def queue(request):
    return Response([_row(doc) for doc in flow.queue()])


@api_view(["POST"])
@permission_classes([CanScan])
def scan(request, pk):
    doc = _doc(pk)
    flow.scan(doc, request.data.get("lines"))
    return Response(_row(_doc(pk)))


@api_view(["POST"])
@permission_classes([CanScan])
def confirm(request, pk):
    doc = _doc(pk)
    flow.scan(doc, request.data.get("lines"))
    flow.confirm(Document.objects.get(pk=pk), request.user)
    return Response({"ok": True})
