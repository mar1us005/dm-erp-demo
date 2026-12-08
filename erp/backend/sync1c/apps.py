from django.apps import AppConfig


class Sync1cConfig(AppConfig):
    name = "sync1c"

    def ready(self):
        from documents.registry import register_unpost_guard

        from .services import guard_unpost

        register_unpost_guard(guard_unpost)
