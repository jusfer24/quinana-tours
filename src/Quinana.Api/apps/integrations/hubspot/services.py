"""Django es la fuente de verdad: aquí solo se escriben los campos de sincronización."""

import logging
from abc import ABC, abstractmethod

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from tours.models import DOMINIO_DEMO, LeadCotizacion, SincronizacionContacto

from . import mapper
from .exceptions import HubSpotConfigError, HubSpotError, HubSpotRequestError
from .interfaces import ClienteContactos, ClienteDeals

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
    return _crear_o_actualizar_contacto(client, mapper.MapperContactoDeLead(lead).propiedades())


def sincronizar_deal(client, lead, contact_id):
    """Nunca crea un segundo Deal: usa el hubspot_id guardado o busca por quinana_lead_id."""
    pipeline, etapa_inicial = _config_deal()
    deal = mapper.MapperDeal(lead)
    etapa = deal.etapa(etapa_inicial)

    deal_id = lead.hubspot_id or None
    if deal_id is None:
        existente = client.buscar_deal_por_lead_id(lead.pk)
        deal_id = existente["id"] if existente else None

    if deal_id is None:
        deal_id = client.crear_deal(deal.propiedades_nuevo(pipeline, etapa))["id"]
    else:
        client.actualizar_deal(deal_id, deal.propiedades_actualizacion(etapa))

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


# Patrón (Decorator): la forma común que comparten el sincronizador real y los que lo envuelven; ver docs/patron-decorator.md
class Sincronizable(ABC):
    """Lo mínimo que necesita quien sincroniza un registro: saber qué tabla es y poder sincronizar(pk)."""

    modelo = None

    @abstractmethod
    def sincronizar(self, registro_id):
        """Devuelve COMPLETADO, ERROR o None (en uso por otra ejecución)."""


# SOLID (L): quien usa un Sincronizador (el comando, el envío inmediato) funciona igual con cualquiera de sus hijas.
# Antes: sincronizar_lead() y sincronizar_contacto_registrado() repetían bloqueo, errores y guardado; ver docs/principios-solid-l.md (L.1).
class Sincronizador(Sincronizable):
    """Contrato: sincronizar(pk) devuelve COMPLETADO, ERROR o None (en uso por otra ejecución) y nunca lanza HubSpotError."""

    modelo = None  # la tabla que se sincroniza; cada hija dice cuál
    nombre = ""  # cómo aparece en el log: "lead" o "contacto"
    relacionados = ()  # tablas que se cargan junto al registro para no hacer consultas de más
    clientes_requeridos = ()  # SOLID (I): qué interfaces del cliente usa de verdad cada hija

    # SOLID (D): el cliente se inyecta; los tests pasan uno falso y producción usa HubSpotClient.
    # Antes: sincronizar_pendientes(client=None) hacía `client or HubSpotClient()` por dentro; ver docs/principios-solid-d.md (D.2)
    def __init__(self, client):
        faltan = [i.__name__ for i in self.clientes_requeridos if not isinstance(client, i)]
        if faltan:  # avisa al crearlo, no a mitad de un envío
            raise TypeError(f"{type(self).__name__} necesita un cliente que implemente {', '.join(faltan)}.")
        self.client = client

    def pendientes(self):  # por defecto, todos los registros en PENDIENTE; una hija puede acotarlos más
        return self.modelo.objects.filter(estado_sincronizacion=Sync.PENDIENTE)

    @abstractmethod
    def enviar(self, registro):
        """OBLIGATORIO: manda el registro a HubSpot y devuelve el ID que HubSpot le dio; solo puede lanzar HubSpotError."""

    def sincronizar(self, registro_id):
        """SELECT … FOR UPDATE SKIP LOCKED: dos ejecuciones nunca procesan el mismo registro."""
        with transaction.atomic():
            registro = (
                self.pendientes().select_for_update(skip_locked=True, of=("self",))
                .select_related(*self.relacionados)
                .filter(pk=registro_id)
                .first()
            )
            if registro is None:  # ya no está pendiente u otra ejecución lo tiene bloqueado
                return None
            try:
                hubspot_id = self.enviar(registro)  # lo único que cambia entre hijas
            except HubSpotError as exc:
                # Sin datos personales ni token en el log.
                logger.warning("HubSpot: %s %s falló (%s): %s", self.nombre, registro.pk, type(exc).__name__, exc)
                _guardar_estado(registro, Sync.ERROR)
                return Sync.ERROR
            _guardar_estado(registro, Sync.COMPLETADO, hubspot_id)
            return Sync.COMPLETADO

    # Clean Code (DRY): leads y contactos comparten el mismo bucle; solo cambian la consulta y lo que se envía.
    def sincronizar_lote(self, tamano_lote=100):
        pendientes = self.pendientes()
        resumen = {
            "pendientes": pendientes.count(),
            "procesados": 0, "completados": 0, "errores": 0, "omitidos": 0,
        }
        for registro_id in _ids_pendientes(pendientes, tamano_lote):
            try:
                resultado = self.sincronizar(registro_id)
            except Exception:  # pylint: disable=broad-exception-caught
                # Un error inesperado se registra y el lote sigue con el resto.
                logger.exception("HubSpot: error inesperado con %s %s", self.nombre, registro_id)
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


class SincronizadorLeads(Sincronizador):
    """Una cotización se envía como Contact + Deal; guarda el ID del Deal."""

    modelo = LeadCotizacion
    nombre = "lead"
    relacionados = ("tour",)
    clientes_requeridos = (ClienteContactos, ClienteDeals)  # envía persona Y oportunidad de venta

    def pendientes(self):  # acota la consulta de la base (sigue siendo «pendientes»): las de demo nunca salen
        return super().pendientes().exclude(email_cliente__iendswith=DOMINIO_DEMO)

    def enviar(self, registro):
        contact_id = sincronizar_contacto(self.client, registro)  # primero la persona…
        return sincronizar_deal(self.client, registro, contact_id)  # …después la oportunidad de venta


class SincronizadorContactos(Sincronizador):
    """Un viajero registrado se envía solo como Contact; guarda el ID del Contact."""

    modelo = SincronizacionContacto
    nombre = "contacto"
    relacionados = ("usuario", "usuario__perfil_viajero")
    clientes_requeridos = (ClienteContactos,)  # solo envía personas: no le hace falta saber de Deals

    def enviar(self, registro):
        props = mapper.MapperContactoRegistrado(registro.usuario).propiedades()
        return _crear_o_actualizar_contacto(self.client, props)
