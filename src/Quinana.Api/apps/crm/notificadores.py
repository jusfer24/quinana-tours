from abc import ABC, abstractmethod


# SOLID (D): el CRM define qué necesita (avisar que una cotización cambió) y el detalle (HubSpot) se adapta a este contrato.
# Antes: crm/services.py importaba integrations.hubspot.inmediato y lo llamaba directo; ver docs/principios-solid-d.md (D.1)
class NotificadorCotizaciones(ABC):
    """Contrato: cotizacion_cambiada(lead) se llama dentro de la transacción y no debe hacer trabajo lento ahí."""

    @abstractmethod
    def cotizacion_cambiada(self, lead):
        """Cada sistema externo decide qué hacer cuando el CRM cambia una cotización."""


class SinNotificador(NotificadorCotizaciones):
    """Si ninguna integración se registra, el CRM sigue funcionando y simplemente no avisa a nadie."""

    def cotizacion_cambiada(self, lead):
        pass


# El CRM solo guarda "un notificador"; no sabe cuál es ni de qué app viene.
_actual = SinNotificador()


def registrar(notificador):
    """Lo llama la integración en su AppConfig.ready(): así la flecha de dependencia va de HubSpot hacia el CRM."""
    global _actual  # pylint: disable=global-statement
    if not isinstance(notificador, NotificadorCotizaciones):
        raise TypeError("El notificador debe heredar de NotificadorCotizaciones.")
    _actual = notificador


def actual():
    return _actual
