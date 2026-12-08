import django.db.models.deletion
from django.db import migrations, models
from django.db.models import F


def fill(apps, schema_editor):
    Document = apps.get_model("documents", "Document")
    Document.objects.exclude(status="draft").update(posted_at=F("created_at"))


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0004_productgroup_product_group"),
        ("documents", "0002_document_due_date_lineserial"),
    ]

    operations = [
        migrations.AddField(
            model_name="document",
            name="posted_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="document",
            name="to_warehouse",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="incoming_documents", to="catalog.warehouse",
            ),
        ),
        migrations.RunPython(fill, migrations.RunPython.noop),
    ]
