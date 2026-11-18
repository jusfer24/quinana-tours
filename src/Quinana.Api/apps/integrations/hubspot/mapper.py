"""Traduce los modelos del CDP (LeadCotizacion / Contacto / PerfilViajero) a HubSpot.

Campos reales usados:
- email:     LeadCotizacion.email_cliente (o User.email del viajero registrado)
- nombre:    LeadCotizacion.nombre_cliente (un solo campo; se divide en firstname/lastname)
- teléfono:  Contacto.telefono del contacto principal (el primero creado para el lead)
- tour:      LeadCotizacion.tour.title
- valor:     LeadCotizacion.valor_estimado (propiedad calculada: precio × pasajeros)
- código:    no existe un código propio; se usa el ID local (quinana_lead_id).
- perfil:    PerfilViajero → propiedades personalizadas ya creadas en el portal (ver abajo).

El perfil usa el mismo vocabulario en Django y en HubSpot, así que no se traduce nada: los
valores de `Categoria.slug`, `frecuencia_viaje` y `canal_preferido` son literalmente las
opciones de `intereses_de_viaje`, `frecuencia_de_viaje` y `canal_de_contacto_preferido`.
"""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from tours.models import INTERESES_HUBSPOT, LeadCotizacion

from .exceptions import DatosInvalidosError

# Propiedades personalizadas de Contact que ya existen en el portal de HubSpot.
PROP_INTERESES = "intereses_de_viaje"
PROP_FRECUENCIA = "frecuencia_de_viaje"
PROP_CANAL = "canal_de_contacto_preferido"
PROP_DESTINO = "destino_preferido"


def normalizar_email(email):
    email = (email or "").strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        raise DatosInvalidosError("No hay un email válido para sincronizar.") from None
    return email


def dividir_nombre(nombre):
    partes = " ".join((nombre or "").split()).split(" ", 1)
    return partes[0], (partes[1] if len(partes) > 1 else "")


def contacto_principal(lead):
    return lead.contactos.order_by("id").first()


def propiedades_perfil(perfil):
    """Preferencias de viaje como propiedades de HubSpot.

    Solo incluye lo que el viajero respondió: enviar una cadena vacía borraría en HubSpot un
    dato que el equipo comercial pudo haber completado a mano.
    """
    if perfil is None:
        return {}
    props = {}
    # `intereses_de_viaje` es un checkbox múltiple: HubSpot espera los valores con ";".
    # Solo las categorías que existen como opción en HubSpot: las demás (p. ej. «naturaleza» o
    # las creadas en el CRM) harían que HubSpot rechace el contacto entero.
    intereses = [slug for slug in perfil.intereses.values_list("slug", flat=True) if slug in INTERESES_HUBSPOT]
    if intereses:
        props[PROP_INTERESES] = ";".join(sorted(intereses))
    if perfil.frecuencia_viaje:
        props[PROP_FRECUENCIA] = perfil.frecuencia_viaje
    if perfil.canal_preferido:
        props[PROP_CANAL] = perfil.canal_preferido
    if perfil.destino_preferido_id:
        props[PROP_DESTINO] = perfil.destino_preferido.name
    return props


def perfil_por_email(email):
    """Perfil del viajero registrado con ese email, o None.

    El email es la identidad común entre el CDP y HubSpot: una cotización anónima y la cuenta
    del sitio se reconocen como la misma persona por ahí (al registrarse, el email es también
    el nombre de usuario).
    """
    usuario = get_user_model().objects.filter(email__iexact=email).first()
    return getattr(usuario, "perfil_viajero", None) if usuario else None


def propiedades_contacto(lead):
    """Propiedades del Contact a partir de una cotización, con el perfil si hay cuenta."""
    firstname, lastname = dividir_nombre(lead.nombre_cliente)
    email = normalizar_email(lead.email_cliente)
    props = {"email": email, "firstname": firstname}
    if lastname:
        props["lastname"] = lastname
    contacto = contacto_principal(lead)
    if contacto and contacto.telefono:
        props["phone"] = contacto.telefono
    props.update(propiedades_perfil(perfil_por_email(email)))
    return props


