from django.db import migrations


def iban_to_accounts(apps, schema_editor):
    """IBAN-ul vechi devine contul principal; tipul se deduce din codul fiscal (IDNP incepe cu 2)."""
    Partner = apps.get_model("partners", "Partner")
    BankAccount = apps.get_model("partners", "BankAccount")
    for partner in Partner.objects.all():
        code = partner.fiscal_code or ""
        if len(code) == 13 and code.isdigit() and code.startswith("2"):
            partner.kind = "person"
            partner.save(update_fields=["kind"])
        if partner.iban and not BankAccount.objects.filter(partner=partner).exists():
            BankAccount.objects.create(partner=partner, name=f"{partner.name[:46]} 1", account=partner.iban, main=True)


class Migration(migrations.Migration):
    dependencies = [("partners", "0008_card_like_1c")]
    operations = [migrations.RunPython(iban_to_accounts, migrations.RunPython.noop)]
