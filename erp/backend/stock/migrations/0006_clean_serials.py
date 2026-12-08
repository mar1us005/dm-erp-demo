"""Seriile scrise inainte de regulile comune se aduc la aceeasi forma: fara spatii, cu litere mari.
O serie care ar deveni dublura alteia (acelasi produs, sau aceeasi numaratoare) ramane neschimbata."""
from django.db import migrations


def _clean(value):
    return "".join(str(value or "").split()).upper()


def clean_stored(apps, schema_editor=None):
    report = {"changed": 0, "skipped": 0}
    SerialNumber = apps.get_model("stock", "SerialNumber")
    for row in SerialNumber.objects.only("id", "number", "product_id").iterator():
        number = _clean(row.number)
        if number == row.number:
            continue
        if not number or SerialNumber.objects.filter(product_id=row.product_id, number=number).exists():
            report["skipped"] += 1
            continue
        SerialNumber.objects.filter(pk=row.pk).update(number=number)
        report["changed"] += 1

    LineSerial = apps.get_model("documents", "LineSerial")
    for row in LineSerial.objects.only("id", "number").iterator():
        number = _clean(row.number)
        if number and number != row.number:
            LineSerial.objects.filter(pk=row.pk).update(number=number)
            report["changed"] += 1

    CountSerial = apps.get_model("inventory", "CountSerial")
    for row in CountSerial.objects.only("id", "number", "key", "session_id").iterator():
        number = _clean(row.number)
        key = number.lower()
        if number == row.number and key == row.key:
            continue
        if not number or CountSerial.objects.filter(session_id=row.session_id, key=key).exclude(pk=row.pk).exists():
            report["skipped"] += 1
            continue
        CountSerial.objects.filter(pk=row.pk).update(number=number, key=key)
        report["changed"] += 1

    CountNote = apps.get_model("inventory", "CountNote")
    for row in CountNote.objects.exclude(serial="").only("id", "serial").iterator():
        if _clean(row.serial) != row.serial:
            CountNote.objects.filter(pk=row.pk).update(serial=_clean(row.serial))
    return report


class Migration(migrations.Migration):
    dependencies = [
        ("stock", "0005_vat_inclusive"),
        ("documents", "0014_flow"),
        ("inventory", "0001_initial"),
    ]

    operations = [migrations.RunPython(clean_stored, migrations.RunPython.noop)]
