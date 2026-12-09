"""Errores de las pasarelas. Cada Adapter traduce los de su proveedor a estos.

Los mensajes nunca incluyen credenciales ni datos del comprador.
"""


class PagoError(Exception):
    """Base de todos los errores de pago."""


class PagoConfigError(PagoError):
    """Faltan credenciales o la pasarela configurada no existe."""


class PagoRequestError(PagoError):
    """La pasarela respondió con un error HTTP. `codigo` es el código del proveedor (p. ej. INSTRUMENT_DECLINED)."""

    def __init__(self, status_code, codigo, mensaje):
        self.status_code = status_code
        self.codigo = codigo
        super().__init__(f"HTTP {status_code} {codigo}: {mensaje}"[:300])


class PagoTimeoutError(PagoError):
    """La pasarela no respondió a tiempo."""


class PagoConnectionError(PagoError):
    """No se pudo conectar con la pasarela."""
