from abc import ABC, abstractmethod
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


# SOLID (S): la base sabe armar un Contact; cada subclase solo dice de dónde salen el nombre, el email y el perfil.
# Antes: propiedades_contacto() y propiedades_contacto_registrado() repetían la misma receta; ver docs/principios-solid-s.md (S.1).
class MapperContacto(ABC):  # ABC = molde incompleto a propósito: solo se usa a través de sus hijas
    def propiedades(self):  # LA RECETA, escrita una sola vez (método plantilla)
        firstname, lastname = dividir_nombre(self.nombre_completo())  # no sabe de dónde sale: se lo pregunta a la hija
        props = {"email": normalizar_email(self.email()), "firstname": firstname}
        if lastname:
            props["lastname"] = lastname
        props.update(self.extras())
        props.update(propiedades_perfil(self.perfil()))
        return props

    @abstractmethod
    def nombre_completo(self): ...  # casilla obligatoria: la hija DEBE decir de dónde sale el nombre

    @abstractmethod
    def email(self): ...  # ídem para el email

    @abstractmethod
    def perfil(self): ...  # ídem para el perfil del viajero

    def extras(self):  # casilla OPCIONAL: por defecto no añade nada
        return {}


class MapperContactoDeLead(MapperContacto):  # hereda la receta; solo responde de dónde salen los datos
    def __init__(self, lead):
        self.lead = lead  # guarda la cotización que va a traducir

    def nombre_completo(self):
        return self.lead.nombre_cliente  # el nombre está en la cotización

    def email(self):
        return self.lead.email_cliente

    def perfil(self):
        return perfil_por_email(normalizar_email(self.email()))  # busca si tiene cuenta en el sitio

    def extras(self):  # solo las cotizaciones traen teléfono
        contacto = contacto_principal(self.lead)
        return {"phone": contacto.telefono} if contacto and contacto.telefono else {}


class MapperContactoRegistrado(MapperContacto):
    """first_name guarda el nombre completo: se divide igual que en las cotizaciones."""

    def __init__(self, usuario):
        self.usuario = usuario  # guarda la cuenta del sitio que va a traducir

    def nombre_completo(self):
        return self.usuario.first_name or self.usuario.get_username()

    def email(self):
        return self.usuario.email

    def perfil(self):
        return getattr(self.usuario, "perfil_viajero", None)
    # no define extras(): usa el de la base, que no añade nada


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


# SOLID (S): solo traduce una cotización a un Deal; no hace peticiones ni guarda nada.
# Antes: etapa_para(), propiedades_deal() y propiedades_deal_actualizacion() eran funciones sueltas; ver docs/principios-solid-s.md (S.1).
class MapperDeal:
    def __init__(self, lead):
        self.lead = lead  # guarda la cotización una vez; antes cada función la recibía por separado

    def etapa(self, etapa_inicial):  # traduce el estado de la cotización a la etapa del Deal en HubSpot
        """Se puede sobrescribir con HUBSPOT_ETAPAS en settings."""
        mapa = {**ETAPAS_HUBSPOT, **getattr(settings, "HUBSPOT_ETAPAS", {})}
        if self.lead.estado_embudo == Estado.CERRADA:
            ganada = self.lead.resultado_cierre == Resultado.GANADA
            return mapa.get(Estado.CERRADA) or (ETAPA_GANADA if ganada else ETAPA_PERDIDA)
        return mapa.get(self.lead.estado_embudo, etapa_inicial)

    def propiedades_nuevo(self, pipeline_id, stage_id):  # la ficha para CREAR el Deal por primera vez
        props = {
            "dealname": f"Cotización #{self.lead.pk} · {self.lead.tour.title}"[:255],
            "quinana_lead_id": str(self.lead.pk),  # para no crear nunca dos Deals de la misma cotización
            "pipeline": pipeline_id,
            "dealstage": stage_id,
            "amount": str(self.lead.valor_estimado),  # precio del tour × pasajeros
        }
        # Solo si existe la propiedad (HUBSPOT_PROP_CANAL_ORIGEN); si no, HubSpot rechaza la petición.
        propiedad_origen = getattr(settings, "HUBSPOT_PROP_CANAL_ORIGEN", "")
        if propiedad_origen and self.lead.origen_lead:
            props[propiedad_origen] = self.lead.origen_lead
        return props

    def propiedades_actualizacion(self, stage_id):  # la ficha cuando el Deal YA existe
        """No reenvía dealname ni pipeline: el equipo pudo ajustarlos a mano."""
        return {"dealstage": stage_id, "amount": str(self.lead.valor_estimado)}
