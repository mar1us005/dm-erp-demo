from django.db.models import Count
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from core.exceptions import BusinessError
from partners.models import Bank, BankAccount, Partner, PartnerGroup
from settlements.services import partner_statement, with_balance

from .. import serializers as s
from ..access import can_view, needs
from .catalog import move_to_group, with_descendants
from .common import statement_response
from .removal import remove, remove_group, with_1c_flag

VALID_LENGTHS = (7, 8, 13)  # IDNO are 13 cifre; codurile vechi, avocatii, ONG-urile si sindicatele au 7-8.


def _same_name(name):
    return " ".join("".join(ch if ch.isalnum() else " " for ch in (name or "").casefold()).split())


def fiscal_issues(rows):
    """Codul fiscal de verificat: cu litere sau cu o lungime neobisnuita (nerezidentii nu se verifica),
    si dublurile reale, adica acelasi cod la parteneri cu aceeasi denumire. Sucursalele si trezoreriile
    au legal acelasi cod cu alta denumire, deci nu sunt dubluri."""
    from collections import Counter

    used = Counter(
        (code, _same_name(name)) for code, name in Partner.objects.exclude(fiscal_code="").values_list("fiscal_code", "name")
    )
    for row in rows:
        code = (row.get("fiscal_code") or "").strip()
        if not code:
            row["fiscal_issue"] = None
        elif not row.get("non_resident") and not (code.isdigit() and len(code) in VALID_LENGTHS):
            row["fiscal_issue"] = "invalid"
        else:
            row["fiscal_issue"] = "duplicate" if used[(code, _same_name(row.get("name")))] > 1 else None
    return rows


def role_columns(rows):
    """Tipul real, din documentele inregistrate: a cumparat de la noi (client) sau ne-a vandut (furnizor)."""
    from documents.models import Document
    from documents.registry import IN, OUT, RETURN_IN, RETURN_OUT, stock_roles

    side_of = {OUT: "client", RETURN_IN: "client", IN: "vendor", RETURN_OUT: "vendor"}
    sides = {code: side_of[role] for code, role in stock_roles().items() if role in side_of}
    pairs = (
        Document.objects.filter(status__in=(Document.POSTED, Document.PROTECTED), doc_type__in=list(sides), partner__isnull=False)
        .values_list("partner_id", "doc_type").distinct()
    )
    used = {}
    for partner_id, doc_type in pairs:
        used.setdefault(partner_id, set()).add(sides[doc_type])
    for row in rows:
        row["used_as"] = [side for side in ("client", "vendor") if side in used.get(row["id"], ())]
    return rows


def onec_partner_columns(rows, user):
    """Datoriile din contabilitatea 1C la ultima sincronizare, doar pentru cine vede soldurile."""
    from sync1c.models import ExchangeItem, OneCPartnerBalance

    balances = {b.code: b for b in OneCPartnerBalance.objects.all()}
    codes = dict(ExchangeItem.objects.filter(kind="partner").exclude(code_1c="").values_list("object_id", "code_1c"))
    shows = can_view(user, "partners")
    for row in rows:
        balance = balances.get(codes.get(row["id"], "")) if shows else None
        row["onec_receivable"] = f"{balance.receivable:.2f}" if balance else None
        row["onec_payable"] = f"{balance.payable:.2f}" if balance else None
    return rows


class PartnerGroupViewSet(viewsets.ModelViewSet):
    permission_classes = [needs("partners", read="any")]
    queryset = PartnerGroup.objects.annotate(count=Count("partner"))
    serializer_class = s.PartnerGroupSerializer

    def perform_destroy(self, group):
        remove_group(group, Partner.objects)


class PartnerViewSet(viewsets.ModelViewSet):
    permission_classes = [needs("partners", read="any")]
    serializer_class = s.PartnerSerializer

    def get_queryset(self):
        group = self.request.query_params.get("group")
        from django.db.models import OuterRef, Subquery

        from sync1c.models import ExchangeItem

        code = ExchangeItem.objects.filter(kind="partner", object_id=OuterRef("pk")).exclude(code_1c="").values("code_1c")[:1]
        partners = with_1c_flag(with_balance(Partner.objects.prefetch_related("accounts__bank")), "partner")
        # Starea fata de 1C vine in aceeasi interogare cu lista, nu separat pe fiecare partener.
        state = ExchangeItem.objects.filter(kind="partner", object_id=OuterRef("pk")).values("state")[:1]
        partners = partners.annotate(code_1c=Subquery(code), sync_state=Subquery(state))
        return partners.filter(group_id__in=with_descendants(PartnerGroup, group)) if group else partners

    def perform_destroy(self, partner):
        remove(partner, "partner", "Partenerul")

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        rows = fiscal_issues(response.data)
        if request.query_params.get("balance"):
            role_columns(rows)
        if request.query_params.get("onec"):
            onec_partner_columns(rows, request.user)
        return response

    @action(detail=False, methods=["post"])
    def move(self, request):
        return move_to_group(Partner, PartnerGroup, request.data)

    @action(detail=True, methods=["post"], permission_classes=[needs("treasury", read="write")])
    def merge(self, request, pk=None):
        """Uneste o dublura in acest partener. Doar cine tine banii: schimba cui apartin documentele."""
        from partners.services import merge

        duplicate = Partner.objects.filter(pk=request.data.get("duplicate")).first()
        if duplicate is None:
            raise BusinessError("Alege partenerul dublură.")
        return Response(merge(Partner.objects.get(pk=pk), duplicate, request.user))

    @action(detail=True, methods=["get"], permission_classes=[needs("partners")])
    def summary(self, request, pk=None):
        """Ce trebuie stiut despre client inainte de a-i vinde: sold, limita, cat e intarziat."""
        from partners.services import summary
        from settlements.services import partner_balance

        partner = self.get_object()
        return Response({"balance": f"{partner_balance(partner):.2f}", "credit_limit": partner.credit_limit, **summary(partner)})

    @action(detail=True, methods=["get"], permission_classes=[needs("partners")])
    def statement(self, request, pk=None):
        params = request.query_params
        return statement_response(partner_statement(self.get_object(), params.get("date_from"), params.get("date_to")))


class BankViewSet(viewsets.ReadOnlyModelViewSet):
    """Bancile vin din 1C; in aplicatie doar se aleg."""

    permission_classes = [needs("partners", read="any")]
    queryset = Bank.objects.all()
    serializer_class = s.BankSerializer
    pagination_class = None

    @action(detail=False, methods=["get"])
    def suggest(self, request):
        """Banca propusa pentru un cont: cea folosita cel mai des la conturile cu acelasi cod de banca din IBAN."""
        from collections import Counter

        account = (request.query_params.get("account") or "").replace(" ", "").upper()
        if len(account) < 6:
            return Response(None)
        used = Counter(
            BankAccount.objects.filter(account__istartswith=account[:2], bank__isnull=False)
            .filter(account__regex=rf"^.{{4}}{account[4:6]}").values_list("bank_id", flat=True)
        )
        if not used:
            return Response(None)
        return Response(s.BankSerializer(Bank.objects.get(pk=used.most_common(1)[0][0])).data)
