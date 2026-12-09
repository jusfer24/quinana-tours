"""Fachada (patrón Facade) de la integración con HubSpot.

La integración tiene varias piezas: el cliente HTTP (`client.py`), la traducción de
modelos a propiedades (`mapper.py`), las colas de pendientes (`services.py`) y sus
errores (`exceptions.py`). Quien solo quiere "sincronizar con HubSpot" no necesita
conocerlas: usa esta clase y nada más.

    sincronizador = SincronizadorHubSpot()
    resumenes = sincronizador.sincronizar_todo(lote=100)

La fachada no añade lógica nueva: delega en `services.py`, que sigue siendo
la fuente de verdad.
"""

from . import services
from .client import HubSpotClient

COTIZACIONES = "cotizaciones"
CONTACTOS = "contactos"


class SincronizadorHubSpot:
    """Punto de entrada único para enviar a HubSpot lo que está PENDIENTE."""

    def __init__(self, client=None):
        # Si falta el token, HubSpotClient lanza HubSpotConfigError aquí mismo,
        # antes de tocar ningún registro.
        self._client = client or HubSpotClient()

    def sincronizar_cotizaciones(self, lote=100):
        """Cotizaciones: Contact + Deal + asociación. Devuelve el resumen de la cola."""
        return services.sincronizar_pendientes(self._client, tamano_lote=max(1, lote))

    def sincronizar_viajeros(self, lote=100):
        """Viajeros registrados: solo Contact. Devuelve el resumen de la cola."""
        return services.sincronizar_contactos_pendientes(self._client, tamano_lote=max(1, lote))

    def sincronizar_todo(self, lote=100, solo=None):
        """Procesa las dos colas, o solo una si `solo` es "cotizaciones" o "contactos".

        Devuelve un dict {cola: resumen} con las colas procesadas, en orden.
        """
        resumenes = {}
        if solo != CONTACTOS:
            resumenes[COTIZACIONES] = self.sincronizar_cotizaciones(lote)
        if solo != COTIZACIONES:
            resumenes[CONTACTOS] = self.sincronizar_viajeros(lote)
        return resumenes
