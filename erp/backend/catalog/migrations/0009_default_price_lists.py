from django.db import migrations

LISTS = [("Retail", True, 0), ("B2B Standard", False, 1), ("Partener/Dealer", False, 2)]


def create(apps, schema_editor):
    PriceList = apps.get_model("catalog", "PriceList")
    for name, default, order in LISTS:
        PriceList.objects.get_or_create(name=name, defaults={"is_default": default, "order": order})


class Migration(migrations.Migration):
    dependencies = [("catalog", "0008_pricelist_productprice")]
    operations = [migrations.RunPython(create, migrations.RunPython.noop)]
