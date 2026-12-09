from django.urls import path, re_path

from .api import CapturaPagoView, ConfigPagoView, OrdenPagoView, ResumenPagoView

urlpatterns = [
    path("config/", ConfigPagoView.as_view(), name="api_pagos_config"),
    path("resumen/", ResumenPagoView.as_view(), name="api_pagos_resumen"),
    path("ordenes/", OrdenPagoView.as_view(), name="api_pagos_ordenes"),
    # El id va en la URL de la pasarela: solo letras, números y guiones.
    re_path(r"^ordenes/(?P<orden_id>[A-Za-z0-9-]{1,64})/captura/$", CapturaPagoView.as_view(), name="api_pagos_captura"),
]
