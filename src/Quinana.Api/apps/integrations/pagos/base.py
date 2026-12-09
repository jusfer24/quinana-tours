"""Patrón Adapter para las pasarelas de pago.

    services.py / api.py ──usa──▶ PasarelaPago          (Target: la única interfaz que conoce el sistema)
                                       ▲
                         ┌─────────────┴─────────────┐
                   PayPalAdapter               SimuladaAdapter   (Adapters: uno por proveedor)
                         │
                   PayPalClient                                   (Adaptee: la API del proveedor)

Ninguna parte del sistema fuera de cada carpeta de proveedor conoce URLs, estados o JSON de la
pasarela: todo entra y sale con los tipos de este archivo. Para cambiar de pasarela se escribe
otro Adapter, se registra en registro.py y se cambia PAGOS_PASARELA; nada más cambia.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum


class EstadoCaptura(str, Enum):
    APROBADA = "APROBADA"
    PENDIENTE = "PENDIENTE"  # la pasarela la revisa (p. ej. eCheck o revisión antifraude)
    RECHAZADA = "RECHAZADA"


@dataclass(frozen=True)
class OrdenCreada:
    id: str
    # Lo que el navegador necesita para mostrar el pago (p. ej. el client_secret de Stripe).
    datos_cliente: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ResultadoCaptura:
    estado: EstadoCaptura
    referencia: str = ""  # id de la transacción en la pasarela
    monto: Decimal | None = None
    moneda: str = ""


class PasarelaPago(ABC):
    """Target del patrón: lo que el sistema espera de cualquier pasarela."""

    #: Clave en registro.PASARELAS y valor que se guarda en PagoHito.pasarela.
    nombre: str

    @abstractmethod
    def config_publica(self) -> dict:
        """Configuración que puede ver el navegador para mostrar el botón. Nunca secretos."""

    @abstractmethod
    def crear_orden(self, *, monto: Decimal, moneda: str, referencia: str, descripcion: str) -> OrdenCreada:
        """Crea la orden por `monto`. `referencia` es única por pago: sirve de clave de idempotencia."""

    @abstractmethod
    def capturar_orden(self, orden_id: str) -> ResultadoCaptura:
        """Cobra una orden aprobada por el comprador. Llamarla dos veces no cobra dos veces."""

    # A PayPal le basta el id; una pasarela que necesite más (p. ej. el client_secret de Stripe) lo sobrescribe.
    def retomar_orden(self, orden_id: str) -> OrdenCreada:
        return OrdenCreada(id=orden_id)
