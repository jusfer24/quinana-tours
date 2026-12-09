"""Traducción entre los tipos del sistema (base.py) y el JSON de PayPal Orders v2."""

from decimal import Decimal

from ..base import EstadoCaptura, ResultadoCaptura

ESTADOS_CAPTURA = {
    "COMPLETED": EstadoCaptura.APROBADA,
    "PENDING": EstadoCaptura.PENDIENTE,
    "DECLINED": EstadoCaptura.RECHAZADA,
    "FAILED": EstadoCaptura.RECHAZADA,
}

# Códigos con los que PayPal rechaza el medio de pago: el comprador puede intentar con otro.
RECHAZOS = {"INSTRUMENT_DECLINED", "TRANSACTION_REFUSED", "PAYER_ACTION_REQUIRED"}


def cuerpo_orden(monto, moneda, referencia, descripcion):
    return {
        "intent": "CAPTURE",
        "purchase_units": [{
            "reference_id": referencia,
            "custom_id": referencia,
            "description": descripcion[:127],
            "amount": {"currency_code": moneda, "value": f"{monto:.2f}"},
        }],
        # Un tour no se envía: PayPal no debe pedir dirección.
        "application_context": {"shipping_preference": "NO_SHIPPING", "brand_name": "Quinana Tours"},
    }


def resultado_de_orden(orden):
    """La captura de una orden (respuesta de capture o de GET order) como ResultadoCaptura."""
    capturas = [
        captura
        for unidad in orden.get("purchase_units", [])
        for captura in (unidad.get("payments") or {}).get("captures", [])
    ]
    if not capturas:
        return ResultadoCaptura(EstadoCaptura.PENDIENTE)
    captura = capturas[0]
    monto = captura.get("amount") or {}
    return ResultadoCaptura(
        estado=ESTADOS_CAPTURA.get(captura.get("status"), EstadoCaptura.PENDIENTE),
        referencia=captura.get("id", ""),
        monto=Decimal(monto["value"]) if "value" in monto else None,
        moneda=monto.get("currency_code", ""),
    )
