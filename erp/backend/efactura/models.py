from django.db import models

INVOICE_STATUSES = {
    0: "Ciornă în e-Factura",
    1: "Semnat de furnizor",
    2: "Refuzat de cumpărător",
    3: "Acceptat de cumpărător",
    5: "Anulat de furnizor",
    6: "Arhivat",
    7: "Trimis la cumpărător",
    8: "Semnat de cumpărător",
    10: "Transportat",
}
CLOSED_STATUSES = (2, 5)


class EInvoice(models.Model):
    """Legatura dintre o factura si inregistrarea ei in SIA e-Factura."""

    document = models.OneToOneField("documents.Document", on_delete=models.CASCADE, related_name="einvoice")
    state = models.CharField(max_length=10)  # sent sau error
    api_id = models.CharField(max_length=60)
    seria = models.CharField(max_length=10, blank=True)
    number = models.CharField(max_length=20, blank=True)
    invoice_status = models.IntegerField(null=True, blank=True)
    message = models.CharField(max_length=500, blank=True)
    xml = models.TextField(blank=True)
    qr_image = models.TextField(blank=True)  # Imaginea primita de la SFS, in Base64.
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def is_active(self):
        return self.state == "sent" and self.invoice_status not in CLOSED_STATUSES

    @property
    def qr_source(self):
        if not self.qr_image:
            return ""
        kinds = {"iVBOR": "png", "/9j/": "jpeg", "Qk": "bmp", "R0lG": "gif"}
        kind = next((name for start, name in kinds.items() if self.qr_image.startswith(start)), "png")
        return f"data:image/{kind};base64,{self.qr_image}"

    @property
    def status_label(self):
        if self.state == "error":
            return "Eroare la trimitere"
        return INVOICE_STATUSES.get(self.invoice_status, "Trimisă, așteaptă semnarea în portal")


class IncomingInvoice(models.Model):
    """Factura primita de la furnizor, de verificat inainte de intrarea in stoc."""

    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    seria = models.CharField(max_length=10)
    number = models.CharField(max_length=20)
    issued_on = models.DateField(null=True, blank=True)
    supplier_idno = models.CharField(max_length=20)
    supplier_name = models.CharField(max_length=200, blank=True)
    total = models.DecimalField(max_digits=18, decimal_places=2)
    vat_total = models.DecimalField(max_digits=18, decimal_places=2)
    xml = models.TextField()
    receipt = models.ForeignKey("documents.Document", null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-issued_on", "-id"]
        constraints = [models.UniqueConstraint(fields=["company", "seria", "number"], name="uniq_incoming")]


class IncomingLine(models.Model):
    invoice = models.ForeignKey(IncomingInvoice, on_delete=models.CASCADE, related_name="lines")
    code = models.CharField(max_length=60, blank=True)
    name = models.CharField(max_length=250)
    unit = models.CharField(max_length=20, blank=True)
    qty = models.DecimalField(max_digits=18, decimal_places=3)
    price = models.DecimalField(max_digits=18, decimal_places=4)
    vat_rate = models.DecimalField(max_digits=5, decimal_places=2)
    product = models.ForeignKey("catalog.Product", null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["id"]


class SupplierProduct(models.Model):
    """Tine minte ce produs intern corespunde articolului furnizorului."""

    partner = models.ForeignKey("partners.Partner", on_delete=models.CASCADE)
    code = models.CharField(max_length=60, blank=True)
    name = models.CharField(max_length=250)
    product = models.ForeignKey("catalog.Product", on_delete=models.CASCADE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["partner", "code", "name"], name="uniq_supplier_product")]


class RefusedMatch(models.Model):
    """Produsul propus pentru un articol al furnizorului si refuzat de om: nu se mai propune pentru acel articol."""

    supplier_idno = models.CharField(max_length=20)
    name = models.CharField(max_length=250)
    product = models.ForeignKey("catalog.Product", on_delete=models.CASCADE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["supplier_idno", "name", "product"], name="uniq_refused_match")]
