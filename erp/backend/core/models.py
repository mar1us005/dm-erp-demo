from django.conf import settings
from django.db import models


class Company(models.Model):
    name = models.CharField(max_length=200)
    fiscal_code = models.CharField(max_length=20, blank=True)
    vat_code = models.CharField(max_length=20, blank=True)
    address = models.CharField(max_length=250, blank=True)
    # Datele de pe oferte, conturi de plata si celelalte documente tiparite.
    short_name = models.CharField(max_length=60, blank=True)
    postal_address = models.CharField(max_length=250, blank=True)
    phone = models.CharField(max_length=60, blank=True)
    mobile = models.CharField(max_length=60, blank=True)
    email = models.CharField(max_length=120, blank=True)
    website = models.CharField(max_length=120, blank=True)
    contact_person = models.CharField(max_length=100, blank=True)
    director = models.CharField(max_length=100, blank=True)
    accountant = models.CharField(max_length=100, blank=True)
    logo = models.TextField(blank=True, help_text="Imaginea logo-ului (data URL), afisata pe documente.")
    doc_footer = models.TextField(blank=True, help_text="Textul de la subsolul ofertelor si conturilor de plata.")
    print_account = models.ForeignKey(
        "cash.MoneyAccount", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        help_text="Contul bancar scris pe conturile de plata.",
    )
    sync_requires_efactura = models.BooleanField(
        default=True, help_text="Facturile merg în 1C doar după semnarea în e-Factura."
    )
    locked_until = models.DateField(
        "perioadă închisă până la", null=True, blank=True, help_text="Perioada inchisa pana la aceasta data inclusiv.",
    )

    def __str__(self):
        return self.name


class AuditEntry(models.Model):
    document = models.ForeignKey("documents.Document", null=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=30)
    label = models.CharField(max_length=100)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
