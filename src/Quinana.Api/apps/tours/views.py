"""Controladores (C del patrón MVC) del catálogo: tours y destinos.

Forman parte del panel interno (/crm/catalogo/tours/, /destinos/ y /categorias/). Lo que se
edita aquí es lo que muestra el sitio público (lo lee de /api/tours/ y /api/destinos/). Sin sesión, todas las vistas
redirigen a LOGIN_URL: el "Acceso del equipo" del sitio público (/login#equipo).

- Listar: solo el personal (StaffRequiredMixin, is_staff); un viajero recibe 403.
  La plantilla solo muestra "Nuevo tour", "Editar" y "Eliminar" a quien tiene permiso.
- Crear, editar y eliminar: además, PermissionRequiredMixin; sin el permiso del modelo, 403.
"""

from django.contrib import messages
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db.models import Count
from django.shortcuts import redirect
from django.urls import reverse, reverse_lazy
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from crm.mixins import StaffRequiredMixin

from django.db import transaction

from .forms import CategoriaForm, DestinationForm, GaleriaFormSet, ItinerarioFormSet, TourFiltroForm, TourForm
from .models import Categoria, Destination, Tour


class FotoMixin:
    """Al guardar, borra del almacenamiento la foto que se reemplazó o se quitó.

    Django no borra archivos por su cuenta: sin esto, cada cambio de foto dejaría la vieja.
    """

    def form_valid(self, form):
        anterior = ""
        if form.instance.pk:
            anterior = type(form.instance).objects.filter(pk=form.instance.pk).values_list("foto", flat=True).first() or ""
        response = super().form_valid(form)
        if anterior and anterior != self.object.foto.name:
            self.object.foto.storage.delete(anterior)
        return response


class TourDetalleMixin:
    """Itinerario por días, incluye / no incluye y galería en el mismo formulario del tour.

    Se guarda todo junto (transacción): si algo tiene errores, no se guarda nada.
    """

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["volver_url"] = url_lista_tours(self.request)
        instancia = self.object if getattr(self, "object", None) else None
        enviado = self.request.method == "POST"
        for nombre, clase, prefijo in (("itinerario", ItinerarioFormSet, "dias"), ("galeria", GaleriaFormSet, "galeria")):
            if nombre in context:
                continue
            if enviado and f"{prefijo}-TOTAL_FORMS" in self.request.POST:
                context[nombre] = clase(self.request.POST, self.request.FILES, instance=instancia, prefix=prefijo)
            else:
                context[nombre] = clase(instance=instancia, prefix=prefijo)
        return context

    def _formset(self, clase, prefijo, form):
        """El formset del POST, o None si el envío no lo trae (no se toca lo guardado)."""
        if f"{prefijo}-TOTAL_FORMS" not in self.request.POST:
            return None
        return clase(self.request.POST, self.request.FILES, instance=form.instance, prefix=prefijo)

    def form_valid(self, form):
        itinerario = self._formset(ItinerarioFormSet, "dias", form)
        galeria = self._formset(GaleriaFormSet, "galeria", form)
        formsets = [f for f in (itinerario, galeria) if f is not None]
        if not all(f.is_valid() for f in formsets):
            contexto = {"form": form}
            if itinerario is not None:
                contexto["itinerario"] = itinerario
            if galeria is not None:
                contexto["galeria"] = galeria
            return self.render_to_response(self.get_context_data(**contexto))
        # Fotos de la galería que se reemplazan o se quitan: se borran del almacenamiento al final.
        archivos_viejos = []
        for f in galeria.forms if galeria is not None else []:
            if f.instance.pk and ("foto" in f.changed_data or f in galeria.deleted_forms):
                archivos_viejos.append(type(f.instance).objects.get(pk=f.instance.pk).foto)
        with transaction.atomic():
            response = super().form_valid(form)
            for formset in formsets:
                formset.instance = self.object
                formset.save()
            if "incluye" in self.request.POST or "no_incluye" in self.request.POST:
                form.guardar_inclusiones(self.object)
        for archivo in archivos_viejos:
            if archivo:
                archivo.storage.delete(archivo.name)
        return response


# R - Read (Listar tours)
CLAVE_FILTRO = "tours_filtro"  # en la sesión: los filtros de la lista, para volver a ella


def url_lista_tours(request):
    """La lista de tours con los últimos filtros que usó el equipo (al guardar o volver)."""
    filtro = request.session.get(CLAVE_FILTRO, "")
    return reverse("tour_list") + (f"?{filtro}" if filtro else "")


class TourListView(StaffRequiredMixin, ListView):
    """Tours del CRM: buscar, filtrar (destino, tipo, estado, duración), ordenar y paginar."""

    seccion = "tours"
    model = Tour
    template_name = "tour_list.html"
    context_object_name = "tours"
    paginate_by = 12

    def get_filtro(self):
        if not hasattr(self, "_filtro"):
            self._filtro = TourFiltroForm(self.request.GET or None)
        return self._filtro

    def get_queryset(self):
        queryset = Tour.objects.select_related("destination").prefetch_related("categorias")
        return self.get_filtro().filtrar(queryset)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["filtro"] = self.get_filtro()
        params = self.request.GET.copy()
        params.pop("page", None)
        context["querystring"] = params.urlencode()
        context["total_tours"] = Tour.objects.count()
        context["borradores"] = Tour.objects.filter(publicado=False).count()
        # Se recuerda la lista (filtros y página) para volver a ella al editar o crear.
        self.request.session[CLAVE_FILTRO] = self.request.GET.urlencode()
        return context


