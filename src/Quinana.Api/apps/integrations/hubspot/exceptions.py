"""Errores propios de la integración. Los mensajes nunca incluyen el token ni datos personales."""


class HubSpotError(Exception):
    """Base de todos los errores de la integración."""


class HubSpotConfigError(HubSpotError):
    """Falta el token, el pipeline o la etapa inicial."""


class HubSpotRequestError(HubSpotError):
    """HubSpot respondió con un código HTTP de error."""

    def __init__(self, status_code, mensaje):
        self.status_code = status_code
        super().__init__(f"HTTP {status_code}: {mensaje}")


class HubSpotTimeoutError(HubSpotError):
    """HubSpot no respondió dentro del tiempo límite."""


class HubSpotConnectionError(HubSpotError):
    """No se pudo conectar con HubSpot."""


class DatosInvalidosError(HubSpotError):
    """El lead local no tiene los datos mínimos para sincronizarse (p. ej. email inválido)."""
