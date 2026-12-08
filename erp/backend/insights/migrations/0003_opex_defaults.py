from django.db import migrations

# Articolele OPEX din cerinte si cuvintele dupa care se recunosc in extras.
DEFAULTS = [
    ("Chirie", "chirie|chiria|arenda|аренда"),
    ("Comisioane și dobânzi bancare", "comision|comisie|deservire|dobanda|dobânda|dobânzi|credit|комиссия|процент"),
    ("Utilități", "energie|electric|apa|apă|gaz|termoenergie|internet|telefon|utilit"),
    ("Logistică", "transport|livrare|curier|logistic|nova poshta|dhl|fedex"),
    ("Salarii", "salariu|salarii|зарплата"),
    ("Alte cheltuieli", ""),
]


def create(apps, schema_editor):
    Category = apps.get_model("cash", "Category")
    BankRule = apps.get_model("insights", "BankRule")
    for order, (name, words) in enumerate(DEFAULTS):
        category, _ = Category.objects.get_or_create(name=name, defaults={"kind": "expense"})
        if words and not BankRule.objects.filter(category=category).exists():
            BankRule.objects.create(words=words, category=category, order=order)


class Migration(migrations.Migration):
    dependencies = [("insights", "0002_bank"), ("cash", "0002_existing_receipts")]
    operations = [migrations.RunPython(create, migrations.RunPython.noop)]