# C - Create (Crear tour)
class TourCreateView(StaffRequiredMixin, PermissionRequiredMixin, TourDetalleMixin, FotoMixin, SuccessMessageMixin, CreateView):
    seccion = "tours"
    permission_required = "tours.add_tour"
    model = Tour
    form_class = TourForm
    template_name = "tour_form.html"
    success_url = reverse_lazy("tour_list")

    def get_success_url(self):
        return url_lista_tours(self.request)
    success_message = "Creado correctamente\nTour «%(title)s»"


# U - Update (Actualizar tour)
class TourUpdateView(StaffRequiredMixin, PermissionRequiredMixin, TourDetalleMixin, FotoMixin, SuccessMessageMixin, UpdateView):
    seccion = "tours"
    permission_required = "tours.change_tour"
    model = Tour
    form_class = TourForm
    template_name = "tour_form.html"
    success_url = reverse_lazy("tour_list")

    def get_success_url(self):
        return url_lista_tours(self.request)
    success_message = "Actualizado correctamente\nTour «%(title)s»"


# D - Delete (Eliminar tour)
class TourDeleteView(StaffRequiredMixin, PermissionRequiredMixin, DeleteView):
    seccion = "tours"
    permission_required = "tours.delete_tour"
    model = Tour
    template_name = "tour_confirm_delete.html"
    context_object_name = "tour"
    success_url = reverse_lazy("tour_list")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["volver_url"] = url_lista_tours(self.request)
        return context

    def get_success_url(self):
        return url_lista_tours(self.request)

    def form_valid(self, form):
        if self.object.cotizaciones.exists():
            messages.error(
                self.request,
                f"«{self.object.title}» tiene cotizaciones y no se puede eliminar.",
            )
            return redirect(url_lista_tours(self.request))
        foto = self.object.foto
        galeria = [f.foto for f in self.object.galeria.all()]
        messages.success(self.request, f"Eliminado correctamente\nTour «{self.object.title}»")
        response = super().form_valid(form)
        for archivo in [foto, *galeria]:
            if archivo:
                archivo.storage.delete(archivo.name)
        return response


# ---------------------------------------------------------------- Destinos

class DestinationListView(StaffRequiredMixin, ListView):
    seccion = "destinos"
    model = Destination
    template_name = "destino_list.html"
    context_object_name = "destinos"

    def get_queryset(self):
        # Con Count, Django ignora el ordering del modelo: se repite para seguir el orden del sitio.
        return super().get_queryset().annotate(num_tours=Count("tours")).order_by("orden", "name")


class DestinationCreateView(StaffRequiredMixin, PermissionRequiredMixin, FotoMixin, SuccessMessageMixin, CreateView):
    seccion = "destinos"
    permission_required = "tours.add_destination"
    model = Destination
    form_class = DestinationForm
    template_name = "destino_form.html"
    success_url = reverse_lazy("destino_list")
    success_message = "Creado correctamente\nDestino «%(name)s»"


class DestinationUpdateView(StaffRequiredMixin, PermissionRequiredMixin, FotoMixin, SuccessMessageMixin, UpdateView):
    seccion = "destinos"
    permission_required = "tours.change_destination"
    model = Destination
    form_class = DestinationForm
    template_name = "destino_form.html"
    success_url = reverse_lazy("destino_list")
    success_message = "Actualizado correctamente\nDestino «%(name)s»"


class DestinationDeleteView(StaffRequiredMixin, PermissionRequiredMixin, DeleteView):
    seccion = "destinos"
    permission_required = "tours.delete_destination"
    model = Destination
    template_name = "destino_confirm_delete.html"
    context_object_name = "destino"
    success_url = reverse_lazy("destino_list")

    def form_valid(self, form):
        # Un destino con tours no se borra (on_delete=PROTECT): primero hay que moverlos.
        if self.object.tours.exists():
            messages.error(self.request, f"«{self.object.name}» tiene tours. Muévelos a otro destino antes de eliminarlo.")
            return redirect("destino_list")
        foto = self.object.foto
        messages.success(self.request, f"Eliminado correctamente\nDestino «{self.object.name}»")
        response = super().form_valid(form)
        if foto:
            foto.storage.delete(foto.name)
        return response


# ---------------------------------------------------------------- Categorías

class CategoriaListView(StaffRequiredMixin, ListView):
    seccion = "categorias"
    model = Categoria
    template_name = "categoria_list.html"
    context_object_name = "categorias"

    def get_queryset(self):
        return super().get_queryset().annotate(num_tours=Count("tours")).order_by("orden", "nombre")


class CategoriaCreateView(StaffRequiredMixin, PermissionRequiredMixin, SuccessMessageMixin, CreateView):
    seccion = "categorias"
    permission_required = "tours.add_categoria"
    model = Categoria
    form_class = CategoriaForm
    template_name = "categoria_form.html"
    success_url = reverse_lazy("categoria_list")
    success_message = "Creada correctamente\nCategoría «%(nombre)s»"


class CategoriaUpdateView(StaffRequiredMixin, PermissionRequiredMixin, SuccessMessageMixin, UpdateView):
    seccion = "categorias"
    permission_required = "tours.change_categoria"
    model = Categoria
    form_class = CategoriaForm
    template_name = "categoria_form.html"
    success_url = reverse_lazy("categoria_list")
    success_message = "Actualizada correctamente\nCategoría «%(nombre)s»"


class CategoriaDeleteView(StaffRequiredMixin, PermissionRequiredMixin, DeleteView):
    """Borrar una categoría solo la quita de sus tours: los tours no se tocan."""

    seccion = "categorias"
    permission_required = "tours.delete_categoria"
    model = Categoria
    template_name = "categoria_confirm_delete.html"
    context_object_name = "categoria"
    success_url = reverse_lazy("categoria_list")

    def form_valid(self, form):
        messages.success(self.request, f"Eliminada correctamente\nCategoría «{self.object.nombre}»")
        return super().form_valid(form)
