from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.releases import signature_is_valid


class Command(BaseCommand):
    help = "Verifica semnatura unui pachet de actualizare. Iesire 0 doar daca semnatura e buna."

    def add_arguments(self, parser):
        parser.add_argument("package")
        parser.add_argument("signature")

    def handle(self, package, signature, **options):
        text = Path(signature).read_text(encoding="ascii").strip() if Path(signature).is_file() else ""
        if not signature_is_valid(package, text):
            raise CommandError("Semnatura pachetului nu este valida.")
        self.stdout.write("Semnatura este valida.")
