from django.core.management.base import BaseCommand

from catalog.tools import serials_on_everywhere


class Command(BaseCommand):
    help = "Porneste evidenta pe serii la toate marfurile fara istoric de stoc. Fara --apply doar numara."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Face schimbarea; altfel doar arata cate produse ar fi atinse.")

    def handle(self, apply, **options):
        result = serials_on_everywhere(apply=apply)
        verb = "Pornit la" if apply else "S-ar porni la"
        self.stdout.write(f"{verb} {result['changed']} produse. Ramase fara serii, pentru ca au istoric de stoc: {result['with_history']}.")
