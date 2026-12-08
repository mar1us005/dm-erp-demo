import django.db.models.deletion
from django.db import migrations, models
from django.db.models import F


def fill(apps, schema_editor):
    Lot = apps.get_model("stock", "Lot")
    Serial = apps.get_model("stock", "SerialNumber")
    Lot.objects.update(age_date=F("date"), receipt=F("document"))
    Serial.objects.update(origin_lot=F("lot"))


class Migration(migrations.Migration):
    dependencies = [
        ("documents", "0002_document_due_date_lineserial"),
        ("stock", "0002_serialnumber"),
    ]

    operations = [
        migrations.AlterModelOptions(name="lot", options={"ordering": ["age_date", "id"]}),
        migrations.AddField(model_name="lot", name="age_date", field=models.DateField(null=True)),
        migrations.AddField(
            model_name="lot",
            name="receipt",
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="root_lots", to="documents.document",
            ),
        ),
        migrations.AddField(
            model_name="lot",
            name="origin_lot",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.CASCADE,
                related_name="derived", to="stock.lot",
            ),
        ),
        migrations.AddField(
            model_name="serialnumber",
            name="origin_lot",
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.CASCADE,
                related_name="origin_serials", to="stock.lot",
            ),
        ),
        migrations.RunPython(fill, migrations.RunPython.noop),
        migrations.AlterField(model_name="lot", name="age_date", field=models.DateField()),
        migrations.AlterField(
            model_name="lot",
            name="receipt",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT, related_name="root_lots", to="documents.document"
            ),
        ),
        migrations.AlterField(
            model_name="serialnumber",
            name="origin_lot",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE, related_name="origin_serials", to="stock.lot"
            ),
        ),
    ]
