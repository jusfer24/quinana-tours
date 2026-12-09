"""Cada acción guarda el cambio y su ActividadLead en una sola transacción."""

from django.db import transaction
from django.utils import timezone

from tours.models import ActividadLead, Contacto, LeadCotizacion, bienvenida_pendiente

from . import notificadores, origenes

Estado = LeadCotizacion.EstadoEmbudo

ESTADOS_ABIERTOS = [Estado.NUEVA, Estado.SEGUIMIENTO, Estado.COTIZADA, Estado.NEGOCIACION]


def nombre_de(user):
    if user is None:
        return "nadie"
    return user.get_full_name() or user.get_username()


def siguiente_estado(lead):
    if lead.estado_embudo not in ESTADOS_ABIERTOS:
        return None
    i = ESTADOS_ABIERTOS.index(lead.estado_embudo)
    return ESTADOS_ABIERTOS[i + 1] if i + 1 < len(ESTADOS_ABIERTOS) else None


def _registrar(lead, autor, tipo, texto):
    return ActividadLead.objects.create(lead=lead, autor=autor, tipo=tipo, texto=texto)


# SOLID (S): las vistas del CRM no conocen HubSpot; solo llaman a estas acciones.
# SOLID (D): el CRM avisa a la abstracción NotificadorCotizaciones y no importa nada de integrations.hubspot.
# Antes: _reencolar_para_hubspot marcaba PENDIENTE y llamaba a hubspot.enviar_lead; ver docs/principios-solid-d.md (D.1)
def _avisar_cambio(lead):
    # actual() devuelve lo que se haya registrado: HubSpot en producción o SinNotificador si no hay integración.
    notificadores.actual().cotizacion_cambiada(lead)


def _usar_regalo(entrega, lead):
    ahora = timezone.now()
    entrega.usado = ahora
    entrega.leido = entrega.leido or ahora
    entrega.cotizacion = lead
    entrega.save(update_fields=["usado", "leido", "cotizacion"])


def _crear_contacto_principal(lead, telefono):
    canal = Contacto.CanalPreferido.WHATSAPP if telefono else Contacto.CanalPreferido.EMAIL
    Contacto.objects.create(
        lead=lead, nombre=lead.nombre_cliente, email=lead.email_cliente, telefono=telefono, canal_preferido=canal,
    )


@transaction.atomic
def crear_solicitud_web(datos, usuario=None):
    """datos ya validados por SolicitudCotizacionSerializer; «regalo» es la entrega, no el Regalo."""
    entrega = datos.get("regalo")
    lead = LeadCotizacion.objects.create(
        nombre_cliente=datos["nombre"],
        email_cliente=datos["email"].lower(),
        tour=datos["tour"],
        numero_pasajeros=datos["pasajeros"],
        fecha_estimada=datos["fecha"],
        mensaje=datos.get("mensaje", "").strip(),
        origen_lead=origenes.normalizar(datos.get("origen")),
        usuario=usuario,
        regalo=entrega.regalo if entrega else None,
        # Se mira antes de crearla: después ya tendría una.
        descuento_bienvenida=bienvenida_pendiente(usuario) if usuario else None,
    )
    if entrega:
        _usar_regalo(entrega, lead)
    _crear_contacto_principal(lead, datos.get("telefono", ""))
    registrar_creacion(lead, None)
    return lead


@transaction.atomic
def registrar_creacion(lead, autor):
    texto = f"Cotización registrada para «{lead.tour}»"
    if lead.origen_lead:
        texto += f" (origen: {lead.origen_lead})"
    _registrar(lead, autor, ActividadLead.Tipo.CREACION, texto + ".")


@transaction.atomic
def cambiar_estado(lead, nuevo, autor):
    if lead.esta_cerrada:
        raise ValueError("La cotización está cerrada: reábrela antes de cambiar su estado.")
    if nuevo not in ESTADOS_ABIERTOS:
        raise ValueError("Para cerrar la cotización usa «Cerrar cotización».")
    if nuevo == lead.estado_embudo:
        return
    anterior = lead.get_estado_embudo_display()
    lead.estado_embudo = nuevo
    lead.save(update_fields=["estado_embudo"])
    _registrar(
        lead, autor, ActividadLead.Tipo.ESTADO,
        f"Estado: {anterior} → {lead.get_estado_embudo_display()}.",
    )
    _avisar_cambio(lead)


@transaction.atomic
def asignar(lead, responsable, autor):
    if responsable == lead.responsable:
        return
    lead.responsable = responsable
    lead.save(update_fields=["responsable"])
    texto = f"Responsable: {nombre_de(responsable)}." if responsable else "Se quitó el responsable."
    _registrar(lead, autor, ActividadLead.Tipo.ASIGNACION, texto)


@transaction.atomic
def cerrar(lead, resultado, motivo, autor):
    if lead.esta_cerrada:
        raise ValueError("La cotización ya está cerrada.")
    lead.estado_embudo = Estado.CERRADA
    lead.resultado_cierre = resultado
    lead.fecha_cierre = timezone.now()
    lead.motivo_cierre = motivo
    lead.save(update_fields=["estado_embudo", "resultado_cierre", "fecha_cierre", "motivo_cierre"])
    texto = f"Cerrada como {lead.get_resultado_cierre_display().lower()}."
    if motivo:
        texto += f" Motivo: {motivo}"
    _registrar(lead, autor, ActividadLead.Tipo.ESTADO, texto)
    _avisar_cambio(lead)


@transaction.atomic
def reabrir(lead, autor):
    if not lead.esta_cerrada:
        raise ValueError("La cotización no está cerrada.")
    anterior = lead.get_resultado_cierre_display()
    lead.estado_embudo = Estado.SEGUIMIENTO
    lead.resultado_cierre = None
    lead.fecha_cierre = None
    lead.motivo_cierre = ""
    lead.save(update_fields=["estado_embudo", "resultado_cierre", "fecha_cierre", "motivo_cierre"])
    _registrar(
        lead, autor, ActividadLead.Tipo.ESTADO,
        f"Reabierta (antes: cerrada como {anterior.lower()}). Estado: En seguimiento.",
    )
    _avisar_cambio(lead)


@transaction.atomic
def agregar_nota(lead, texto, autor):
    _registrar(lead, autor, ActividadLead.Tipo.NOTA, texto)


@transaction.atomic
def anotar_pago_en_linea(lead, texto):
    """Rastro en el historial de un pago hecho por el viajero en el sitio (sin autor del equipo)."""
    _registrar(lead, None, ActividadLead.Tipo.PAGO, texto)


@transaction.atomic
def registrar_pago(lead, pago, autor):
    pago.lead = lead
    pago.save()
    _registrar(
        lead, autor, ActividadLead.Tipo.PAGO,
        f"{pago.get_tipo_pago_display()} de ${pago.monto} USD "
        f"({pago.get_estado_transaccion_display().lower()}), ref. {pago.token_referencia}.",
    )
    return pago
