from django.apps import AppConfig


class HubspotConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "integrations.hubspot"
    label = "hubspot"
    verbose_name = "Integración HubSpot"

    def ready(self):
        from . import signals  # noqa: F401
