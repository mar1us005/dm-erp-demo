from decimal import Decimal

from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action, api_view
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import SAFE_METHODS
from rest_framework.response import Response

from accounts.audit import record
from cash.models import MoneyAccount
from core.exceptions import BusinessError
from documents import flow, services
from documents.models import Document
from documents.registry import all_handlers, get_handler
from efactura import services as efactura
from inventory.services import fill_from_stock
from printing.services import render_document, render_many

from .. import serializers as s
from ..access import can_view, can_write_document, role_code, role_of, writable_documents


def journal_filters(docs, params):
    """Filtrele jurnalelor: mai multe tipuri deodata, depozitul (si cel de destinatie), casa sau banca,
    contractul, doar documentele cu partener si cautarea dupa numar sau descriere."""
    from django.db.models import Q

    if params.get("auto") == "0":
        docs = docs.filter(is_auto=False)  # fara documentele facute automat (incasari, cheltuieli pe intrare)
    if params.get("doc_types"):
        docs = docs.filter(doc_type__in=[code for code in params["doc_types"].split(",") if code])
    if params.get("warehouse"):
        docs = docs.filter(Q(warehouse_id=params["warehouse"]) | Q(to_warehouse_id=params["warehouse"]))
    if params.get("money_kind") in ("cash", "bank"):
        docs = docs.filter(money_account__kind=params["money_kind"])
    if params.get("contract"):
        docs = docs.filter(contract_id=params["contract"])
    if params.get("with_partner"):
        docs = docs.filter(partner__isnull=False)
    item = (params.get("item") or "").strip()
    if item:
        # In ce documente apare un produs (dupa cod sau denumire) sau o serie.
        docs = docs.filter(
            Q(lines__product__code__icontains=item) | Q(lines__product__name__icontains=item)
            | Q(lines__line_serials__number__icontains=item)
        ).distinct()
    text = (params.get("q") or "").strip()
    if text:
        docs = docs.filter(Q(number__icontains=text) | Q(note__icontains=text) | Q(partner__name__icontains=text))
    return docs


