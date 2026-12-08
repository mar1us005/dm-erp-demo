"""Verificarea lunara cu agentii care tin bilantul in valuta.

Facturile si platile intra in DM in lei (din e-Factura si din banca). La sfarsit de luna se incarca raportul
agentului: DM pune fiecare linie a lui langa documentul din DM, ia cursul agentului pentru raport si arata ce
nu se potriveste. Contabilitatea in lei si 1C nu se ating: cursul agentului se foloseste doar in rapoartele
in valuta ale contractului.
"""
from django.conf import settings
from django.db import models


class Reconciliation(models.Model):
    DRAFT, CLOSED = "draft", "closed"
    STATES = [(DRAFT, "În lucru"), (CLOSED, "Închisă")]

    partner = models.ForeignKey("partners.Partner", on_delete=models.PROTECT, related_name="reconciliations")
    date_from = models.DateField()
    date_to = models.DateField()
    file_name = models.CharField(max_length=200, blank=True)
    file_format = models.CharField(max_length=20, blank=True)
    state = models.CharField(max_length=10, choices=STATES, default=DRAFT)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-date_to", "-id"]


class Section(models.Model):
    """Un contract din raportul agentului („Основной USD”, „Залог USD”), legat de contractul din DM."""

    reconciliation = models.ForeignKey(Reconciliation, on_delete=models.CASCADE, related_name="sections")
    name = models.CharField(max_length=100)
    contract = models.ForeignKey("partners.Contract", null=True, blank=True, on_delete=models.PROTECT)
    opening = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    closing = models.DecimalField(max_digits=18, decimal_places=2, default=0)

    class Meta:
        ordering = ["id"]


class Line(models.Model):
    """O linie din raportul agentului. amount: cat creste datoria noastra fata de agent, in valuta contractului
    (factura +, plata si returul -). lei: suma in lei, cand agentul o scrie."""

    INVOICE, PAYMENT, RETURN, OTHER = "invoice", "payment", "return", "other"
    KINDS = [(INVOICE, "Factură"), (PAYMENT, "Plată"), (RETURN, "Retur"), (OTHER, "Altele")]
    MATCHED, CHECK, AGENT_ONLY, ACCEPTED, IGNORED = "matched", "check", "agent_only", "accepted", "ignored"
    STATES = [
        (MATCHED, "Potrivită"), (CHECK, "De verificat"), (AGENT_ONLY, "Doar la agent"),
        (ACCEPTED, "Acceptată"), (IGNORED, "Ignorată"),
    ]

    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name="lines")
    row = models.PositiveIntegerField(default=0)
    date = models.DateField()
    kind = models.CharField(max_length=10, choices=KINDS, default=OTHER)
    title = models.CharField(max_length=200, blank=True)
    number = models.CharField(max_length=60, blank=True)
    note = models.CharField(max_length=300, blank=True)
    lei = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    written_rate = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    document = models.ForeignKey("documents.Document", null=True, blank=True, on_delete=models.SET_NULL)
    dm_lei = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    rate = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    bnm_rate = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    state = models.CharField(max_length=10, choices=STATES, default=AGENT_ONLY)
    issues = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["section", "date", "row"]


class DocumentRate(models.Model):
    """Cursul confirmat de agent pentru un document, folosit in raportul in valuta al contractului."""

    document = models.ForeignKey("documents.Document", on_delete=models.CASCADE, related_name="agent_rates")
    contract = models.ForeignKey("partners.Contract", on_delete=models.CASCADE, related_name="rates")
    reconciliation = models.ForeignKey(Reconciliation, on_delete=models.CASCADE, related_name="rates")
    rate = models.DecimalField(max_digits=12, decimal_places=4)
    amount = models.DecimalField(max_digits=18, decimal_places=2)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["document", "contract"], name="uniq_document_contract_rate")]


class DealerRate(models.Model):
    """Cursul unui diler intr-o zi, scos din raportul lui: media ponderata a operatiunilor din acea zi.
    Se rescrie la fiecare incarcare a raportului; nu se introduce de mana."""

    partner = models.ForeignKey("partners.Partner", on_delete=models.CASCADE, related_name="dealer_rates")
    reconciliation = models.ForeignKey(Reconciliation, on_delete=models.CASCADE, related_name="dealer_rates")
    currency = models.CharField(max_length=3)
    date = models.DateField()
    rate = models.DecimalField(max_digits=12, decimal_places=4)
    amount = models.DecimalField(max_digits=18, decimal_places=2)  # valuta din care reiese cursul
    count = models.PositiveIntegerField(default=1)
    low = models.DecimalField(max_digits=12, decimal_places=4)
    high = models.DecimalField(max_digits=12, decimal_places=4)

    class Meta:
        ordering = ["date"]
        constraints = [models.UniqueConstraint(fields=["partner", "currency", "date"], name="uniq_dealer_rate_day")]
