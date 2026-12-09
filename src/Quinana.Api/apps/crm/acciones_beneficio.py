from abc import ABC, abstractmethod

from django.utils import timezone

from .registro import RegistroPorClave


# Patrón (Command): cada botón de un beneficio entregado es un objeto con ejecutar(); la vista no sabe qué hace cada uno.
# Antes: un if accion == "retirar" / elif "reactivar" dentro de RegaloEntregaAccionView.post; ver docs/patron-command.md
class AccionBeneficio(RegistroPorClave, ABC):
    _registradas = {}  # familia propia: no se mezcla con las acciones de cotización

    def __init__(self, entrega):
        self.entrega = entrega  # el beneficio que recibió un viajero concreto

    @property
    def destinatario(self):  # cómo se nombra al viajero en el mensaje
        usuario = self.entrega.usuario
        return usuario.first_name or usuario.email

    @abstractmethod
    def ejecutar(self):
        """OBLIGATORIO: aplica el cambio y devuelve el mensaje de éxito para el panel."""


class AccionRetirarBeneficio(AccionBeneficio):
    clave = "retirar"

    def ejecutar(self):
        self.entrega.retirado = timezone.now()
        self.entrega.save(update_fields=["retirado"])
        return f"«{self.entrega.regalo.titulo}» ya no aparece en las notificaciones de {self.destinatario}."


class AccionReactivarBeneficio(AccionBeneficio):
    clave = "reactivar"

    def ejecutar(self):
        self.entrega.retirado = None
        self.entrega.save(update_fields=["retirado"])
        return f"«{self.entrega.regalo.titulo}» vuelve a aparecer en las notificaciones de {self.destinatario}."
