"""Rutas del panel interno (/crm/)."""

from django.urls import include, path

from tours.urls import categoria_urlpatterns, destino_urlpatterns

from .views import InicioView, LeadCreateView, LeadDetailView, LeadEmbudoView, LeadListView
from .views_equipo import EquipoListView, MiembroContrasenaView, MiembroCreateView, MiembroUpdateView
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
    # Beneficios (en el código se llaman Regalo / regalo_*).
    path("beneficios/", RegaloListView.as_view(), name="regalo_list"),
    path("beneficios/nuevo/", RegaloCreateView.as_view(), name="regalo_create"),
    path("beneficios/<int:pk>/", RegaloDetailView.as_view(), name="regalo_detail"),
    path("beneficios/<int:pk>/retirar/", RegaloDeleteView.as_view(), name="regalo_delete"),
    path("beneficios/entregas/<int:pk>/", RegaloEntregaAccionView.as_view(), name="regalo_entrega_accion"),
    path("equipo/", EquipoListView.as_view(), name="equipo_list"),
    path("equipo/nueva/", MiembroCreateView.as_view(), name="equipo_create"),
    path("equipo/<int:pk>/", MiembroUpdateView.as_view(), name="equipo_update"),
    path("equipo/<int:pk>/contrasena/", MiembroContrasenaView.as_view(), name="equipo_contrasena"),
    path("catalogo/tours/", include("tours.urls")),
    path("catalogo/destinos/", include(destino_urlpatterns)),
    path("catalogo/categorias/", include(categoria_urlpatterns)),
]
