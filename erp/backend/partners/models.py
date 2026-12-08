from django.db import models


class PartnerGroup(models.Model):
    name = models.CharField(max_length=100)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    code_1c = models.CharField(max_length=50, blank=True, db_index=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Partner(models.Model):
    """Clientul sau furnizorul, cu aceleasi date ca fisa de contragent din 1C."""

    ORGANIZATION, PERSON = "organization", "person"
    KINDS = [(ORGANIZATION, "Organizație"), (PERSON, "Persoană fizică")]

    group = models.ForeignKey(PartnerGroup, null=True, blank=True, on_delete=models.SET_NULL)
    kind = models.CharField(max_length=12, choices=KINDS, default=ORGANIZATION)
    name = models.CharField(max_length=200)
    fiscal_code = models.CharField(max_length=20, blank=True)
    vat_code = models.CharField(max_length=20, blank=True)
    iban = models.CharField(max_length=34, blank=True)
    blocked = models.BooleanField(default=False)
    disabled = models.BooleanField(default=False, help_text="Inactiv: nu se mai alege in documente, istoria ramane.")
    price_list = models.ForeignKey("catalog.PriceList", null=True, blank=True, on_delete=models.SET_NULL)
    credit_limit = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True, help_text="Gol = fara control de credit."
    )
    address = models.CharField(max_length=250, blank=True)
    postal_address = models.CharField(max_length=250, blank=True)
    city = models.CharField(max_length=60, blank=True)
    phone = models.CharField(max_length=50, blank=True)
    email = models.EmailField(blank=True)
    # Nerezidentii (furnizorii din afara Moldovei) au alt regim de TVA in 1C.
    non_resident = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class PartnerContact(models.Model):
    """Persoana de contact la client sau furnizor."""

    partner = models.ForeignKey(Partner, on_delete=models.CASCADE, related_name="contacts")
    name = models.CharField(max_length=120)
    role = models.CharField(max_length=80, blank=True)
    phone = models.CharField(max_length=50, blank=True)
    email = models.EmailField(blank=True)

    class Meta:
        ordering = ["name"]


class PartnerNote(models.Model):
    """O nota de comunicare cu clientul: apel, intalnire, mesaj. Inlocuieste cardurile din Trello."""

    KINDS = [("call", "Apel"), ("meeting", "Întâlnire"), ("message", "Mesaj"), ("note", "Notă")]

    partner = models.ForeignKey(Partner, on_delete=models.CASCADE, related_name="notes")
    kind = models.CharField(max_length=10, choices=KINDS, default="note")
    text = models.TextField()
    author = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]


class Bank(models.Model):
    """Bancile din catalogul 1C (Банки); se preiau la sincronizare."""

    name = models.CharField(max_length=100)
    bic = models.CharField(max_length=12, blank=True)
    swift = models.CharField(max_length=15, blank=True)
    address = models.CharField(max_length=100, blank=True)
    # Coloanele listei de alegere a bancii din 1C: BRANCH, МФО (codul) cu КоррСчет, denumirea cu adresa, SWIFT cu ACC.
    corr_account = models.CharField(max_length=15, blank=True)
    branch = models.CharField(max_length=12, blank=True)
    acc = models.CharField(max_length=15, blank=True)
    code_1c = models.CharField(max_length=10, blank=True, db_index=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class BankAccount(models.Model):
    """Contul bancar al partenerului (Расчетные счета in 1C). Unul singur e principal."""

    partner = models.ForeignKey(Partner, on_delete=models.CASCADE, related_name="accounts")
    name = models.CharField(max_length=50)
    account = models.CharField(max_length=34)
    account2 = models.CharField(max_length=34, blank=True)
    bank = models.ForeignKey(Bank, null=True, blank=True, on_delete=models.SET_NULL)
    main = models.BooleanField(default=False)
    code_1c = models.CharField(max_length=5, blank=True)

    class Meta:
        ordering = ["-main", "id"]

    def __str__(self):
        return f"{self.name}: {self.account}"


class Contract(models.Model):
    """Contractul cu partenerul. „Bancă” se tine si in 1C (catalogul Договора), „Numerar” doar in DM.
    Valuta e doar pentru rapoarte: documentele si 1C raman in lei, iar raportul in valuta se calculeaza
    cu cursul agentului (dupa verificarea lunara) sau, pana atunci, cu cursul BNM."""

    BANK, CASH = "bank", "cash"
    KINDS = [(BANK, "Bancă"), (CASH, "Numerar")]
    CURRENCIES = [("MDL", "Lei"), ("USD", "USD"), ("EUR", "EUR")]

    partner = models.ForeignKey(Partner, on_delete=models.CASCADE, related_name="contracts")
    kind = models.CharField(max_length=4, choices=KINDS, default=BANK)
    name = models.CharField(max_length=100)
    number = models.CharField(max_length=30, blank=True)
    currency = models.CharField(max_length=3, choices=CURRENCIES, default="MDL")
    signed = models.DateField(null=True, blank=True)
    ends = models.DateField(null=True, blank=True)
    payment_days = models.PositiveSmallIntegerField(null=True, blank=True)
    is_main = models.BooleanField(default=False)
    closed = models.BooleanField(default=False)
    note = models.CharField(max_length=250, blank=True)
    code_1c = models.CharField(max_length=20, blank=True)

    class Meta:
        ordering = ["-is_main", "name"]

    def __str__(self):
        return f"{self.name} ({self.currency})"

    def save(self, *args, **kwargs):
        # Un singur contract principal pe partener.
        super().save(*args, **kwargs)
        if self.is_main:
            Contract.objects.filter(partner=self.partner, is_main=True).exclude(pk=self.pk).update(is_main=False)
