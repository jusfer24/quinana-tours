"""Adaptee: cliente HTTP mínimo de la API Orders v2 de PayPal.

Aquí viven las URLs, el OAuth (client_credentials), el timeout y la traducción de errores HTTP.
Habla en el JSON de PayPal; PayPalAdapter lo traduce a la interfaz del sistema.
"""

import requests
from django.conf import settings
from django.core.cache import cache

from ..exceptions import PagoConfigError, PagoConnectionError, PagoRequestError, PagoTimeoutError

ENTORNOS = {
    "sandbox": "https://api-m.sandbox.paypal.com",
    "live": "https://api-m.paypal.com",
}
TIMEOUT_SEGUNDOS = 15


class PayPalClient:
    def __init__(self, client_id=None, secret=None, entorno=None, session=None, timeout=TIMEOUT_SEGUNDOS):
        self.client_id = client_id if client_id is not None else settings.PAYPAL_CLIENT_ID
        self.secret = secret if secret is not None else settings.PAYPAL_SECRET
        if not self.client_id or not self.secret:
            raise PagoConfigError("Faltan PAYPAL_CLIENT_ID o PAYPAL_SECRET.")
        entorno = entorno or settings.PAYPAL_ENTORNO
        if entorno not in ENTORNOS:
            raise PagoConfigError(f"PAYPAL_ENTORNO debe ser {' o '.join(ENTORNOS)}.")
        self.base_url = ENTORNOS[entorno]
        self.timeout = timeout
        self.session = session or requests.Session()
        self._clave_token = f"pagos:paypal:token:{entorno}:{self.client_id}"

    def _enviar(self, method, path, **kwargs):
        try:
            resp = self.session.request(method, self.base_url + path, timeout=self.timeout, **kwargs)
        except requests.Timeout as exc:
            raise PagoTimeoutError(f"Timeout en {method} {path}") from exc
        except requests.RequestException as exc:
            raise PagoConnectionError(f"Error de conexión en {method} {path}: {type(exc).__name__}") from exc
        if resp.status_code >= 400:
            try:
                cuerpo = resp.json()
            except ValueError:
                cuerpo = {}
            detalles = cuerpo.get("details") or [{}]
            codigo = detalles[0].get("issue") or cuerpo.get("name") or cuerpo.get("error") or ""
            raise PagoRequestError(resp.status_code, codigo, f"{method} {path}")
        return resp.json() if resp.content else {}

    def _token(self):
        token = cache.get(self._clave_token)
        if token:
            return token
        datos = self._enviar(
            "POST", "/v1/oauth2/token",
            data={"grant_type": "client_credentials"},
            auth=(self.client_id, self.secret),
        )
        token = datos["access_token"]
        # PayPal lo da por ~9 h; se renueva 5 min antes.
        cache.set(self._clave_token, token, max(int(datos.get("expires_in", 0)) - 300, 60))
        return token

    def _api(self, method, path, json=None, request_id=None):
        def enviar():
            headers = {"Authorization": f"Bearer {self._token()}", "Content-Type": "application/json"}
            if request_id:
                headers["PayPal-Request-Id"] = request_id
            return self._enviar(method, path, json=json, headers=headers)

        try:
            return enviar()
        except PagoRequestError as exc:
            if exc.status_code != 401:
                raise
            cache.delete(self._clave_token)  # token revocado o vencido antes de tiempo
            return enviar()

    def crear_orden(self, cuerpo, request_id):
        return self._api("POST", "/v2/checkout/orders", json=cuerpo, request_id=request_id)

    def capturar_orden(self, orden_id):
        return self._api("POST", f"/v2/checkout/orders/{orden_id}/capture", json={})

    def ver_orden(self, orden_id):
        return self._api("GET", f"/v2/checkout/orders/{orden_id}")
