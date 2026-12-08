from django.apps import AppConfig


class RevaluationConfig(AppConfig):
    name = "revaluation"

    def ready(self):
        from . import handlers  # noqa: F401