class DocumentViewSet(viewsets.ModelViewSet):
    serializer_class = s.DocumentSerializer

    def get_serializer_class(self):
        return s.DocumentListSerializer if self.action == "list" else s.DocumentSerializer

    def get_queryset(self):
        docs = Document.objects.select_related("partner", "warehouse", "to_warehouse", "money_account", "einvoice", "contract")
        if self.action != "list":
            docs = docs.prefetch_related("lines__product", "lines__line_serials")
        params = self.request.query_params
        filters = {
            "doc_type": params.get("doc_type"),
            "company_id": params.get("company"),
            "partner_id": params.get("partner"),
            "status": params.get("status"),
            "date__gte": params.get("date_from"),
            "date__lte": params.get("date_to"),
        }
        docs = docs.filter(**{field: value for field, value in filters.items() if value})
        docs = journal_filters(docs, params)
        return docs if role_of(self.request.user).sees_all else docs.filter(doc_type__in=writable_documents(self.request.user))

    def list(self, request, *args, **kwargs):
        docs = self.filter_queryset(self.get_queryset())
        limit = request.query_params.get("limit")
        if limit and limit.isdigit():
            docs = docs[: min(int(limit), 1000)]
        return Response(self.get_serializer(docs, many=True).data)

    def check_object_permissions(self, request, doc):
        super().check_object_permissions(request, doc)
        if request.method not in SAFE_METHODS and not can_write_document(request.user, doc.doc_type):
            self.permission_denied(request, message="Rolul tău nu permite acest document.")

    def _check_type(self, doc_type):
        if not can_write_document(self.request.user, doc_type):
            self.permission_denied(self.request, message="Rolul tău nu permite acest document.")

    def _check_today(self, day):
        """Operatorul nu lucreaza in trecut: documentele lui poarta data de azi."""
        if role_code(self.request.user) == "operator" and day != timezone.localdate():
            raise BusinessError("Poți lucra doar cu documente cu data de azi. Pentru altă dată cere-i administratorului.")

    def perform_create(self, serializer):
        self._check_type(serializer.validated_data.get("doc_type"))
        self._check_today(serializer.validated_data.get("date"))
        serializer.save()

    def perform_update(self, serializer):
        self._check_type(serializer.validated_data.get("doc_type", serializer.instance.doc_type))
        self._check_today(serializer.instance.date)
        self._check_today(serializer.validated_data.get("date", serializer.instance.date))
        serializer.save()

    def perform_destroy(self, doc):
        if doc.status != Document.DRAFT or doc.is_auto:
            raise BusinessError("Doar ciornele pot fi șterse.")
        if doc.flow:
            raise BusinessError("Documentul este la depozit. Adu-l înapoi înainte să-l ștergi.")
        self._check_today(doc.date)
        doc.delete()

    def _result(self, doc):
        return Response(self.get_serializer(self.get_queryset().get(pk=doc.pk)).data)

    @action(detail=True, methods=["post"])
    def post(self, request, pk=None):
        doc = self.get_object()
        self._check_today(doc.date)
        # Marfa cu serii trece pe la depozit inainte de inregistrare; administratorul poate sari pasul.
        if role_code(request.user) == "operator" and flow.needs_scan(doc) and doc.flow != flow.SCANNED:
            raise BusinessError("Trimite întâi documentul la depozit: seriile se scanează acolo, apoi îl înregistrezi.")
        # Cine nu vede costurile nu vinde sub cost: documentul il inregistreaza un administrator.
        if doc.doc_type in ("offer", "proforma", "invoice") and not can_view(request.user, "products"):
            from insights.quote_prices import below_cost

            under = below_cost(doc)
            if under:
                # Fara denumiri si fara raspuns pe rand: altfel costul s-ar putea afla incercand preturi. Incercarea
                # ramane in jurnalul modificarilor, ca administratorul sa o vada.
                record("refuse", "Document sub cost", doc.pk, doc.number or "ciornă", {"rânduri sub cost": ["", str(len(under))]})
                raise BusinessError("Documentul are prețuri sub cost. Cere unui administrator să-l verifice și să-l înregistreze.")
        return self._result(services.post_document(doc, request.user))

    @action(detail=True, methods=["post"])
    def unpost(self, request, pk=None):
        doc = self.get_object()
        if role_code(request.user) == "operator":
            own = doc.seller_id == request.user.id
            today = doc.posted_at and timezone.localtime(doc.posted_at).date() == timezone.localdate()
            if not (own and today):
                raise BusinessError("Poți anula doar înregistrarea propriilor documente, în ziua în care le-ai înregistrat.")
        return self._result(services.unpost_document(doc, request.user))

    @action(detail=True, methods=["post"], url_path="to-warehouse")
    def to_warehouse(self, request, pk=None):
        return self._result(flow.send(self.get_object(), request.user))

    @action(detail=True, methods=["post"], url_path="from-warehouse")
    def from_warehouse(self, request, pk=None):
        return self._result(flow.back(self.get_object(), request.user))

    @action(detail=True, methods=["post"], url_path="in-1c")
    def in_1c(self, request, pk=None):
        """Documentul a fost introdus in 1C de mana (de exemplu un serviciu pe 713.9): se bifeaza aici."""
        doc = self.get_object()
        if doc.status == Document.DRAFT or doc.doc_type not in flow.FLOW_TYPES:
            raise BusinessError("Se bifează doar la o intrare sau o factură înregistrată.")
        details = dict(doc.details or {})
        if request.data.get("value", True):
            details["onec_manual"] = True
        else:
            details.pop("onec_manual", None)
        doc.details = details
        doc.save(update_fields=["details"])
        return self._result(doc)

    @action(detail=True, methods=["post"])
    def protect(self, request, pk=None):
        return self._result(services.protect_document(self.get_object(), request.user))

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        doc = self.get_object()
        parts = [
            (get_object_or_404(MoneyAccount, pk=part["account"]), Decimal(str(part["amount"])))
            for part in request.data.get("parts") or []
        ]
        services.mark_paid(doc, request.user, parts=parts or None)
        return self._result(doc)

    @action(detail=True, methods=["post"])
    def unpay(self, request, pk=None):
        return self._result(services.unmark_paid(self.get_object(), request.user))

    @action(detail=True, methods=["post"], url_path="fill-inventory")
    def fill_inventory(self, request, pk=None):
        doc = self.get_object()
        fill_from_stock(doc, blind=bool(request.data.get("blind")))
        return self._result(doc)

    @action(detail=False, methods=["get"], url_path="print-many")
    def print_many(self, request):
        """Documentele alese in jurnal, pe o singura foaie de tipar (fiecare de la pagina noua), in ordinea ceruta."""
        ids = [int(part) for part in (request.query_params.get("ids") or "").split(",") if part.strip().isdigit()][:200]
        found = {doc.id: doc for doc in self.get_queryset().filter(id__in=ids)}
        docs = [found[pk] for pk in ids if pk in found]
        if not docs:
            raise Http404
        return HttpResponse(render_many(docs, request.query_params.get("lang", "ro")), content_type="text/html; charset=utf-8")

    @action(detail=True, methods=["get"], url_path="print")
    def print_view(self, request, pk=None):
        html = render_document(self.get_object(), request.query_params.get("lang", "ro"), request.query_params.get("form", ""))
        return HttpResponse(html, content_type="text/html; charset=utf-8")

    @action(detail=True, methods=["post"], url_path="efactura-send")
    def efactura_send(self, request, pk=None):
        doc = self.get_object()
        efactura.send_invoice(doc, request.user, request.data.get("attachment"))
        return self._result(doc)

    @action(detail=True, methods=["post"], url_path="efactura-refresh")
    def efactura_refresh(self, request, pk=None):
        doc = self.get_object()
        efactura.refresh_invoice(doc)
        return self._result(doc)

    @action(detail=True, methods=["get"], url_path="efactura-pdf")
    def efactura_pdf(self, request, pk=None):
        return HttpResponse(efactura.document_pdf(self.get_object()), content_type="application/pdf")

    @action(detail=True, methods=["get"])
    def related(self, request, pk=None):
        """Istoricul documentului si documentele legate de el."""
        from documents import extras

        # Ca in jurnal: cine nu vede tot primeste doar tipurile rolului sau (vanzatorul nu vede intrarea de marfa).
        allowed = None if role_of(request.user).sees_all else writable_documents(request.user)
        return Response(extras.related(self.get_object(), allowed))

    @action(detail=True, methods=["get"])
    def postings(self, request, pk=None):
        """Proba fara scriere: ce inregistrari ar face 1C la acest document, ce a scris de fapt si ce nu se potriveste."""
        from documents import accounting
        from sync1c.models import ExchangeItem

        from ..access import can_view

        if not can_view(request.user, "sync1c"):
            raise PermissionDenied("Înregistrările din 1C le vede cine lucrează cu sincronizarea.")
        doc = self.get_object()
        if doc.doc_type not in accounting.ONEC_DOCUMENTS:
            return Response({"document": "", "expected": [], "actual": None, "problems": [], "state": "nu pleacă în 1C"})
        item = ExchangeItem.objects.filter(company=doc.company, kind="document", object_id=doc.pk).first()
        check = (item.readback if item else None) or {}
        states = {"pending": "așteaptă să plece", "sent": "trimis", "confirmed": "în 1C", "error": "refuzat de 1C"}
        return Response({
            "document": accounting.ONEC_DOCUMENTS[doc.doc_type],
            "expected": accounting.expected_entries(doc),
            "actual": check.get("actual"),
            "problems": check.get("problems", []),
            "checked_at": check.get("time"),
            "state": states.get(item.state, item.state) if item else "nu a plecat",
            "code": item.code_1c if item else "",
            "message": item.message if item else "",
        })

    @action(detail=True, methods=["get"])
    def flow(self, request, pk=None):
        """Drumul facturii sau al intrarii pana in 1C: treptele, ce opreste trimiterea si ce pleaca pe langa randuri."""
        from sync1c import invoice_flow

        doc = self.get_object()
        if doc.doc_type not in ("invoice", "receipt"):
            return Response({"steps": [], "checks": [], "summary": None, "auto": False})
        posted = doc.status in ("posted", "protected")
        return Response({
            "steps": invoice_flow.steps(doc),
            "checks": invoice_flow.checks(doc) if posted else [],
            "summary": invoice_flow.summary(doc) if doc.doc_type == "invoice" else None,
            "auto": invoice_flow.auto(),
        })

    @action(detail=True, methods=["post"])
    def template(self, request, pk=None):
        from documents import extras

        doc = self.get_object()
        self._check_type(doc.doc_type)
        return Response(extras.add_template(doc, request.data.get("name")), status=201)

    @action(detail=True, methods=["post"])
    def copy(self, request, pk=None):
        doc = self.get_object()
        self._check_type(doc.doc_type)
        copy = services.copy_document(doc, request.user)
        return Response(self.get_serializer(self.get_queryset().get(pk=copy.pk)).data, status=201)

    @action(detail=True, methods=["post"])
    def derive(self, request, pk=None):
        self._check_type(request.data.get("doc_type"))
        derived = services.derive_document(self.get_object(), request.data.get("doc_type"), request.user)
        return Response(self.get_serializer(self.get_queryset().get(pk=derived.pk)).data, status=201)


