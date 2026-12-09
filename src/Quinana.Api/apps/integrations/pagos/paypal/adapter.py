"""Adapter de PayPal: cumple PasarelaPago usando PayPalClient (la API de PayPal)."""

from ..base import EstadoCaptura, OrdenCreada, PasarelaPago, ResultadoCaptura
from ..exceptions import PagoRequestError
from . import mapper
from .client import PayPalClient


class PayPalAdapter(PasarelaPago):
    nombre = "paypal"

    def __init__(self, client=None):
        self.client = client or PayPalClient()

    def config_publica(self):
        return {"client_id": self.client.client_id}

    def crear_orden(self, *, monto, moneda, referencia, descripcion):
        datos = self.client.crear_orden(
            mapper.cuerpo_orden(monto, moneda, referencia, descripcion),
            # Misma referencia = misma orden: un reintento no crea otra.
            request_id=f"quinana-{referencia}",
        )
        return OrdenCreada(id=datos["id"])

    def capturar_orden(self, orden_id):
        try:
            datos = self.client.capturar_orden(orden_id)
        except PagoRequestError as exc:
            if exc.codigo == "ORDER_ALREADY_CAPTURED":
                datos = self.client.ver_orden(orden_id)
            elif exc.codigo in mapper.RECHAZOS:
                return ResultadoCaptura(EstadoCaptura.RECHAZADA)
            else:
                raise
        return mapper.resultado_de_orden(datos)
