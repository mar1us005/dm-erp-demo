from django.db import models
from django.db.models import Q


class Category(models.Model):
    """Articol de venituri sau cheltuieli."""

    KINDS = [("income", "Venit"), ("expense", "Cheltuială")]

    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=10, choices=KINDS)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class MoneyAccount(models.Model):
    KINDS = [("cash", "Casă"), ("bank", "Bancă")]

    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=10, choices=KINDS, default="cash")
    iban = models.CharField(max_length=34, blank=True)
    bank_name = models.CharField(max_length=100, blank=True)
    bank_ref = models.CharField(max_length=34, blank=True, help_text="Numarul contului in maib business, pentru extrase.")
    # Grupa contului in maib: Operational (cont curent) sau Card. Cardurile nu au IBAN si se leaga dupa numar.
    bank_group = models.CharField(max_length=12, blank=True, default="Operational")
    # Ultimele cifre ale cardurilor legate de cont (maib are contul de card si in lista conturilor curente).
    card_pan = models.CharField(max_length=40, blank=True)
    # Legatura cu 1C: contul contabil (242.1...) si codul din Справочник.РасчетныеСчетаФирмы (gasit dupa IBAN).
    onec_account = models.CharField(max_length=20, blank=True)
    onec_code = models.CharField(max_length=10, blank=True)
    # Ultimele solduri citite: din banca (maib) si din contabilitatea 1C, la momentul citirii.
    bank_balance = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    bank_balance_at = models.DateTimeField(null=True, blank=True)
    onec_balance = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    onec_balance_at = models.DateTimeField(null=True, blank=True)

    @property
    def is_card(self):
        return bool(self.card_pan) or self.bank_group == "Card"
    # Contul bancar are o singura valuta; casa poate tine mai multe deodata (lei, USD, EUR).
    currencies = models.JSONField(default=list, blank=True)
    is_default = models.BooleanField(default=False, help_text="Contul folosit când o factură se marchează plătită.")
    allow_negative = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["company"], condition=Q(is_default=True), name="one_default_account")
        ]

    def __str__(self):
        return self.name

    @property
    def currency_list(self):
        return list(self.currencies) or ["MDL"]

    def save(self, *args, **kwargs):
        # Un singur cont implicit pe firma: noul implicit il inlocuieste pe cel vechi.
        if self.is_default:
            MoneyAccount.objects.filter(company_id=self.company_id, is_default=True).exclude(pk=self.pk).update(is_default=False)
        super().save(*args, **kwargs)


class MoneyMove(models.Model):
    """Registru de bani. Intrarile sunt pozitive, iesirile negative."""

    account = models.ForeignKey(MoneyAccount, on_delete=models.PROTECT)
    document = models.ForeignKey("documents.Document", on_delete=models.PROTECT)
    date = models.DateField()
    amount = models.DecimalField(max_digits=18, decimal_places=2, help_text="In lei.")
    currency = models.CharField(max_length=3, default="MDL")
    amount_currency = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["account", "date"])]
