"""Rutas del panel interno (/crm/)."""

from django.urls import include, path

from tours.urls import categoria_urlpatterns, destino_urlpatterns

from .views import InicioView, LeadCreateView, LeadDetailView, LeadEmbudoView, LeadListView
from .views_clientes import (
    ClienteDetailView,
    ClienteListView,
    RegaloCreateView,
    RegaloDeleteView,
    RegaloDetailView,
    RegaloEntregaAccionView,
    RegaloListView,
)

urlpatterns = [
    path("", InicioView.as_view(), name="crm_inicio"),
    path("cotizaciones/", LeadListView.as_view(), name="lead_list"),
    path("cotizaciones/embudo/", LeadEmbudoView.as_view(), name="lead_embudo"),
    path("cotizaciones/nueva/", LeadCreateView.as_view(), name="lead_create"),
    path("cotizaciones/<int:pk>/", LeadDetailView.as_view(), name="lead_detail"),
    path("clientes/", ClienteListView.as_view(), name="cliente_list"),
    path("clientes/<int:pk>/", ClienteDetailView.as_view(), name="cliente_detail"),
    path("regalos/", RegaloListView.as_view(), name="regalo_list"),
    path("regalos/nuevo/", RegaloCreateView.as_view(), name="regalo_create"),
    path("regalos/<int:pk>/", RegaloDetailView.as_view(), name="regalo_detail"),
    path("regalos/<int:pk>/retirar/", RegaloDeleteView.as_view(), name="regalo_delete"),
    path("regalos/entregas/<int:pk>/", RegaloEntregaAccionView.as_view(), name="regalo_entrega_accion"),
    path("catalogo/tours/", include("tours.urls")),
    path("catalogo/destinos/", include(destino_urlpatterns)),
    path("catalogo/categorias/", include(categoria_urlpatterns)),
]
