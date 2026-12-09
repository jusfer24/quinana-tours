from django.apps import AppConfig


class PagosConfig(AppConfig):
    """Pagos en línea con el patrón Adapter (ver base.py). Sin modelos propios: usa tours.PagoHito."""

    name = "integrations.pagos"
    label = "pagos"
