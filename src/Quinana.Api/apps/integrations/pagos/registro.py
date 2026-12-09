"""Registro de Adapters: elige la pasarela según PAGOS_PASARELA.

Para sumar una pasarela (p. ej. Stripe): crear stripe/adapter.py con una subclase de
PasarelaPago y agregarla a PASARELAS.
"""

from django.conf import settings

from .base import PasarelaPago
from .exceptions import PagoConfigError
from .paypal.adapter import PayPalAdapter
from .simulada.adapter import SimuladaAdapter

PASARELAS: dict[str, type[PasarelaPago]] = {
    adapter.nombre: adapter for adapter in (PayPalAdapter, SimuladaAdapter)
}


def obtener_pasarela(nombre=None) -> PasarelaPago:
    nombre = nombre or settings.PAGOS_PASARELA
    try:
        adapter = PASARELAS[nombre]
    except KeyError:
        raise PagoConfigError(f"Pasarela desconocida: {nombre!r}.") from None
    return adapter()
