from django.core.management.base import BaseCommand, CommandError

from accounts.audit import record
from core import deploy


class Command(BaseCommand):
    help = "Porneste publicarea de pe PC cu amprenta cheii (--hash) sau o opreste (--off). Cheia nu ajunge pe server."

    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group(required=True)
        group.add_argument("--hash", help=r"SHA-256 al cheii din %%USERPROFILE%%\.dm\deploy.key, dat de deploy\push.ps1 -NewKey")
        group.add_argument("--off", action="store_true")

    def handle(self, hash=None, off=False, **options):
        try:
            deploy.set_key_hash("" if off else hash)
        except ValueError as error:
            raise CommandError(str(error)) from None
        record("update", "Publicare de pe PC", "", "Publicare de pe PC", {"cheie": ["", "oprită" if off else "pornită"]})
        self.stdout.write("Publicarea de pe PC este oprita." if off else "Publicarea de pe PC este pornita.")
