"""Un depozit virtual 1C pe firma (oglinda soldului din contabilitate), primul depozit real devine implicit,
conturile existente primesc valuta lei, iar miscarile de bani existente au suma in valuta egala cu lei."""
from django.db import migrations
from django.db.models import F


def forward(apps, schema_editor):
    Company = apps.get_model("core", "Company")
    Warehouse = apps.get_model("catalog", "Warehouse")
    MoneyAccount = apps.get_model("cash", "MoneyAccount")
    MoneyMove = apps.get_model("cash", "MoneyMove")
    for company in Company.objects.all():
        real = Warehouse.objects.filter(company=company, kind="real").order_by("id")
        if real.exists() and not real.filter(is_default=True).exists():
            first = real.first()
            first.is_default = True
            first.save(update_fields=["is_default"])
        if not Warehouse.objects.filter(company=company, kind="onec").exists():
            Warehouse.objects.create(company=company, name="Depozit 1C", kind="onec")
    for account in MoneyAccount.objects.all():
        if not account.currencies:
            account.currencies = ["MDL"]
            account.save(update_fields=["currencies"])
    MoneyMove.objects.filter(amount_currency__isnull=True).update(amount_currency=F("amount"))


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0014_warehouse_address_warehouse_is_default_and_more"),
        ("cash", "0003_moneyaccount_bank_name_moneyaccount_currencies_and_more"),
        ("core", "0005_company_accountant_company_contact_person_and_more"),
    ]
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
