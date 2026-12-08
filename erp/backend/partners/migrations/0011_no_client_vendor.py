import hashlib
import json

from django.db import migrations


def _hash(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _payload(partner):
    """Amprenta partenerului trimisa in 1C, cum o calculeaza sync1c.services._partner dupa scoaterea bifelor."""
    data = {"name": partner.name, "fiscal_code": partner.fiscal_code, "vat_code": partner.vat_code, "address": partner.address, "iban": partner.iban}
    extra = {
        "kind": partner.kind if partner.kind != "organization" else "",
        "postal_address": partner.postal_address, "phone": partner.phone, "city": partner.city,
        "non_resident": partner.non_resident or "",
        "accounts": [[a.name, a.account, a.account2, a.bank.code_1c if a.bank else "", a.main] for a in partner.accounts.select_related("bank")],
    }
    data.update({key: value for key, value in extra.items() if value})
    return data


def keep_synced(apps, schema_editor):
    """Bifele Client/Furnizor ies din amprenta. Agentii deja sincronizati si neatinsi raman sincronizati:
    amprenta lor se recalculeaza, ca scoaterea bifelor sa nu ii retrimita pe toti in 1C."""
    Partner = apps.get_model("partners", "Partner")
    ExchangeItem = apps.get_model("sync1c", "ExchangeItem")
    partners = {partner.pk: partner for partner in Partner.objects.all()}
    for item in ExchangeItem.objects.filter(kind="partner", state="confirmed"):
        partner = partners.get(item.object_id)
        if partner is None:
            continue
        new = _payload(partner)
        old = {**new, "is_client": partner.is_client, "is_vendor": partner.is_vendor}
        if item.payload_hash == _hash(old):
            item.payload_hash = _hash(new)
            item.save(update_fields=["payload_hash"])


class Migration(migrations.Migration):
    dependencies = [("partners", "0010_contract"), ("sync1c", "0006_syncjob_params")]

    operations = [
        migrations.RunPython(keep_synced, migrations.RunPython.noop),
        migrations.RemoveField(model_name="partner", name="is_client"),
        migrations.RemoveField(model_name="partner", name="is_vendor"),
    ]
