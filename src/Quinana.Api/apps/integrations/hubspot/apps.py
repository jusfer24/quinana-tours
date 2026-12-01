from django.apps import AppConfig


class HubspotConfig(AppConfig):
    """Integración outbound Django → HubSpot (Contact, Deal y su asociación). Sin modelos propios."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "integrations.hubspot"
    label = "hubspot"
    verbose_name = "Integración HubSpot"
        