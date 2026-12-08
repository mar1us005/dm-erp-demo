from django.core.management.base import BaseCommand

from partners.services import default_contracts_everywhere


class Command(BaseCommand):
    help = "Adauga agentilor existenti contractele implicite care le lipsesc (Banca si Cash). Fara --apply doar numara."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Face schimbarea; altfel doar arata cate contracte ar fi adaugate.")

    def handle(self, apply, **options):
        counts = default_contracts_everywhere(apply=apply)
        verb = "Adaugate" if apply else "S-ar adauga"
        self.stdout.write(f"{verb}: {counts['bank']} contracte de banca si {counts['cash']} contracte Cash.")
