from django.db import migrations


def fill(apps, schema_editor):
    """Intrarile deja create din e-Factura primesc datele facturii furnizorului (serie, numar, data, sume)."""
    Incoming = apps.get_model("efactura", "IncomingInvoice")
    for item in Incoming.objects.filter(receipt__isnull=False).select_related("receipt"):
        doc = item.receipt
        details = dict(doc.details or {})
        if details.get("original_number"):
            continue
        details.update({
            "original_kind": "invoice", "original_series": item.seria, "original_number": item.number,
            "original_total": f"{item.total:.2f}", "original_vat": f"{item.vat_total:.2f}",
        })
        if item.issued_on:
            details["original_date"] = item.issued_on.isoformat()
        doc.details = details
        doc.save(update_fields=["details"])


class Migration(migrations.Migration):
    dependencies = [("efactura", "0002_einvoice_qr"), ("documents", "0012_rate_manual")]
    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
