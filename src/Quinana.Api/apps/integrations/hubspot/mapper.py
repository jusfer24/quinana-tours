"""El perfil usa el mismo vocabulario en Django y en HubSpot: no se traduce nada."""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from tours.models import INTERESES_HUBSPOT, LeadCotizacion

from .exceptions import DatosInvalidosError

# Propiedades personalizadas de Contact que ya existen en el portal de HubSpot.
# SOLID (S): solo traduce modelos de Django a propiedades de HubSpot; no hace peticiones ni guarda nada.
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
    """Solo lo respondido: una cadena vacía borraría en HubSpot un dato puesto a mano."""
    if perfil is None:
        return {}
    props = {}
    # Checkbox múltiple: valores separados por «;». Solo slugs de INTERESES_HUBSPOT, o HubSpot rechaza el contacto.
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
    """El email une la cotización anónima con la cuenta del sitio."""
    usuario = get_user_model().objects.filter(email__iexact=email).first()
    return getattr(usuario, "perfil_viajero", None) if usuario else None


def propiedades_contacto(lead):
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
    """first_name guarda el nombre completo: se divide igual que en las cotizaciones."""
    firstname, lastname = dividir_nombre(usuario.first_name or usuario.get_username())
    props = {"email": normalizar_email(usuario.email), "firstname": firstname}
    if lastname:
        props["lastname"] = lastname
    props.update(propiedades_perfil(getattr(usuario, "perfil_viajero", None)))
    return props


Estado = LeadCotizacion.EstadoEmbudo
Resultado = LeadCotizacion.ResultadoCierre

# Por nombre de etapa, no por el ID de fábrica (el pipeline se renombró). «Esperando información» es solo de HubSpot.
ETAPAS_HUBSPOT = {
    Estado.SEGUIMIENTO: "qualifiedtobuy",  # "En proceso"
    Estado.COTIZADA: "decisionmakerboughtin",  # "Cotización enviada"
    Estado.NEGOCIACION: "contractsent",  # "En negociación"
}
ETAPA_GANADA = "closedwon"
ETAPA_PERDIDA = "closedlost"


def etapa_para(lead, etapa_inicial):
    """Se puede sobrescribir con HUBSPOT_ETAPAS en settings."""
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
    # Solo si existe la propiedad (HUBSPOT_PROP_CANAL_ORIGEN); si no, HubSpot rechaza la petición.
    propiedad_origen = getattr(settings, "HUBSPOT_PROP_CANAL_ORIGEN", "")
    if propiedad_origen and lead.origen_lead:
        props[propiedad_origen] = lead.origen_lead
    return props


def propiedades_deal_actualizacion(lead, stage_id):
    """No reenvía dealname ni pipeline: el equipo pudo ajustarlos a mano."""
    return {"dealstage": stage_id, "amount": str(lead.valor_estimado)}
