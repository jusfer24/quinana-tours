from .client import HubSpotClient
from .reintentos import SincronizadorConReintentos
from .services import SincronizadorContactos, SincronizadorLeads

COTIZACIONES = "cotizaciones"
CONTACTOS = "contactos"


# Patrón (Facade): una sola puerta para hablar con HubSpot; quien la usa no conoce el cliente, las colas ni los reintentos.
# Antes: el comando y el envío inmediato armaban cada uno su cliente, su sincronizador y (el envío) sus reintentos; ver docs/patron-facade.md
class SincronizadorHubSpot:
    colas = {COTIZACIONES: SincronizadorLeads, CONTACTOS: SincronizadorContactos}

    def __init__(self, client=None):
        # Sin token, HubSpotClient falla aquí, antes de tocar ningún registro.
        self._client = client or HubSpotClient()

    def _sincronizador(self, cola):
        return self.colas[cola](self._client)

    def sincronizar_cotizaciones(self, lote=100):
        return self._sincronizador(COTIZACIONES).sincronizar_lote(tamano_lote=max(1, lote))

    def sincronizar_viajeros(self, lote=100):
        return self._sincronizador(CONTACTOS).sincronizar_lote(tamano_lote=max(1, lote))

    def sincronizar_todo(self, lote=100, solo=None):
        resumenes = {}
        if solo != CONTACTOS:
            resumenes[COTIZACIONES] = self.sincronizar_cotizaciones(lote)
        if solo != COTIZACIONES:
            resumenes[CONTACTOS] = self.sincronizar_viajeros(lote)
        return resumenes

    def enviar_ahora(self, cola, registro_id, intentos=2, espera_segundos=3):
        sincronizador = SincronizadorConReintentos(self._sincronizador(cola), intentos, espera_segundos)
        return sincronizador.sincronizar(registro_id)