def propiedades_contacto_registrado(usuario):
    """Propiedades del Contact de un viajero registrado (puede no tener ninguna cotización).

    `User.first_name` guarda el nombre completo que escribió al registrarse (ver
    accounts.serializers.RegisterSerializer), así que se divide igual que en las cotizaciones.
    """
    firstname, lastname = dividir_nombre(usuario.first_name or usuario.get_username())
    props = {"email": normalizar_email(usuario.email), "firstname": firstname}
    if lastname:
        props["lastname"] = lastname
    props.update(propiedades_perfil(getattr(usuario, "perfil_viajero", None)))
    return props


Estado = LeadCotizacion.EstadoEmbudo
Resultado = LeadCotizacion.ResultadoCierre

# Etapa del embudo interno → etapa del Deal en HubSpot (IDs del pipeline "default", renombrado
# por el equipo a: Nuevo=appointmentscheduled, En proceso=qualifiedtobuy,
# Esperando información=presentationscheduled, Cotización enviada=decisionmakerboughtin,
# En negociación=contractsent, Cerrado ganado=closedwon, Cerrado perdido=closedlost).
# El mapeo va por el NOMBRE de la etapa, no por el ID técnico (que es el de fábrica de HubSpot
# y ya no coincide con su etiqueta). NUEVA usa la etapa inicial configurada (HUBSPOT_DEAL_STAGE_ID),
# para no fijar aquí un valor que el equipo puede querer cambiar.
# "Esperando información" (presentationscheduled) no tiene estado equivalente en el CDP: es una
# etapa que solo existe en HubSpot, para que el equipo comercial la use a mano sin que el
# sincronizador la sobreescriba en la siguiente corrida.
ETAPAS_HUBSPOT = {
    Estado.SEGUIMIENTO: "qualifiedtobuy",  # "En proceso"
    Estado.COTIZADA: "decisionmakerboughtin",  # "Cotización enviada"
    Estado.NEGOCIACION: "contractsent",  # "En negociación"
}
ETAPA_GANADA = "closedwon"
ETAPA_PERDIDA = "closedlost"


def etapa_para(lead, etapa_inicial):
    """Etapa del Deal que corresponde al estado comercial del lead.

    Se puede sobreescribir el mapa con HUBSPOT_ETAPAS en settings (dict estado → ID de etapa),
    por si el equipo renombra o reordena su pipeline en HubSpot.
    """
    mapa = {**ETAPAS_HUBSPOT, **getattr(settings, "HUBSPOT_ETAPAS", {})}
    if lead.estado_embudo == Estado.CERRADA:
        ganada = lead.resultado_cierre == Resultado.GANADA
        return mapa.get(Estado.CERRADA) or (ETAPA_GANADA if ganada else ETAPA_PERDIDA)
    return mapa.get(lead.estado_embudo, etapa_inicial)


def propiedades_deal(lead, pipeline_id, stage_id):
    props = {
        "dealname": f"Cotización #{lead.pk} · {lead.tour.title}"[:255],
        "quinana_lead_id": str(lead.pk),
        "pipeline": pipeline_id,
        "dealstage": stage_id,
        "amount": str(lead.valor_estimado),
    }
    # El origen (WhatsApp, Instagram, Sitio web…) solo se envía si el equipo creó la propiedad
    # personalizada en HubSpot y la nombró en HUBSPOT_PROP_CANAL_ORIGEN. Sin eso, HubSpot
    # rechazaría la petición por una propiedad que no existe.
    propiedad_origen = getattr(settings, "HUBSPOT_PROP_CANAL_ORIGEN", "")
    if propiedad_origen and lead.origen_lead:
        props[propiedad_origen] = lead.origen_lead
    return props


def propiedades_deal_actualizacion(lead, stage_id):
    """Lo que se reenvía de un Deal que ya existe: su etapa y su valor.

    No se reenvía `dealname` ni `pipeline`: el equipo comercial puede haberlos ajustado a mano
    en HubSpot y esta integración no debe pisar su trabajo.
    """
    return {"dealstage": stage_id, "amount": str(lead.valor_estimado)}
