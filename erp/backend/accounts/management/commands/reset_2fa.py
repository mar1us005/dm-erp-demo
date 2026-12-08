from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError

from accounts.models import AccountSecurity
from accounts.sessions import close_sessions


class Command(BaseCommand):
    help = "Opreste verificarea in doi pasi si blocarea unui cont (telefon pierdut). Ruleaza doar pe server."

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, username, **options):
        user = User.objects.filter(username=username).first()
        if user is None:
            raise CommandError(f"Nu exista utilizatorul {username}.")
        AccountSecurity.objects.update_or_create(
            user=user, defaults={"totp_enabled": False, "totp_secret": "", "failed_logins": 0, "locked_until": None},
        )
        closed = close_sessions(user)
        self.stdout.write(f"{username}: verificarea in doi pasi este oprita, {closed} sesiuni inchise.")
