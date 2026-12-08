"""Banca: regulile contabile, extrasele, zilele si ce s-a citit din 1C."""
from django.db import models


class BankRule(models.Model):
    """Regula contabila pentru randurile din extras, ca „КБ_НастройкаОперации” din 1C, dar cu mai multe conditii.

    Regulile se incearca de sus in jos; fiecare regula potrivita completeaza doar ce a ramas necompletat
    (contul 1C, subconto-urile, articolul, partenerul, contractul). Conditiile goale nu conteaza."""

    ANY, IN, OUT = "", "in", "out"
    DIRECTIONS = [(ANY, "Oricare"), (IN, "Intrare"), (OUT, "Ieșire")]
    DM, ONEC, LEARNED = "dm", "1c", "learned"

    name = models.CharField(max_length=120, blank=True)
    active = models.BooleanField(default=True)
    order = models.PositiveSmallIntegerField(default=500)
    source = models.CharField(max_length=10, default=DM)
    # Conditii
    direction = models.CharField(max_length=3, choices=DIRECTIONS, blank=True, default=ANY)
    account = models.ForeignKey("cash.MoneyAccount", null=True, blank=True, on_delete=models.CASCADE)
    words = models.CharField(max_length=300, blank=True, help_text="Text din destinatie: a|b = oricare, a&b = toate.")
    fiscal_code = models.CharField(max_length=20, blank=True)
    iban = models.CharField(max_length=34, blank=True)
    partner = models.ForeignKey("partners.Partner", null=True, blank=True, on_delete=models.CASCADE, related_name="bank_rules")
    with_partner = models.BooleanField(default=False, help_text="Doar daca randul are deja partener.")
    amount_min = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    amount_max = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    # Rezultat
    corr_account = models.CharField(max_length=20, blank=True)
    sub_kind = models.CharField(max_length=30, blank=True)
    sub_code = models.CharField(max_length=30, blank=True)
    sub2_kind = models.CharField(max_length=30, blank=True)
    sub2_code = models.CharField(max_length=30, blank=True)
    cashflow_code = models.CharField(max_length=30, blank=True, help_text="Articolul ДенежныеСредства din 1C.")
    category = models.ForeignKey("cash.Category", null=True, blank=True, on_delete=models.SET_NULL)
    set_partner = models.ForeignKey("partners.Partner", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    contract = models.ForeignKey("partners.Contract", null=True, blank=True, on_delete=models.SET_NULL)
    transfer = models.BooleanField(default=False, help_text="Transfer intre conturile proprii.")

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.name or self.words or f"Regula {self.pk}"


class BankImport(models.Model):
    account = models.ForeignKey("cash.MoneyAccount", on_delete=models.PROTECT)
    filename = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-id"]


class BankLine(models.Model):
    """Un rand din extras. Suma pozitiva intra in cont, negativa iese."""

    NEW, READY, POSTED, IGNORED = "new", "ready", "posted", "ignored"

    bank_import = models.ForeignKey(BankImport, on_delete=models.CASCADE, related_name="lines")
    date = models.DateField()
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    counterparty = models.CharField(max_length=200, blank=True)
    fiscal_code = models.CharField(max_length=20, blank=True)
    iban = models.CharField(max_length=34, blank=True)
    purpose = models.CharField(max_length=500, blank=True)
    fingerprint = models.CharField(max_length=64, unique=True)
    partner = models.ForeignKey("partners.Partner", null=True, blank=True, on_delete=models.SET_NULL)
    category = models.ForeignKey("cash.Category", null=True, blank=True, on_delete=models.SET_NULL)
    document = models.ForeignKey("documents.Document", null=True, blank=True, on_delete=models.SET_NULL)
    state = models.CharField(max_length=10, default=NEW)
    # Din banca: numarul ordinului de plata si identificatorul tranzactiei (maib).
    number = models.CharField(max_length=30, blank=True)
    transaction_id = models.CharField(max_length=64, blank=True)
    contract = models.ForeignKey("partners.Contract", null=True, blank=True, on_delete=models.SET_NULL)
    # Contul corespondent in 1C (221.1 clienti, 521.1 furnizori, 713.9 comisioane...), ca in incarcarea din 1C.
    corr_account = models.CharField(max_length=20, blank=True)
    # Subconto-ul din 1C cand nu e partenerul: Затраты 12/10 la comisioane, Налоги 3 la TVA...
    sub_kind = models.CharField(max_length=30, blank=True)
    sub_code = models.CharField(max_length=30, blank=True)
    sub2_kind = models.CharField(max_length=30, blank=True)
    sub2_code = models.CharField(max_length=30, blank=True)
    # Starea in 1C: "" netrimis, "in1c" e acolo la fel, "diff" e acolo altfel.
    onec_state = models.CharField(max_length=10, blank=True)
    onec_doc = models.CharField(max_length=30, blank=True)
    cashflow_code = models.CharField(max_length=30, blank=True)
    rule = models.ForeignKey(BankRule, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # Factura (sau intrarea) achitata prin acest rand.
    invoice = models.ForeignKey("documents.Document", null=True, blank=True, on_delete=models.SET_NULL, related_name="bank_lines")
    # Transfer intre conturile proprii: randul pereche din celalalt cont.
    transfer = models.BooleanField(default=False)
    pair = models.OneToOneField("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        # Perechea transferului se leaga in ambele sensuri.
        if self.pair_id:
            BankLine.objects.filter(pk=self.pair_id, pair__isnull=True).exclude(pk=self.pk).update(pair=self.pk)

    class Meta:
        ordering = ["date", "id"]


class BankDay(models.Model):
    """Soldul unei zile dintr-un cont, asa cum l-a dat banca. Jurnalul de banca are un rand pe zi si pe cont."""

    account = models.ForeignKey("cash.MoneyAccount", on_delete=models.CASCADE, related_name="bank_days")
    date = models.DateField()
    opening = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    closing = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    fetched_at = models.DateTimeField(auto_now=True)
    # Ce e in 1C pentru aceeasi zi si acelasi cont, citit de agent.
    onec_doc = models.CharField(max_length=30, blank=True)
    onec_in = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    onec_out = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    onec_closing = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    onec_read_at = models.DateTimeField(null=True, blank=True)
    # Ziua trimisa in 1C cu soldurile egale se inchide; o schimbare cere „Redeschide ziua”.
    locked = models.BooleanField(default=False)
    locked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-date", "account_id"]
        constraints = [models.UniqueConstraint(fields=["account", "date"], name="one_bank_day")]


class BankLineChange(models.Model):
    """Istoricul unui rand din extras: cine a schimbat ce si cand."""

    line = models.ForeignKey(BankLine, on_delete=models.CASCADE, related_name="changes")
    user = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL)
    field = models.CharField(max_length=30)
    old = models.CharField(max_length=200, blank=True)
    new = models.CharField(max_length=200, blank=True)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at", "-id"]


class OneCBankRow(models.Model):
    """Un rand din extrasul 1C care nu are pereche in DM: introdus direct in 1C sau incarcat cu procesarea veche."""

    account = models.ForeignKey("cash.MoneyAccount", on_delete=models.CASCADE, related_name="onec_rows")
    date = models.DateField()
    onec_doc = models.CharField(max_length=30, blank=True)
    number = models.CharField(max_length=40, blank=True)
    corr_account = models.CharField(max_length=20, blank=True)
    partner_code = models.CharField(max_length=50, blank=True)
    partner_name = models.CharField(max_length=200, blank=True)
    fiscal_code = models.CharField(max_length=20, blank=True)
    amount = models.DecimalField(max_digits=18, decimal_places=2, help_text="Pozitiv intra, negativ iese.")
    comment = models.CharField(max_length=300, blank=True)
    # Fara numar de plata: scris de mana in 1C; cu numar: adus din banca de procesarea veche.
    manual = models.BooleanField(default=False)
    line = models.OneToOneField(BankLine, null=True, blank=True, on_delete=models.SET_NULL, related_name="onec_row")
    read_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "id"]


class Cutover(models.Model):
    """Ziua de la care banca firmei se tine in DM. Inaintea ei extrasele au ramas in 1C."""

    company = models.OneToOneField("core.Company", on_delete=models.CASCADE, related_name="bank_cutover")
    day = models.DateField()
    # De unde s-au luat soldurile initiale ale conturilor: "onec" sau "bank".
    source = models.CharField(max_length=10, default="onec")
    set_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL)
    set_at = models.DateTimeField(auto_now=True)
