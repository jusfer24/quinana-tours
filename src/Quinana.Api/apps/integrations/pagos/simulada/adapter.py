"""Adapter simulado: aprueba todo sin red ni credenciales (PAGOS_PASARELA=simulada).

Sirve para desarrollar y probar el flujo completo, y demuestra que el sistema funciona con
cualquier PasarelaPago. Solo se permite con PAGOS_PERMITIR_SIMULADA (por defecto, en DEBUG):
en producción cobraría tours sin cobrar nada.
"""

import uuid

from django.conf import settings
from django.core.cache import cache

from ..base import EstadoCaptura, OrdenCreada, PasarelaPago, ResultadoCaptura
from ..exceptions import PagoConfigError, PagoRequestError

DURACION_ORDEN = 3 * 60 * 60


class SimuladaAdapter(PasarelaPago):
    nombre = "simulada"

    def __init__(self):
        if not settings.PAGOS_PERMITIR_SIMULADA:
            raise PagoConfigError("La pasarela simulada solo se permite en desarrollo.")

    def config_publica(self):
        return {}

    def crear_orden(self, *, monto, moneda, referencia, descripcion):
        orden_id = f"SIM-{uuid.uuid4().hex[:20].upper()}"
        cache.set(f"pagos:simulada:{orden_id}", {"monto": monto, "moneda": moneda}, DURACION_ORDEN)
        return OrdenCreada(id=orden_id)

    def capturar_orden(self, orden_id):
        orden = cache.get(f"pagos:simulada:{orden_id}")
        if orden is None:
            raise PagoRequestError(404, "ORDER_NOT_FOUND", "orden simulada inexistente o vencida")
        return ResultadoCaptura(
            estado=EstadoCaptura.APROBADA,
            referencia=f"CAP-{orden_id}",
            monto=orden["monto"],
            moneda=orden["moneda"],
        )
