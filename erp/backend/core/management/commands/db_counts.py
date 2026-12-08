import json
from pathlib import Path

from django.apps import apps
from django.core.management.base import BaseCommand

SKIPPED = {"contenttypes.contenttype", "auth.permission", "sessions.session", "admin.logentry"}


def row_counts():
    models = (model for model in apps.get_models() if model._meta.label_lower not in SKIPPED)
    return {model._meta.label_lower: model.objects.count() for model in sorted(models, key=lambda item: item._meta.label_lower)}


class Command(BaseCommand):
    help = "Scrie numarul de randuri din fiecare tabel, pentru compararea a doua baze."

    def add_arguments(self, parser):
        parser.add_argument("--output", required=True)

    def handle(self, *args, **options):
        Path(options["output"]).write_text(json.dumps(row_counts(), indent=1), encoding="utf-8")
