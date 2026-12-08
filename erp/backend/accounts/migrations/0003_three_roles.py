from django.db import migrations

# Raman trei roluri: administrator, operator, depozitar. Vanzatorii devin operatori, iar rolul vechi „Depozit”
# devine depozitar. Contabilul si directorul nu se schimba singuri: le hotaraste administratorul.
MOVES = {"seller": "operator", "warehouse": "storekeeper"}


def move(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    for old, new in MOVES.items():
        source = Group.objects.filter(name=old).first()
        if source is None:
            continue
        target, _ = Group.objects.get_or_create(name=new)
        for user in source.user_set.all():
            user.groups.remove(source)
            user.groups.add(target)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0002_display_preference"), ("auth", "0012_alter_user_first_name_max_length")]
    operations = [migrations.RunPython(move, migrations.RunPython.noop)]
