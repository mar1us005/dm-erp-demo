"""Contractele partenerului si verificarea lunara cu agentul in valuta."""
from django.shortcuts import get_object_or_404
from rest_framework import serializers, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.response import Response

from core.exceptions import BusinessError
from documents.registry import get_handler
from partners.models import Contract, Partner
from reconcile import services
from reconcile.models import Line, Reconciliation

from ..access import needs


class ContractSerializer(serializers.ModelSerializer):
    class Meta:
        model = Contract
        fields = ["id", "partner", "kind", "name", "number", "currency", "signed", "ends", "payment_days",
                  "is_main", "closed", "note", "code_1c"]
        read_only_fields = ["code_1c"]


class ContractViewSet(viewsets.ModelViewSet):
    permission_classes = [needs("partners", read="any")]
    serializer_class = ContractSerializer
    pagination_class = None

    def get_queryset(self):
        contracts = Contract.objects.all()
        partner = self.request.query_params.get("partner")
        return contracts.filter(partner_id=partner) if partner else contracts

    def perform_destroy(self, contract):
        used = contract.documents.count()
        if used:
            raise BusinessError(f"Contractul este folosit în {used} documente; marchează-l ca închis.")
        if contract.rates.exists() or contract.section_set.exists():
            raise BusinessError("Contractul are verificări cu agentul; marchează-l ca închis.")
        contract.delete()

    @action(detail=True, methods=["get"], permission_classes=[needs("treasury")])
    def statement(self, request, pk=None):
        params = request.query_params
        data = services.statement(self.get_object(), _day(params.get("date_from")), _day(params.get("date_to")))
        for row in data["rows"]:
            row["title"] = get_handler(row["doc_type"]).title
        return Response(data)


def _day(value):
    import datetime as dt

    try:
        return dt.date.fromisoformat(value) if value else None
    except ValueError:
        raise BusinessError("Data nu este validă.") from None


def _line(line):
    doc = line.document
    return {
        "id": line.id, "section": line.section_id, "row": line.row, "date": line.date, "kind": line.kind,
        "title": line.title, "number": line.number, "note": line.note, "lei": line.lei, "amount": line.amount,
        "written_rate": line.written_rate, "rate": line.rate, "bnm_rate": line.bnm_rate, "state": line.state,
        "issues": line.issues, "dm_lei": line.dm_lei,
        "document": doc.id if doc else None,
        "document_label": f"{get_handler(doc.doc_type).title} {doc.number or doc.id} din {doc.date:%d.%m.%Y}" if doc else "",
        "doc_type": doc.doc_type if doc else None,
    }


def _detail(rec):
    lines = Line.objects.filter(section__reconciliation=rec).select_related("document")
    data = services.summary(rec)
    for row in data["dm_only"]:
        row["title"] = get_handler(row["doc_type"]).title
    return {
        "id": rec.id, "partner": rec.partner_id, "partner_name": rec.partner.name, "date_from": rec.date_from,
        "date_to": rec.date_to, "file_name": rec.file_name, "file_format": rec.file_format, "state": rec.state,
        "closed_at": rec.closed_at, "closed_by": rec.closed_by.get_username() if rec.closed_by else "",
        **data, "lines": [_line(line) for line in lines],
    }


@api_view(["GET", "POST"])
@permission_classes([needs("treasury")])
def reconciliations(request):
    if request.method == "POST":
        partner = get_object_or_404(Partner, pk=request.data.get("partner"))
        upload = request.FILES.get("file")
        if upload is None:
            raise BusinessError("Alege raportul primit de la agent.")
        if upload.size > 10 * 1024 * 1024:
            raise BusinessError("Fișierul este prea mare (peste 10 MB).")
        rec = services.create(partner, upload.name, upload.read(), request.user)
        return Response(_detail(rec), status=201)
    items = Reconciliation.objects.select_related("partner")
    partner = request.query_params.get("partner")
    if partner:
        items = items.filter(partner_id=partner)
    return Response([
        {"id": rec.id, "partner": rec.partner_id, "partner_name": rec.partner.name, "date_from": rec.date_from,
         "date_to": rec.date_to, "file_name": rec.file_name, "state": rec.state, "created_at": rec.created_at,
         "to_check": Line.objects.filter(section__reconciliation=rec, state__in=(Line.CHECK, Line.AGENT_ONLY)).count()}
        for rec in items[:100]
    ])


@api_view(["GET", "DELETE"])
@permission_classes([needs("treasury")])
def reconciliation_detail(request, pk):
    rec = get_object_or_404(Reconciliation.objects.select_related("partner", "closed_by"), pk=pk)
    if request.method == "DELETE":
        if rec.state == Reconciliation.CLOSED:
            raise BusinessError("Verificarea e închisă; redeschide-o înainte să o ștergi.")
        rec.delete()
        return Response(status=204)
    return Response(_detail(rec))


@api_view(["POST"])
@permission_classes([needs("treasury")])
def reconciliation_line(request, pk):
    rec = get_object_or_404(Reconciliation, pk=pk)
    document = request.data.get("document")
    services.set_line(rec, request.data.get("line"), request.data.get("state"),
                      None if document is None else ("" if document in ("", 0) else int(document)), request.user)
    return Response(_detail(rec))


@api_view(["POST"])
@permission_classes([needs("treasury")])
def reconciliation_action(request, pk, verb):
    rec = get_object_or_404(Reconciliation, pk=pk)
    if verb == "close":
        services.close(rec, request.user)
    elif verb == "reopen":
        services.reopen(rec)
    elif verb == "rematch":
        if rec.state == Reconciliation.CLOSED:
            raise BusinessError("Verificarea e închisă.")
        services.match(rec)
    else:
        raise BusinessError("Acțiune necunoscută.")
    rec.refresh_from_db()
    return Response(_detail(rec))
