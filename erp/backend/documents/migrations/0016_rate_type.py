from django.db import migrations, models


def fill(apps, schema_editor):
    """Documentele in valuta de dinainte primesc tipul de curs pe care il aveau: cel ales din lista (pastrat in
    detalii), „scris de mana” sau cursul oficial."""
    Document = apps.get_model("documents", "Document")
    for doc in Document.objects.exclude(currency="MDL").exclude(currency="").iterator():
        source = (doc.details or {}).get("rate_source") or ""
        if doc.rate_manual:
            doc.rate_type = source if source and source != "manual" else "manual"
            doc.rate_manual = doc.rate_type == "manual"
        else:
            doc.rate_type = "bnm"
        doc.save(update_fields=["rate_type", "rate_manual"])


class Migration(migrations.Migration):
    dependencies = [("documents", "0015_file_menu")]

    operations = [
        migrations.AddField(model_name="document", name="rate_type", field=models.CharField(blank=True, default="", max_length=40)),
        migrations.RunPython(fill, migrations.RunPython.noop),
    ]
