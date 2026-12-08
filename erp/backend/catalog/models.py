from decimal import Decimal

from django.db import models


class ProductGroup(models.Model):
    name = models.CharField(max_length=100)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    # Exceptie: produsele din grupa (si subgrupe) nu pleaca in 1C.
    sync_1c = models.BooleanField(default=True)
    # Codul dosarului din 1C; gol pentru grupele facute doar in aplicatie.
    code_1c = models.CharField(max_length=50, blank=True, db_index=True)
    # Grupa se tine si ca dosar in 1C (eticheta „1C”); altfel e „doar DM”.
    in_1c = models.BooleanField(default=False)
    # Creata, redenumita sau mutata in DM: dosarul din 1C se actualizeaza la urmatoarea sincronizare.
    onec_dirty = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        """O grupa sincronizata noua sau schimbata (nume, parinte) asteapta sa plece in 1C."""
        if self.in_1c and "update_fields" not in kwargs:
            before = type(self).objects.filter(pk=self.pk).values("name", "parent_id", "in_1c").first() if self.pk else None
            changed = before is None or before != {"name": self.name, "parent_id": self.parent_id, "in_1c": True}
            if changed:
                self.onec_dirty = True
        super().save(*args, **kwargs)


class Unit(models.Model):
    """Unitatile de masura din 1C (ВидыЕдиницИзмерения). Se preiau la importul din 1C."""

    code = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=25)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class VatRate(models.Model):
    """Cotele TVA din 1C (СтавкиНДС)."""

    code = models.CharField(max_length=5, unique=True)
    name = models.CharField(max_length=25)
    rate = models.DecimalField(max_digits=5, decimal_places=2)

    class Meta:
        ordering = ["-rate", "code"]

    def __str__(self):
        return self.name


class Currency(models.Model):
    """Valutele din 1C (Валюты)."""

    code = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=50)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return self.name


class Product(models.Model):
    GOODS, SERVICE = "goods", "service"
    KINDS = [(GOODS, "Produs"), (SERVICE, "Serviciu")]

    group = models.ForeignKey(ProductGroup, null=True, blank=True, on_delete=models.SET_NULL)
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=250)
    name_ru = models.CharField(max_length=250, blank=True)
    barcode = models.CharField(max_length=50, blank=True)
    kind = models.CharField(max_length=10, choices=KINDS, default=GOODS)
    unit = models.CharField(max_length=25, default="buc")
    vat = models.ForeignKey(VatRate, null=True, blank=True, on_delete=models.PROTECT)
    vat_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("20"))
    currency = models.ForeignKey(Currency, null=True, blank=True, on_delete=models.PROTECT)
    sale_price = models.DecimalField(max_digits=18, decimal_places=4, default=Decimal("0"))
    tracks_serials = models.BooleanField(default=False)
    # Garantia in luni; gol inseamna fara garantie ("*"). Doar in aplicatie, 1C nu o cere.
    warranty_months = models.PositiveSmallIntegerField(null=True, blank=True, default=24)
    # Sub aceasta cantitate disponibila produsul apare in lista De comandat; gol = fara control.
    min_stock = models.DecimalField(max_digits=18, decimal_places=3, null=True, blank=True)
    # Exceptie: produsul ramane doar in aplicatie.
    sync_1c = models.BooleanField(default=True)
    disabled = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class PriceList(models.Model):
    """Grila de pret: Retail, B2B, Dealer. Pretul = cel fixat pe produs, altfel Retail minus reducerea grilei."""

    name = models.CharField(max_length=60, unique=True)
    discount = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0"))
    is_default = models.BooleanField(default=False)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.name


class ProductPrice(models.Model):
    price_list = models.ForeignKey(PriceList, on_delete=models.CASCADE, related_name="prices")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="list_prices")
    price = models.DecimalField(max_digits=18, decimal_places=2)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["price_list", "product"], name="uniq_list_price")]


class Warehouse(models.Model):
    """Depozitul. „Real”: aici se fac documentele. „Virtual 1C”: doar oglinda soldului din contabilitatea 1C,
    nu se alege in documente (fara evidenta dubla)."""

    REAL, ONEC = "real", "onec"
    KINDS = [(REAL, "Real (DM)"), (ONEC, "Virtual 1C")]

    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=4, choices=KINDS, default=REAL)
    responsible = models.CharField(max_length=100, blank=True)
    address = models.CharField(max_length=250, blank=True)
    is_default = models.BooleanField(default=False, help_text="Propus in documentele noi.")

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_default:
            Warehouse.objects.filter(company_id=self.company_id, is_default=True).exclude(pk=self.pk).update(is_default=False)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name
