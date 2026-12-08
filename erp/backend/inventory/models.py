"""Numaratoarea de inventar pe scaner: se alege un produs, i se scaneaza seriile, se finalizeaza si se trece la urmatorul.

Numaratoarea nu misca stocul. La sfarsit din ea se face un document de inventariere (soldul initial), cu produsele,
cantitatile si seriile gata completate.
"""
from django.conf import settings
from django.db import models


class CountSession(models.Model):
    OPEN, CLOSED = "open", "closed"

    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    warehouse = models.ForeignKey("catalog.Warehouse", on_delete=models.PROTECT)
    title = models.CharField(max_length=120)
    status = models.CharField(max_length=10, default=OPEN)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    # Documentul de inventariere facut din numaratoare.
    document = models.ForeignKey("documents.Document", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-id"]


class CountProduct(models.Model):
    """Un produs numarat. La produsele fara serii cantitatea se scrie de mana."""

    COUNTING, DONE = "counting", "done"

    session = models.ForeignKey(CountSession, on_delete=models.CASCADE, related_name="products")
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT)
    status = models.CharField(max_length=10, default=COUNTING)
    qty = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    done_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    done_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["session", "product"], name="uniq_count_product")]
        ordering = ["-updated_at"]


class CountSerial(models.Model):
    """O serie scanata. key = seria cu litere mici, ca aceeasi serie sa nu intre de doua ori in numaratoare."""

    session = models.ForeignKey(CountSession, on_delete=models.CASCADE, related_name="serials")
    item = models.ForeignKey(CountProduct, on_delete=models.CASCADE, related_name="serials")
    number = models.CharField(max_length=100)
    key = models.CharField(max_length=100)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["session", "key"], name="uniq_count_serial")]
        ordering = ["id"]


class CountNote(models.Model):
    """Comentariu sau fotografie, pe produs sau pe o serie anume. Fotografia sta in baza, ca sa intre in copia de siguranta."""

    item = models.ForeignKey(CountProduct, on_delete=models.CASCADE, related_name="notes")
    serial = models.CharField(max_length=100, blank=True, default="")
    text = models.CharField(max_length=500, blank=True, default="")
    photo = models.BinaryField(null=True, blank=True)
    photo_type = models.CharField(max_length=30, blank=True, default="")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]


class CountEvent(models.Model):
    """Jurnalul numaratorii: cine ce a facut si cand. Denumirea produsului se tine ca text, ca randul sa ramana
    intreg si dupa ce produsul a fost scos din numaratoare."""

    session = models.ForeignKey(CountSession, on_delete=models.CASCADE, related_name="events")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    product = models.CharField(max_length=250, blank=True, default="")
    text = models.CharField(max_length=600)
    device = models.CharField(max_length=60, blank=True, default="")

    class Meta:
        ordering = ["-id"]
