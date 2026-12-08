from django.db import models


class CurrencyRate(models.Model):
    """Cursul oficial BNM: lei pentru o unitate de valută, pe zi."""

    code = models.CharField(max_length=3)
    date = models.DateField()
    rate = models.DecimalField(max_digits=18, decimal_places=6)

    class Meta:
        ordering = ["-date", "code"]
        constraints = [models.UniqueConstraint(fields=["code", "date"], name="uniq_rate_day")]


class BankRate(models.Model):
    """Cursul de cumparare si de vanzare al unei banci sau case de schimb, pe zi (din tabelul public curs.md)."""

    date = models.DateField()
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=4)  # bank sau csv (casa de schimb)
    code = models.CharField(max_length=3)
    buy = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    sell = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    fetched_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "kind", "name", "code"]
        constraints = [models.UniqueConstraint(fields=["date", "name", "code"], name="uniq_bank_rate_day")]


class CompetitorUrl(models.Model):
    """O pagina de produs din lista publica (sitemap) a unui site concurent."""

    site = models.CharField(max_length=20)
    url = models.CharField(max_length=500, unique=True)
    slug = models.CharField(max_length=300)

    class Meta:
        indexes = [models.Index(fields=["site"])]


class CompetitorOffer(models.Model):
    """Pretul unui produs de-al nostru pe pagina unui concurent. state: new (necitita), auto (acelasi produs),
    doubt (de confirmat), other (alt produs), confirmed si refused (hotarate de om)."""

    product = models.ForeignKey("catalog.Product", on_delete=models.CASCADE, related_name="competitor_offers")
    site = models.CharField(max_length=20)
    url = models.CharField(max_length=500)
    name = models.CharField(max_length=250, blank=True)
    price = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, default="MDL")
    in_stock = models.BooleanField(default=True)
    state = models.CharField(max_length=10, default="new")
    gone = models.BooleanField(default=False)
    seen_at = models.DateTimeField(null=True, blank=True)
    # Ce trebuie stiut despre pret (de pilda: pretul afisat difera de cel din datele paginii).
    note = models.CharField(max_length=250, blank=True)
    # Schimbarile de pret si de stoc, cele mai vechi intai: [{"at", "price", "in_stock"}].
    history = models.JSONField(default=list, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["product", "url"], name="uniq_competitor_offer")]
