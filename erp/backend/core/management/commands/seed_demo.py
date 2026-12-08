"""Date demonstrative. Nu creeaza utilizatori sau parole."""
from decimal import Decimal

from django.core.management.base import BaseCommand

from cash.models import Category, MoneyAccount
from catalog.models import Product, Warehouse
from core.models import Company
from partners.models import Partner


class Command(BaseCommand):
    help = "Creeaza o firma, un depozit, produse si parteneri demonstrativi."

    def handle(self, *args, **options):
        company, _ = Company.objects.get_or_create(name="Firma Demo")
        Warehouse.objects.get_or_create(company=company, name="Depozit central")
        Warehouse.objects.get_or_create(company=company, name="Magazin")
        MoneyAccount.objects.get_or_create(company=company, name="Casa", defaults={"is_default": True})
        MoneyAccount.objects.get_or_create(
            company=company, name="Banca", defaults={"kind": "bank", "allow_negative": True}
        )
        Category.objects.get_or_create(name="Chirie", defaults={"kind": "expense"})
        Category.objects.get_or_create(name="Alte venituri", defaults={"kind": "income"})
        Product.objects.get_or_create(
            code="MON-24", defaults={"name": "Monitor 24 inch", "sale_price": Decimal("2500")}
        )
        Product.objects.get_or_create(
            code="TAST-1", defaults={"name": "Tastatură USB", "sale_price": Decimal("250")}
        )
        Partner.objects.get_or_create(name="Furnizor Demo SRL", defaults={"city": "Chișinău"})
        Partner.objects.get_or_create(
            name="Client Demo SRL", defaults={"credit_limit": Decimal("50000")}
        )
        self.stdout.write(self.style.SUCCESS("Date demonstrative create."))
