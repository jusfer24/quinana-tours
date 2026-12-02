"""Django es la fuente de verdad: aquí solo se escriben los campos de sincronización."""

import logging

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from tours.models import DOMINIO_DEMO, LeadCotizacion, SincronizacionContacto

from . import mapper
from .client import HubSpotClient
from .exceptions import HubSpotConfigError, HubSpotError, HubSpotRequestError

logger = logging.getLogger(__name__)
Sync = LeadCotizacion.EstadoSincronizacion


def _config_deal():
    pipeline = settings.HUBSPOT_PIPELINE_ID
    etapa = settings.HUBSPOT_DEAL_STAGE_ID
    if not pipeline or not etapa:
        raise HubSpotConfigError("Faltan HUBSPOT_PIPELINE_ID o HUBSPOT_DEAL_STAGE_ID.")
    return pipeline, etapa


# SOLID (S): este módulo decide qué sincronizar; las peticiones HTTP son de client.py y el formato de datos de mapper.py.
def _crear_o_actualizar_contacto(client, props):
    existente = client.buscar_contacto_por_email(props["email"])
    if existente:
        client.actualizar_contacto(existente["id"], props)
        return existente["id"]
    try:
        return client.crear_contacto(props)["id"]
    except HubSpotRequestError as exc:
        # 409: otro proceso lo creó entre la búsqueda y la creación (o el índice aún no lo veía).
        if exc.status_code != 409:
            raise
        existente = client.buscar_contacto_por_email(props["email"])
        if not existente:
            raise
        client.actualizar_contacto(existente["id"], props)
        return existente["id"]


def sincronizar_contacto(client, lead):
    return _crear_o_actualizar_contacto(client, mapper.propiedades_contacto(lead))


def sincronizar_deal(client, lead, contact_id):
    """Nunca crea un segundo Deal: usa el hubspot_id guardado o busca por quinana_lead_id."""
    pipeline, etapa_inicial = _config_deal()
    etapa = mapper.etapa_para(lead, etapa_inicial)

    deal_id = lead.hubspot_id or None
    if deal_id is None:
        existente = client.buscar_deal_por_lead_id(lead.pk)
        deal_id = existente["id"] if existente else None

    if deal_id is None:
        deal_id = client.crear_deal(mapper.propiedades_deal(lead, pipeline, etapa))["id"]
    else:
        client.actualizar_deal(deal_id, mapper.propiedades_deal_actualizacion(lead, etapa))

    client.asociar_deal_con_contacto(deal_id, contact_id)
    return deal_id


# Clean Code (DRY): un solo guardado de estado para leads y contactos; ambos modelos comparten estos campos.
def _guardar_estado(registro, estado, hubspot_id=None):
    registro.estado_sincronizacion = estado
    registro.fecha_ultima_sincronizacion = timezone.now()
    campos = ["estado_sincronizacion", "fecha_ultima_sincronizacion"]
    if hubspot_id is not None:
        registro.hubspot_id = str(hubspot_id)
        campos.append("hubspot_id")
    registro.save(update_fields=campos)


def sincronizar_lead(client, lead_id):
    """SELECT … FOR UPDATE SKIP LOCKED: dos ejecuciones nunca procesan el mismo lead."""
    with transaction.atomic():
        lead = (
            leads_pendientes().select_for_update(skip_locked=True, of=("self",))
            .select_related("tour")
            .filter(pk=lead_id)
            .first()
        )
        if lead is None:
            return None
        try:
            contact_id = sincronizar_contacto(client, lead)
            deal_id = sincronizar_deal(client, lead, contact_id)
        except HubSpotError as exc:
            # Sin datos personales ni token en el log.
            logger.warning("HubSpot: lead %s falló (%s): %s", lead.pk, type(exc).__name__, exc)
            _guardar_estado(lead, Sync.ERROR)
            return Sync.ERROR
        _guardar_estado(lead, Sync.COMPLETADO, deal_id)
        return Sync.COMPLETADO


def leads_pendientes():
    return LeadCotizacion.objects.filter(estado_sincronizacion=Sync.PENDIENTE).exclude(
        email_cliente__iendswith=DOMINIO_DEMO
    )


def _ids_pendientes(pendientes, tamano_lote):
    """Por lotes (keyset por pk), sin cargar todo en memoria."""
    ultimo = 0
    while True:
        lote = list(
            pendientes.filter(pk__gt=ultimo).order_by("pk").values_list("pk", flat=True)[:tamano_lote]
        )
        if not lote:
            return
        yield from lote
        ultimo = lote[-1]


def _contactos_pendientes():
    return SincronizacionContacto.objects.filter(estado_sincronizacion=Sync.PENDIENTE)


def sincronizar_contacto_registrado(client, fila_id):
    """Guarda el ID del Contact (el lead guarda el del Deal)."""
    with transaction.atomic():
        fila = (
            _contactos_pendientes().select_for_update(skip_locked=True, of=("self",))
            .select_related("usuario", "usuario__perfil_viajero")
            .filter(pk=fila_id)
            .first()
        )
        if fila is None:
            return None
        try:
            props = mapper.propiedades_contacto_registrado(fila.usuario)
            contact_id = _crear_o_actualizar_contacto(client, props)
        except HubSpotError as exc:
            # Sin datos personales en el log.
            logger.warning(
                "HubSpot: contacto %s falló (%s): %s", fila.pk, type(exc).__name__, exc,
            )
            _guardar_estado(fila, Sync.ERROR)
            return Sync.ERROR
        _guardar_estado(fila, Sync.COMPLETADO, contact_id)
        return Sync.COMPLETADO


# Clean Code (DRY): leads y contactos comparten el mismo bucle; solo cambian la consulta y la función que sincroniza.
def _sincronizar_lote(client, pendientes, sincronizar, tamano_lote):
    resumen = {
        "pendientes": pendientes.count(),
        "procesados": 0, "completados": 0, "errores": 0, "omitidos": 0,
    }
    for registro_id in _ids_pendientes(pendientes, tamano_lote):
        try:
            resultado = sincronizar(client, registro_id)
        except Exception:  # error inesperado: se registra y sigue con el resto
            logger.exception("HubSpot: error inesperado con %s %s", pendientes.model.__name__, registro_id)
            resultado = Sync.ERROR
            pendientes.filter(pk=registro_id).update(
                estado_sincronizacion=Sync.ERROR, fecha_ultima_sincronizacion=timezone.now(),
            )
        if resultado is None:
            resumen["omitidos"] += 1
            continue
        resumen["procesados"] += 1
        resumen["completados" if resultado == Sync.COMPLETADO else "errores"] += 1
    return resumen


# SOLID (D): el cliente se inyecta; los tests pasan uno falso y producción usa HubSpotClient.
def sincronizar_contactos_pendientes(client=None, tamano_lote=100):
    return _sincronizar_lote(
        client or HubSpotClient(), _contactos_pendientes(), sincronizar_contacto_registrado, tamano_lote,
    )


def sincronizar_pendientes(client=None, tamano_lote=100):
    return _sincronizar_lote(client or HubSpotClient(), leads_pendientes(), sincronizar_lead, tamano_lote)
