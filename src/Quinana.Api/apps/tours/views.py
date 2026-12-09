from abc import ABC, abstractmethod

from django.contrib import messages
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db import transaction
from django.db.models import Count
from django.shortcuts import redirect
from django.urls import reverse, reverse_lazy
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from crm.mixins import FiltroMixin, StaffRequiredMixin

from .almacen import AlmacenFotos
from .forms import CategoriaForm, DestinationForm, GaleriaFormSet, ItinerarioFormSet, TourFiltroForm, TourForm
from .models import Categoria, Destination, Tour


almacen = AlmacenFotos()


class FotoMixin:
    def form_valid(self, form):
        anterior = almacen.guardada(form.instance)  # 1. ¿qué foto había?
        response = super().form_valid(form)  # 2. guarda el formulario (lo normal de Django)
        almacen.reemplazar(anterior, self.object)  # 3. si cambió, el encargado borra la vieja
        return response


# Patrón (Template Method): el orden del borrado es fijo aquí; cada vista solo responde las preguntas que cambian.
# Antes: Tour, Destino y Categoría repetían su propio form_valid con el mismo flujo; ver docs/patron-template-method.md
class BorradoSeguroMixin(ABC):
    def form_valid(self, form):
        motivo = self.motivo_bloqueo()  # 1. ¿hay algo que impida borrarlo?
        if motivo:
            messages.error(self.request, motivo)
            return redirect(self.get_success_url())
        fotos = self.fotos_a_borrar()  # 2. se piden ANTES: borrado el registro, ya no se sabe cuáles eran
        messages.success(self.request, self.mensaje_exito())  # 3. el aviso verde
        response = super().form_valid(form)  # 4. el borrado normal de Django
        almacen.borrar(*fotos)  # 5. recién ahora se limpian los archivos
        return response

    def motivo_bloqueo(self):  # gancho opcional: texto vacío = nada impide borrarlo
        return ""

    def fotos_a_borrar(self):  # gancho opcional: por defecto no tiene fotos
        return []

    @abstractmethod
    def mensaje_exito(self):
        """OBLIGATORIO: el texto del aviso, p. ej. «Eliminado correctamente\\nTour «Quilotoa»»."""


class TourDetalleMixin:
    """Todo en una transacción: si algo tiene errores, no se guarda nada."""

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
        """None si el POST no lo trae: no se toca lo guardado."""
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
        almacen.borrar(*archivos_viejos)
        return response


CLAVE_FILTRO = "tours_filtro"


def url_lista_tours(request):
    filtro = request.session.get(CLAVE_FILTRO, "")
    return reverse("tour_list") + (f"?{filtro}" if filtro else "")


class TourListView(StaffRequiredMixin, FiltroMixin, ListView):
    seccion = "tours"
    model = Tour
    template_name = "tour_list.html"
    context_object_name = "tours"
    paginate_by = 12
    filtro_class = TourFiltroForm

    def get_queryset(self):
        queryset = Tour.objects.select_related("destination").prefetch_related("categorias")
        return self.get_filtro().filtrar(queryset)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["total_tours"] = Tour.objects.count()
        context["borradores"] = Tour.objects.filter(publicado=False).count()
        self.request.session[CLAVE_FILTRO] = self.request.GET.urlencode()
        return context


# Clean Code (DRY): crear y editar un tour comparten toda la configuración; solo cambian permiso y mensaje.
class TourFormularioMixin(StaffRequiredMixin, PermissionRequiredMixin, TourDetalleMixin, FotoMixin, SuccessMessageMixin):
    seccion = "tours"
    model = Tour
    form_class = TourForm
    template_name = "tour_form.html"

    def get_success_url(self):
        return url_lista_tours(self.request)


class TourCreateView(TourFormularioMixin, CreateView):
    permission_required = "tours.add_tour"
    success_message = "Creado correctamente\nTour «%(title)s»"


class TourUpdateView(TourFormularioMixin, UpdateView):
    permission_required = "tours.change_tour"
    success_message = "Actualizado correctamente\nTour «%(title)s»"


class TourDeleteView(StaffRequiredMixin, PermissionRequiredMixin, BorradoSeguroMixin, DeleteView):
    seccion = "tours"
    permission_required = "tours.delete_tour"
    model = Tour
    template_name = "tour_confirm_delete.html"
    context_object_name = "tour"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["volver_url"] = url_lista_tours(self.request)
        return context

    def get_success_url(self):
        return url_lista_tours(self.request)

    def motivo_bloqueo(self):
        if self.object.cotizaciones.exists():
            return f"«{self.object.title}» tiene cotizaciones y no se puede eliminar."
        return ""

    def fotos_a_borrar(self):
        return almacen.del_tour(self.object)  # la portada y toda la galería

    def mensaje_exito(self):
        return f"Eliminado correctamente\nTour «{self.object.title}»"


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


class DestinationDeleteView(StaffRequiredMixin, PermissionRequiredMixin, BorradoSeguroMixin, DeleteView):
    seccion = "destinos"
    permission_required = "tours.delete_destination"
    model = Destination
    template_name = "destino_confirm_delete.html"
    context_object_name = "destino"
    success_url = reverse_lazy("destino_list")

    def motivo_bloqueo(self):
        # Un destino con tours no se borra (on_delete=PROTECT): primero hay que moverlos.
        if self.object.tours.exists():
            return f"«{self.object.name}» tiene tours. Muévelos a otro destino antes de eliminarlo."
        return ""

    def fotos_a_borrar(self):
        return [self.object.foto]

    def mensaje_exito(self):
        return f"Eliminado correctamente\nDestino «{self.object.name}»"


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


class CategoriaDeleteView(StaffRequiredMixin, PermissionRequiredMixin, BorradoSeguroMixin, DeleteView):
    seccion = "categorias"
    permission_required = "tours.delete_categoria"
    model = Categoria
    template_name = "categoria_confirm_delete.html"
    context_object_name = "categoria"
    success_url = reverse_lazy("categoria_list")

    # Sin bloqueo ni fotos: hereda los ganchos por defecto y solo da su mensaje.
    def mensaje_exito(self):
        return f"Eliminada correctamente\nCategoría «{self.object.nombre}»"
