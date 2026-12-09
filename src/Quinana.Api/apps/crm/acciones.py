from abc import ABC, abstractmethod

from . import services
from .forms import AsignarForm, CerrarForm, EstadoForm, NotaForm, PagoForm
from .registro import RegistroPorClave


# SOLID (O): una acción nueva es una subclase más; se registra sola y LeadDetailView no se modifica.
# Antes: diccionario ACCIONES + un método _accion por cada una dentro de LeadDetailView; ver docs/principios-solid-o.md (O.1).
# Patrón (Command): cada acción del panel es un objeto con ejecutar(); la vista solo la busca y la ejecuta.
class AccionLead(RegistroPorClave, ABC):
    form_class = None  # qué formulario usa (None = no tiene)
    permiso = "tours.change_leadcotizacion"  # el permiso por defecto; cada hija puede cambiarlo
    _registradas = {}  # la lista de asistencia de esta familia: clave → clase (buscar y todas vienen de RegistroPorClave)

    @classmethod
    def form_inicial(cls, lead):  # pylint: disable=unused-argument
        # el formulario vacío que se muestra en la ficha; una hija puede rellenarlo distinto
        return cls.form_class() if cls.form_class else None

    def __init__(self, lead, user, datos=None):  # prepara la acción para ESTA cotización, usuario y datos
        self.lead = lead
        self.user = user
        self.form = self.form_class(datos) if self.form_class else None

    def es_valida(self):  # ¿los datos están bien? sin formulario, siempre lo están
        return self.form is None or self.form.is_valid()

    @abstractmethod
    def ejecutar(self):  # OBLIGATORIO: qué hace la acción
        """Aplica la acción y devuelve el mensaje de éxito; lanza ValueError si no se puede."""


class AccionEstado(AccionLead):
    clave = "estado"
    form_class = EstadoForm

    @classmethod
    def form_inicial(cls, lead):  # el selector aparece ya marcado con el estado actual
        return EstadoForm(initial={"estado": lead.estado_embudo})

    def ejecutar(self):
        services.cambiar_estado(self.lead, self.form.cleaned_data["estado"], self.user)
        return f"{self.lead.nombre_cliente}: ahora «{self.lead.get_estado_embudo_display()}»."


class AccionAsignar(AccionLead):
    clave = "asignar"
    form_class = AsignarForm

    @classmethod
    def form_inicial(cls, lead):  # el selector aparece con el responsable actual
        return AsignarForm(initial={"responsable": lead.responsable_id})

    def ejecutar(self):
        services.asignar(self.lead, self.form.cleaned_data["responsable"], self.user)
        return f"Responsable: {services.nombre_de(self.lead.responsable)}."


class AccionCerrar(AccionLead):
    clave = "cerrar"
    form_class = CerrarForm

    def ejecutar(self):
        datos = self.form.cleaned_data
        services.cerrar(self.lead, datos["resultado"], datos["motivo"].strip(), self.user)
        return f"Cotización cerrada como {self.lead.get_resultado_cierre_display().lower()}."


class AccionReabrir(AccionLead):
    clave = "reabrir"  # no define form_class: hereda None, no tiene formulario

    def ejecutar(self):
        services.reabrir(self.lead, self.user)
        return "Cotización reabierta: vuelve a «En seguimiento»."


class AccionNota(AccionLead):
    clave = "nota"
    form_class = NotaForm

    def ejecutar(self):
        services.agregar_nota(self.lead, self.form.cleaned_data["texto"], self.user)
        return "Nota agregada al historial."  # el mensaje que ve el usuario


class AccionPago(AccionLead):
    clave = "pago"
    form_class = PagoForm
    permiso = "tours.add_pagohito"  # esta pide un permiso distinto al de las demás

    def ejecutar(self):
        services.registrar_pago(self.lead, self.form.save(commit=False), self.user)
        return "Pago registrado."