@api_view(["GET"])
def document_templates(request):
    """Sabloanele pentru tipurile de document pe care omul le poate crea."""
    from documents import extras

    return Response(extras.templates(writable_documents(request.user)))


@api_view(["DELETE"])
def document_template(request, pk):
    from documents import extras

    row = next((item for item in extras.templates() if item["id"] == pk), None)
    if row is not None and not can_write_document(request.user, row["doc_type"]):
        raise PermissionDenied("Nu ai drept pe acest tip de document.")
    extras.remove_template(pk)
    return Response(status=204)


@api_view(["GET"])
def document_sources(request):
    """Din ce documente se poate face un retur sau alt document care porneste dintr-unul existent."""
    from documents import extras

    doc_type = request.query_params.get("doc_type") or ""
    if not can_write_document(request.user, doc_type):
        raise PermissionDenied("Nu ai drept pe acest tip de document.")
    return Response(extras.sources(doc_type, request.query_params.get("q")))


@api_view(["GET"])
def document_types(request):
    return Response(
        [
            {
                "code": h.code,
                "title": h.title,
                "new_title": h.new_title,
                "uses_lines": h.uses_lines,
                "uses_money": h.uses_money,
                "needs_source": h.needs_source,
                "derives": [{"code": code, "title": get_handler(code).title} for code in h.derives],
            }
            for h in all_handlers()
        ]
    )
