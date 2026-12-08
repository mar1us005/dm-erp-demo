from django.db import migrations


def mark(apps, schema_editor):
    """Grupele aduse deja din 1C (au cod de dosar) sunt sincronizate si la zi."""
    apps.get_model("catalog", "ProductGroup").objects.exclude(code_1c="").update(in_1c=True, onec_dirty=False)


class Migration(migrations.Migration):
    dependencies = [("catalog", "0012_group_in_1c")]
    operations = [migrations.RunPython(mark, migrations.RunPython.noop)]
