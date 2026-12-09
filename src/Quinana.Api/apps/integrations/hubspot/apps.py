from django.apps import AppConfig


class HubspotConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "integrations.hubspot"
    label = "hubspot"
    verbose_name = "Integración HubSpot"

    def ready(self):
        from crm import notificadores
        from . import signals  # noqa: F401
        from .notificador import NotificadorHubSpot

        # SOLID (D): aquí se "enchufa" HubSpot al CRM; quitar esta línea deja el CRM funcionando sin integración.
        notificadores.registrar(NotificadorHubSpot())
