"""Cliente HTTP mínimo de la API CRM de HubSpot (token de Private App / Service Key).

Aquí viven las rutas, la autenticación, el timeout y la traducción de errores HTTP;
el resto de la integración no conoce URLs ni requests.
"""

import requests
from django.conf import settings

from .exceptions import (
    HubSpotConfigError,
    HubSpotConnectionError,
    HubSpotRequestError,
    HubSpotTimeoutError,
)

BASE_URL = "https://api.hubapi.com"
TIMEOUT_SEGUNDOS = 10
CONTACT_PROPERTIES = ["email", "firstname", "lastname", "phone"]
DEAL_PROPERTIES = ["dealname", "quinana_lead_id", "pipeline", "dealstage"]


class HubSpotClient:
    def __init__(self, token=None, timeout=TIMEOUT_SEGUNDOS, session=None):
        self.token = token if token is not None else settings.HUBSPOT_ACCESS_TOKEN
        if not self.token:
            raise HubSpotConfigError("HUBSPOT_ACCESS_TOKEN no está configurado.")
        self.timeout = timeout
        self.session = session or requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        })

    def _request(self, method, path, json=None):
        try:
            resp = self.session.request(method, BASE_URL + path, json=json, timeout=self.timeout)
        except requests.Timeout as exc:
            raise HubSpotTimeoutError(f"Timeout en {method} {path}") from exc
        except requests.RequestException as exc:
            raise HubSpotConnectionError(f"Error de conexión en {method} {path}: {type(exc).__name__}") from exc
        if resp.status_code >= 400:
            # Solo el "message" de HubSpot (sin el cuerpo enviado, que lleva datos personales).
            try:
                mensaje = resp.json().get("message", "")
            except ValueError:
                mensaje = ""
            raise HubSpotRequestError(resp.status_code, f"{method} {path} {mensaje}"[:300])
        if resp.status_code == 204 or not resp.content:
            return {}
        return resp.json()

    def _buscar_uno(self, objeto, propiedad, valor, propiedades):
        data = self._request("POST", f"/crm/v3/objects/{objeto}/search", json={
            "filterGroups": [{"filters": [{"propertyName": propiedad, "operator": "EQ", "value": valor}]}],
            "properties": propiedades,
            "limit": 1,
        })
        resultados = data.get("results") or []
        return resultados[0] if resultados else None

    # --- Contacts ---
    def buscar_contacto_por_email(self, email):
        return self._buscar_uno("contacts", "email", email, CONTACT_PROPERTIES)

    def crear_contacto(self, propiedades):
        return self._request("POST", "/crm/v3/objects/contacts", json={"properties": propiedades})

    def actualizar_contacto(self, contact_id, propiedades):
        return self._request("PATCH", f"/crm/v3/objects/contacts/{contact_id}", json={"properties": propiedades})

    # --- Deals ---
    def buscar_deal_por_lead_id(self, lead_id):
        return self._buscar_uno("deals", "quinana_lead_id", str(lead_id), DEAL_PROPERTIES)

    def crear_deal(self, propiedades):
        return self._request("POST", "/crm/v3/objects/deals", json={"properties": propiedades})

    def actualizar_deal(self, deal_id, propiedades):
        return self._request("PATCH", f"/crm/v3/objects/deals/{deal_id}", json={"properties": propiedades})

    # --- Asociaciones (v4, asociación por defecto; idempotente) ---
    def asociar_deal_con_contacto(self, deal_id, contact_id):
        return self._request("PUT", f"/crm/v4/objects/deals/{deal_id}/associations/default/contacts/{contact_id}")
