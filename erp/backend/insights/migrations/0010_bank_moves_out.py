from django.db import migrations

# Ordinea conteaza: intai modelele spre care nu mai arata nimeni.
MODELS = ["OneCBankRow", "BankLineChange", "BankDay", "BankLine", "BankRule", "BankImport"]


class Migration(migrations.Migration):
    """Banca devine aplicatia `bank`. Tabelele doar isi schimba numele; datele raman neatinse."""

    dependencies = [("insights", "0009_onec_bank_rows")]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.AlterModelTable(name, f"bank_{name.lower()}") for name in MODELS],
            state_operations=[migrations.DeleteModel(name) for name in MODELS],
        )
    ]
