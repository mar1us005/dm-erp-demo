from django.db import migrations


def allow(apps, schema_editor):
    """Contul bancar arata soldul bancii, care poate fi pe minus (overdraft); casa ramane fara sold negativ."""
    MoneyAccount = apps.get_model("cash", "MoneyAccount")
    MoneyAccount.objects.filter(kind="bank").update(allow_negative=True)


class Migration(migrations.Migration):
    dependencies = [("cash", "0008_account_balances")]
    operations = [migrations.RunPython(allow, migrations.RunPython.noop)]
