from django.core.management.base import BaseCommand

from insights.bnm import refresh


class Command(BaseCommand):
    help = "Descarca cursurile oficiale BNM pentru zilele lipsa (implicit ultimele 10)."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=10)

    def handle(self, *args, **options):
        self.stdout.write(f"Zile aduse: {refresh(days=options['days'])}")
