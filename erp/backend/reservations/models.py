from django.db import models


class Reservation(models.Model):
    document = models.ForeignKey("documents.Document", on_delete=models.CASCADE, related_name="reservations")
    line = models.ForeignKey("documents.DocumentLine", on_delete=models.CASCADE)
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT)
    warehouse = models.ForeignKey("catalog.Warehouse", on_delete=models.PROTECT)
    qty = models.DecimalField(max_digits=18, decimal_places=3)
    due_date = models.DateField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["product", "warehouse"])]


class ReservationUse(models.Model):
    """Cantitatea dintr-o rezervare consumata de o factura."""

    reservation = models.ForeignKey(Reservation, on_delete=models.PROTECT, related_name="uses")
    document = models.ForeignKey("documents.Document", on_delete=models.CASCADE)
    qty = models.DecimalField(max_digits=18, decimal_places=3)
