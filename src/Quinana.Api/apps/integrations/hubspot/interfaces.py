from abc import ABC, abstractmethod


# SOLID (I): dos interfaces pequeñas en vez de una grande; cada quien depende solo de los métodos que usa.
# Antes: todo el código recibía «un cliente» con los 7 métodos de HubSpot, aunque solo usara 3; ver docs/principios-solid-i.md (I.1).
class ClienteContactos(ABC):
    """Lo mínimo para enviar una PERSONA (Contact) a HubSpot."""

    @abstractmethod
    def buscar_contacto_por_email(self, email):
        """Devuelve {"id": ..., "properties": {...}} o None si no existe."""

    @abstractmethod
    def crear_contacto(self, propiedades):
        """Crea el Contact y devuelve {"id": ...}."""

    @abstractmethod
    def actualizar_contacto(self, contact_id, propiedades):
        """Actualiza las propiedades de un Contact que ya existe."""


class ClienteDeals(ABC):
    """Lo mínimo para enviar una OPORTUNIDAD DE VENTA (Deal) a HubSpot."""

    @abstractmethod
    def buscar_deal_por_lead_id(self, lead_id):
        """Devuelve {"id": ..., "properties": {...}} o None si no existe."""

    @abstractmethod
    def crear_deal(self, propiedades):
        """Crea el Deal y devuelve {"id": ...}."""

    @abstractmethod
    def actualizar_deal(self, deal_id, propiedades):
        """Actualiza la etapa y el monto de un Deal que ya existe."""

    @abstractmethod
    def asociar_deal_con_contacto(self, deal_id, contact_id):
        """Une el Deal con la persona a la que pertenece."""
