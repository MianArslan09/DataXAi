from django.apps import AppConfig


class SubmissionsConfig(AppConfig):
    """File submissions and their processing executions (api-10a-v1).

    This app is the browser-facing front door to the accepted ETL. It calls only
    the ETL's public services and never changes ETL models or migrations.
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "submissions"

    def ready(self):
        from . import checks  # noqa: F401  (registers the settings checks)
