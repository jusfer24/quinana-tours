"""Clientes y Regalos del panel interno (CRM).

- Clientes: viajeros con cuenta en el sitio (no son del equipo). Lista con filtros y la ficha de
  cada uno: preferencias, favoritos, recomendaciones, cotizaciones y regalos recibidos.
- Regalos: beneficios que el equipo envía a uno, varios o todos los clientes; el viajero los ve
  en el círculo de regalos del sitio como una notificación (ver accounts/views.py: regalos_de).

Ver listas y fichas: personal (is_staff). Crear o retirar regalos: permisos del modelo Regalo.
"""

from django.contrib import messages
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import redirect
from django.urls import reverse
from django.views.generic import CreateView, DeleteView, DetailView, ListView

from accounts.views import favoritos_de, recomendados_para
from tours.models import DESCUENTO_BIENVENIDA, LeadCotizacion, Regalo, RegaloEntregado, Tour, bienvenida_pendiente

from .forms_clientes import ClienteFiltroForm, RegaloForm, clientes
from .mixins import StaffRequiredMixin


class ClienteListView(StaffRequiredMixin, ListView):
    template_name = "crm/cliente_list.html"
    context_object_name = "clientes"
    paginate_by = 25
    seccion = "clientes"

    def get_filtro(self):
        if not hasattr(self, "_filtro"):
            self._filtro = ClienteFiltroForm(self.request.GET or None)
        return self._filtro

    def get_queryset(self):
        return self.get_filtro().filtrar(
            clientes().select_related("perfil_viajero__destino_preferido").prefetch_related("perfil_viajero__intereses")
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["filtro"] = self.get_filtro()
        context["total_clientes"] = clientes().count()
        context["descuento_bienvenida"] = DESCUENTO_BIENVENIDA
        params = self.request.GET.copy()
        params.pop("page", None)
        context["querystring"] = params.urlencode()
        return context


class ClienteDetailView(StaffRequiredMixin, DetailView):
    template_name = "crm/cliente_detail.html"
    context_object_name = "cliente"
    seccion = "clientes"

    def get_queryset(self):
        return clientes().select_related("perfil_viajero__destino_preferido")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        cliente = self.object
        favoritos = favoritos_de(cliente)
        recomendados = recomendados_para(cliente, favoritos)
        por_id = Tour.objects.in_bulk(favoritos + recomendados)
        context.update({
            "perfil": getattr(cliente, "perfil_viajero", None),
            "favoritos": [por_id[i] for i in favoritos if i in por_id],
            "recomendados": [por_id[i] for i in recomendados if i in por_id],
            # Sus cotizaciones: las que pidió con su cuenta y las de su mismo correo.
            "cotizaciones": LeadCotizacion.objects.filter(Q(usuario=cliente) | Q(email_cliente__iexact=cliente.email))
            .select_related("tour", "regalo").order_by("-created_at"),
            "regalos": cliente.regalos.select_related("regalo__tour").order_by("-entregado"),
            "bienvenida": bienvenida_pendiente(cliente),
        })
        return context


# ---------- Regalos ----------

class RegaloListView(StaffRequiredMixin, ListView):
    template_name = "crm/regalo_list.html"
    context_object_name = "regalos"
    paginate_by = 20
    seccion = "regalos"

    def get_queryset(self):
        return Regalo.objects.select_related("tour", "creado_por").annotate(
            n_entregas=Count("entregas", distinct=True),
            n_leidos=Count("entregas", filter=Q(entregas__leido__isnull=False), distinct=True),
            n_usados=Count("cotizaciones", distinct=True),
        ).order_by("-creado")


class RegaloCreateView(StaffRequiredMixin, PermissionRequiredMixin, CreateView):
    """Nuevo regalo. Con ?para=1,2,3 o ?c=… llega con esos clientes ya elegidos; con ?todos=1, para todos."""

    model = Regalo
    form_class = RegaloForm
    template_name = "crm/regalo_form.html"
    permission_required = "tours.add_regalo"
    seccion = "regalos"

    def get_initial(self):
        initial = super().get_initial()
        # ?para=1,2,3 (desde la ficha) o ?c=1&c=2 (casillas de la lista de clientes).
        pedidos = self.request.GET.get("para", "").split(",") + self.request.GET.getlist("c")
        ids = [i for i in pedidos if i.isdigit()]
        if ids:
            initial["destinatarios"] = list(clientes().filter(pk__in=ids))
        if self.request.GET.get("todos"):
            initial["para"] = RegaloForm.PARA_TODOS
        return initial

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["total_clientes"] = clientes().count()
        return context

    @transaction.atomic
    def form_valid(self, form):
        form.instance.creado_por = self.request.user
        self.object = form.save()
        destinatarios = form.lista_destinatarios()
        RegaloEntregado.objects.bulk_create(
            [RegaloEntregado(regalo=self.object, usuario=u) for u in destinatarios], ignore_conflicts=True
        )
        n = len(destinatarios)
        messages.success(self.request, f"Regalo «{self.object.titulo}» enviado a {n} cliente{'s' if n != 1 else ''}.")
        return redirect("regalo_detail", self.object.pk)


class RegaloDetailView(StaffRequiredMixin, DetailView):
    model = Regalo
    template_name = "crm/regalo_detail.html"
    context_object_name = "regalo"
    seccion = "regalos"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        entregas = list(self.object.entregas.select_related("usuario").order_by("usuario__first_name", "usuario__email"))
        # Cotizaciones pedidas con este regalo, por viajero.
        usados = {}
        for lead in self.object.cotizaciones.select_related("tour").order_by("-created_at"):
            usados.setdefault(lead.usuario_id, lead)
        for entrega in entregas:
            entrega.cotizacion = usados.get(entrega.usuario_id)
        context.update({
            "entregas": entregas,
            "n_leidos": sum(1 for e in entregas if e.leido),
            "n_usados": len(usados),
        })
        return context


class RegaloDeleteView(StaffRequiredMixin, PermissionRequiredMixin, DeleteView):
    """Retira el regalo: desaparece de la bandeja de todos sus clientes (las cotizaciones quedan)."""

    model = Regalo
    template_name = "crm/regalo_confirm_delete.html"
    context_object_name = "regalo"
    permission_required = "tours.delete_regalo"
    seccion = "regalos"

    def get_success_url(self):
        messages.success(self.request, f"Regalo «{self.object.titulo}» retirado.")
        return reverse("regalo_list")
