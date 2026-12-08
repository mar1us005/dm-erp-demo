from django.apps import AppConfig


class AssemblyConfig(AppConfig):
    name = "assembly"
    verbose_name = "Asamblare"

    def ready(self):
        from . import handlers  # noqa: F401
