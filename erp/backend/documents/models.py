from decimal import Decimal

from django.db import models


class Document(models.Model):
    DRAFT, POSTED, PROTECTED = "draft", "posted", "protected"
    STATUSES = [(DRAFT, "Ciorna"), (POSTED, "Inregistrat"), (PROTECTED, "Protejat")]

    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    doc_type = models.CharField(max_length=30, db_index=True)
    number = models.CharField(max_length=30, blank=True)
    date = models.DateField(db_index=True)
    due_date = models.DateField(null=True, blank=True)
    partner = models.ForeignKey("partners.Partner", null=True, blank=True, on_delete=models.PROTECT)
    # Contractul partenerului (doar in DM). Pe „Numerar” documentul nu pleaca in 1C; pe „Bancă” pleaca simplu.
    contract = models.ForeignKey("partners.Contract", null=True, blank=True, on_delete=models.PROTECT, related_name="documents")
    warehouse = models.ForeignKey("catalog.Warehouse", null=True, blank=True, on_delete=models.PROTECT)
    to_warehouse = models.ForeignKey(
        "catalog.Warehouse", null=True, blank=True, on_delete=models.PROTECT, related_name="incoming_documents"
    )
    money_account = models.ForeignKey("cash.MoneyAccount", null=True, blank=True, on_delete=models.PROTECT)
    to_money_account = models.ForeignKey(
        "cash.MoneyAccount", null=True, blank=True, on_delete=models.PROTECT, related_name="incoming_documents"
    )
    category = models.ForeignKey("cash.Category", null=True, blank=True, on_delete=models.PROTECT)
    posted_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default=DRAFT)
    total = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0"))
    # Documentele de bani in valuta: suma in valuta si cursul zilei; total ramane in lei (pentru 1C si rapoarte).
    currency = models.CharField(max_length=3, default="MDL")
    amount_currency = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    rate = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    # Intrarea in valuta: preturile randurilor sunt in valuta, sumele (amount, vat_amount, total) in lei, la curs.
    # rate_manual = cursul a fost scris de mana; altfel e cursul oficial al zilei documentului.
    rate_manual = models.BooleanField(default=False)
    # Tipul de curs ales (insights/rate_types.py): bnm, maib_sell, deghest_buy, dealer_<agent>, manual. Gol in lei.
    rate_type = models.CharField(max_length=40, blank=True, default="")
    # Starea ciornei in fluxul de lucru: "" (la operator), "warehouse" (la depozit, se scaneaza seriile),
    # "scanned" (depozitarul a terminat). Vezi documents/flow.py.
    flow = models.CharField(max_length=12, blank=True, default="", db_index=True)
    vat_total = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0"))
    note = models.CharField(max_length=500, blank=True)
    paid = models.BooleanField(default=False)
    is_auto = models.BooleanField(default=False)
    source = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="derived")
    created_at = models.DateTimeField(auto_now_add=True)
    # Vanzatorul caruia i se atribuie vanzarea (bonusuri, rapoarte). Implicit cine a creat documentul.
    seller = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="sales")
    # Datele de pe filele „Date suplimentare” si „Document”, ca in TN: factura originala a furnizorului, transport,
    # delegatie, livrare. Cheile permise sunt in documents.details.
    details = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-date", "-id"]
        indexes = [
            models.Index(fields=["company", "doc_type", "date"], name="doc_journal_idx"),
            models.Index(fields=["status"], name="doc_status_idx"),
            models.Index(fields=["partner", "date"], name="doc_partner_idx"),
        ]

    def __str__(self):
        return f"{self.doc_type} {self.number or self.pk}"


class DocumentLine(models.Model):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT)
    qty = models.DecimalField(max_digits=18, decimal_places=3)
    book_qty = models.DecimalField(max_digits=18, decimal_places=3, null=True, blank=True)
    # Pretul este cu TVA inclus, ca in TN. amount = valoarea fara TVA (pentru 1C si e-Factura), vat_amount = TVA scos
    # din suma; totalul randului = amount + vat_amount.
    price = models.DecimalField(max_digits=18, decimal_places=4)
    vat_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0"))
    amount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0"))
    vat_amount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0"))
    discount = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0"))  # reducere, %
    note = models.CharField(max_length=200, blank=True, default="")
    places = models.PositiveIntegerField(null=True, blank=True)  # numarul de locuri (colete), „К.М.” in TN
    warranty_months = models.PositiveIntegerField(null=True, blank=True)  # gol = garantia produsului
    expiry_date = models.DateField(null=True, blank=True)  # valabil pana la, la intrare
    # Pe oferta si pe contul de plata: pretul de lista (din piata sau din fisa); pretul randului e pretul special.
    list_price = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    # La intrare: pretul de vanzare nou al produsului, pus la inregistrare.
    new_sale_price = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    # Contul contabil la care merge randul in 1C („СчетТМЦ”): 217.1 la marfa, 713.9 la un serviciu. Gol = contul
    # implicit de marfa de pe server.
    account = models.CharField(max_length=12, blank=True, default="")
    # La asamblare si dezasamblare: "consume" (iese din stoc) sau "produce" (intra in stoc).
    role = models.CharField(max_length=10, blank=True, default="")

    class Meta:
        ordering = ["id"]

    @property
    def gross(self):
        return self.amount + self.vat_amount

    @property
    def net_price(self):
        """Pretul unitar fara TVA, pentru 1C si e-Factura."""
        if self.qty and self.amount:
            return (self.amount / self.qty).quantize(Decimal("0.0001"))
        return (self.price * 100 / (100 + self.vat_rate)).quantize(Decimal("0.0001"))

    @property
    def serial_numbers(self):
        return [item.number for item in self.line_serials.all()]

    @property
    def serial_costs(self):
        return [item.cost for item in self.line_serials.all()]


class LineSerial(models.Model):
    line = models.ForeignKey(DocumentLine, on_delete=models.CASCADE, related_name="line_serials")
    number = models.CharField(max_length=100)
    # Costul acestei bucati, cu TVA, in valuta documentului (ca pretul randului). Gol = pretul randului. La intrare
    # fiecare serie intra cu costul ei; la reevaluare e costul nou.
    cost = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)

    class Meta:
        ordering = ["id"]


class Sequence(models.Model):
    company = models.ForeignKey("core.Company", on_delete=models.CASCADE)
    doc_type = models.CharField(max_length=30)
    last = models.PositiveIntegerField(default=0)
    # Gol = prefixul tipului de document (FAC, REC...).
    prefix = models.CharField(max_length=6, blank=True, default="")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "doc_type"], name="uniq_sequence")]
