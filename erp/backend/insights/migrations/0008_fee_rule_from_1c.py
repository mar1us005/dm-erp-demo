from django.db import migrations


def update(apps, schema_editor):
    """Proba pe copia 1C (10.11.2026): comisionul bancar e 713.9 cu Затраты 12/10 „Банковские услуги”, ca in regula
    contabilului; codul 3/2/14/13 din procesarea veche nu exista in baza."""
    BankRule = apps.get_model("insights", "BankRule")
    BankRule.objects.filter(name="Comision bancar", source="dm", corr_account="713.1", sub_code="3/2/14/13").update(
        corr_account="713.9", sub_kind="Затраты", sub_code="12/10", sub2_kind="", sub2_code="",
    )


class Migration(migrations.Migration):
    dependencies = [("insights", "0007_default_bank_rules")]
    operations = [migrations.RunPython(update, migrations.RunPython.noop)]
