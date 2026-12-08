from django.apps import AppConfig


class CashConfig(AppConfig):
    name = "cash"

    def ready(self):
        from . import handlers  # noqa: F401
