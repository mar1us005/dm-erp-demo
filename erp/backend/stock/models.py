from decimal import Decimal

from django.db import models
from django.db.models import DecimalField, F, Sum
from django.db.models.functions import Round


def gross_cost(prefix="lot__"):
    """Suma costului cu TVA peste miscari: Sum(cost x coeficientul lotului)."""
    money = DecimalField(max_digits=18, decimal_places=2)
    return Round(Sum(F("cost") * F(f"{prefix}vat_factor"), output_field=money), 2, output_field=money)


class Lot(models.Model):
    """Lot de stoc. cost = valoarea fara TVA (asa pleaca in 1C); vat_factor = cu cat se inmulteste ca sa dea
    costul cu TVA, cel afisat peste tot (1,20 la o intrare cu TVA 20%). Lotul derivat il mosteneste.

    date = cand devine disponibil in depozit.
    age_date = vechimea FIFO, pastrata la transfer si la retur.
    receipt = intrarea de la furnizor din care provine marfa.
    origin_lot = lotul din care a fost derivat prin transfer sau retur.
    """

    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT)
    warehouse = models.ForeignKey("catalog.Warehouse", on_delete=models.PROTECT)
    document = models.ForeignKey("documents.Document", on_delete=models.PROTECT)
    line = models.ForeignKey("documents.DocumentLine", on_delete=models.PROTECT)
    date = models.DateField()
    age_date = models.DateField()
    receipt = models.ForeignKey("documents.Document", on_delete=models.PROTECT, related_name="root_lots")
    origin_lot = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="derived")
    qty = models.DecimalField(max_digits=18, decimal_places=3)
    cost = models.DecimalField(max_digits=18, decimal_places=2)
    vat_factor = models.DecimalField(max_digits=9, decimal_places=6, default=Decimal("1"))

    class Meta:
        ordering = ["age_date", "id"]
        indexes = [models.Index(fields=["product", "warehouse", "date"])]


class SerialNumber(models.Model):
    """O unitate urmarita individual. Lotul curent se schimba la transfer si retur."""

    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT)
    number = models.CharField(max_length=100)
    lot = models.ForeignKey(Lot, on_delete=models.CASCADE, related_name="serials")
    origin_lot = models.ForeignKey(Lot, on_delete=models.CASCADE, related_name="origin_serials")
    sold_line = models.ForeignKey("documents.DocumentLine", null=True, blank=True, on_delete=models.SET_NULL)
    # Trimisa furnizorului in garantie (RMA): ramane in evidenta, dar nu se vinde pana revine.
    rma_at = models.DateField(null=True, blank=True)
    rma_note = models.CharField(max_length=250, blank=True)

    class Meta:
        ordering = ["number"]
        constraints = [models.UniqueConstraint(fields=["product", "number"], name="uniq_product_serial")]


class StockMove(models.Model):
    """Registru de stoc pe lot. Intrarile sunt pozitive, iesirile negative."""

    lot = models.ForeignKey(Lot, on_delete=models.CASCADE, related_name="moves")
    document = models.ForeignKey("documents.Document", on_delete=models.PROTECT)
    line = models.ForeignKey("documents.DocumentLine", on_delete=models.PROTECT)
    date = models.DateField()
    qty = models.DecimalField(max_digits=18, decimal_places=3)
    cost = models.DecimalField(max_digits=18, decimal_places=2)

    class Meta:
        indexes = [models.Index(fields=["document"]), models.Index(fields=["lot", "date"])]
