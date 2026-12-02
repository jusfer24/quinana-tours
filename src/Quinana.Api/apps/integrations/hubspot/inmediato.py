import logging
import threading
import time

from django.conf import settings
from django.db import connection, transaction

from tours.models import DOMINIO_DEMO, LeadCotizacion, SincronizacionContacto

from . import services
from .client import HubSpotClient

logger = logging.getLogger(__name__)
Sync = LeadCotizacion.EstadoSincronizacion
INTENTOS = 2
ESPERA_SEGUNDOS = 3


def activo():
    return bool(settings.HUBSPOT_ACCESS_TOKEN) and getattr(settings, "HUBSPOT_ENVIO_INMEDIATO", True)


def _ejecutar(sincronizar, modelo, pk):
    try:
        for intento in range(INTENTOS):
            if sincronizar(HubSpotClient(), pk) != Sync.ERROR or intento == INTENTOS - 1:
                return
            # HubSpot a veces tarda más que el timeout; un segundo intento casi siempre pasa.
            time.sleep(ESPERA_SEGUNDOS)
            modelo.objects.filter(pk=pk, estado_sincronizacion=Sync.ERROR).update(
                estado_sincronizacion=Sync.PENDIENTE
            )
    except Exception:  # el registro queda PENDIENTE o ERROR y el comando lo reintenta
        logger.exception("HubSpot: falló el envío inmediato de %s", pk)
    finally:
        connection.close()


def en_segundo_plano(sincronizar, modelo, pk):
    threading.Thread(target=_ejecutar, args=(sincronizar, modelo, pk), daemon=True).start()


def _al_confirmar(sincronizar, modelo, pk):
    # on_commit: el hilo debe ver el lead y sus contactos ya guardados.
    if activo():
        transaction.on_commit(lambda: en_segundo_plano(sincronizar, modelo, pk))


def enviar_lead(lead):
    if not lead.email_cliente.lower().endswith(DOMINIO_DEMO):
        _al_confirmar(services.sincronizar_lead, LeadCotizacion, lead.pk)


def enviar_contacto(fila):
    _al_confirmar(services.sincronizar_contacto_registrado, SincronizacionContacto, fila.pk)
