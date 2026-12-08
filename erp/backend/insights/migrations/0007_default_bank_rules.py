from django.db import migrations

# Regulile de baza, ca in procesarea ЗагрузкаИзExim din 1C. Se pot schimba sau dezactiva din DM.
DEFAULTS = [
    # (ordine, nume, sens, text, cu partener, cont, subconto, cod, subconto 2, cod 2)
    (100, "Comision bancar", "out", "comision", False, "713.1", "Затраты", "3/2/14/13", "ВидыДеятельности", "1"),
    (110, "Impozit reținut la sursa de plată", "out", "p102&impozit pe venitul retinut la sursa de plata", False, "534.7", "Налоги", "8/2/13", "", ""),
    (120, "TVA", "out", "p102&taxa pe valoarea adaugata", False, "534.2", "Налоги", "3", "", ""),
    (130, "Asigurare medicală", "out", "p102&prime de asigurare obligatorie de asistenta medicala", False, "533.3", "Налоги", "9/3", "", ""),
    (140, "Asigurări sociale (angajator)", "out", "p102&contributii de asigurari sociale de stat obligatorii virate de angajatori",
     False, "533.1", "Налоги", "9/11", "", ""),
    (150, "Contribuții individuale", "out", "p102&contributii individuale de asigurari sociale de stat obligatorii",
     False, "533.4", "Налоги", "9/12", "", ""),
    (160, "Impozit pe venit din salariu", "out", "p102&impozit pe venitul retinut din salariu", False, "534.7", "Налоги", "8/1", "", ""),
    (900, "Încasare de la partener", "in", "", True, "221.1", "", "", "", ""),
    (910, "Plată către partener", "out", "", True, "521.1", "", "", "", ""),
]


def create(apps, schema_editor):
    BankRule = apps.get_model("insights", "BankRule")
    Category = apps.get_model("cash", "Category")
    taxes = Category.objects.get_or_create(name="Impozite și taxe", defaults={"kind": "expense"})[0]
    # Regulile vechi (cuvinte -> articol de cheltuieli) erau doar pentru plati.
    BankRule.objects.filter(corr_account="").update(direction="out")
    for rule in BankRule.objects.filter(name="", category__isnull=False).select_related("category"):
        rule.name = rule.category.name[:120]
        rule.save(update_fields=["name"])
    for order, name, direction, words, with_partner, account, kind, code, kind2, code2 in DEFAULTS:
        if BankRule.objects.filter(name=name).exists():
            continue
        BankRule.objects.create(
            order=order, name=name, direction=direction, words=words, with_partner=with_partner, corr_account=account,
            sub_kind=kind, sub_code=code, sub2_kind=kind2, sub2_code=code2, category=taxes if kind == "Налоги" else None,
        )


class Migration(migrations.Migration):
    dependencies = [("insights", "0006_bank_rules"), ("cash", "0007_moneyaccount_onec_account_moneyaccount_onec_code")]
    operations = [migrations.RunPython(create, migrations.RunPython.noop)]
