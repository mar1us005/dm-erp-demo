from django.db import migrations


def attach(apps, schema_editor):
    """Incasarile create inainte de conturi trec intr-o casa implicita."""
    Document = apps.get_model("documents", "Document")
    MoneyAccount = apps.get_model("cash", "MoneyAccount")
    MoneyMove = apps.get_model("cash", "MoneyMove")
    docs = Document.objects.filter(doc_type="cash_in", money_account__isnull=True).exclude(status="draft")
    for doc in docs:
        account, _ = MoneyAccount.objects.get_or_create(
            company_id=doc.company_id, is_default=True, defaults={"name": "Casa"}
        )
        doc.money_account = account
        doc.save(update_fields=["money_account"])
        MoneyMove.objects.create(account=account, document=doc, date=doc.date, amount=doc.total)


class Migration(migrations.Migration):
    dependencies = [
        ("cash", "0001_initial"),
        ("documents", "0004_document_category_document_money_account_and_more"),
    ]

    operations = [migrations.RunPython(attach, migrations.RunPython.noop)]
