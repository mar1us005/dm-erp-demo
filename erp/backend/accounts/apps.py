from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = "accounts"
    verbose_name = "Conturi si securitate"

    def ready(self):
        from .audit import connect

        connect()
