import logging
import threading

from django.conf import settings
from django.db import connection, transaction

from tours.models import DOMINIO_DEMO

from .fachada import CONTACTOS, COTIZACIONES, SincronizadorHubSpot

logger = logging.getLogger(__name__)
INTENTOS = 2
ESPERA_SEGUNDOS = 3


def activo():
    return bool(settings.HUBSPOT_ACCESS_TOKEN) and getattr(settings, "HUBSPOT_ENVIO_INMEDIATO", True)


def _ejecutar(cola, pk):
    try:
        # Patrón (Facade): el hilo solo pide «envía ya este registro»; la fachada arma cliente, sincronizador y reintentos.
        SincronizadorHubSpot().enviar_ahora(cola, pk, INTENTOS, ESPERA_SEGUNDOS)
    except Exception:  # el registro queda PENDIENTE o ERROR y el comando lo reintenta
        logger.exception("HubSpot: falló el envío inmediato de %s", pk)
    finally:
        connection.close()


def en_segundo_plano(cola, pk):
    threading.Thread(target=_ejecutar, args=(cola, pk), daemon=True).start()


def _al_confirmar(cola, pk):
    # on_commit: el hilo debe ver el lead y sus contactos ya guardados.
    if activo():
        transaction.on_commit(lambda: en_segundo_plano(cola, pk))


def enviar_lead(lead):
    if not lead.email_cliente.lower().endswith(DOMINIO_DEMO):
        _al_confirmar(COTIZACIONES, lead.pk)


def enviar_contacto(fila):
    _al_confirmar(CONTACTOS, fila.pk)
