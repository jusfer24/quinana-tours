from crm.notificadores import NotificadorCotizaciones
from tours.models import LeadCotizacion

from . import inmediato


# SOLID (D): el detalle (HubSpot) depende de la abstracción del CRM, no al revés; se registra en HubspotConfig.ready().
# Antes: este código vivía en crm/services.py como _reencolar_para_hubspot; ver docs/principios-solid-d.md (D.1)
class NotificadorHubSpot(NotificadorCotizaciones):
    """El envío va en un hilo tras el commit: el panel no espera a HubSpot."""

    def cotizacion_cambiada(self, lead):
        # update() para no pisar update_fields ni una sincronización en curso.
        LeadCotizacion.objects.filter(pk=lead.pk).update(
            estado_sincronizacion=LeadCotizacion.EstadoSincronizacion.PENDIENTE
        )
        inmediato.enviar_lead(lead)
