from django.db import models


class PartnerMove(models.Model):
    """Sold pozitiv: partenerul ne datoreaza. Sold negativ: noi datoram."""

    partner = models.ForeignKey("partners.Partner", on_delete=models.PROTECT)
    document = models.ForeignKey("documents.Document", on_delete=models.PROTECT)
    date = models.DateField()
    amount = models.DecimalField(max_digits=18, decimal_places=2)

    class Meta:
        indexes = [models.Index(fields=["partner", "date"])]
