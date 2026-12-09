import re

from django.contrib import messages
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.views.generic import CreateView, DetailView, ListView, TemplateView

from tours.models import LeadCotizacion, PagoHito

from . import metricas, services
from .acciones import AccionLead
from .forms import LeadFiltroForm, LeadForm
from .mixins import FichaFlotanteMixin, FiltroMixin, StaffRequiredMixin, destino_seguro

Estado = LeadCotizacion.EstadoEmbudo


class InicioView(StaffRequiredMixin, TemplateView):
    template_name = "crm/inicio.html"
    seccion = "inicio"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(metricas.PanelMetricas(
            self.request.user,
            self.request.GET.get("periodo", metricas.PERIODO_INICIAL),
            mes=self.request.GET.get("mes"),
        ).contexto())
        return context


class LeadFiltradoMixin(FiltroMixin):
    filtro_class = LeadFiltroForm

    def leads_filtrados(self):
        queryset = LeadCotizacion.objects.select_related("tour", "responsable", "regalo")
        return self.get_filtro().filtrar(queryset, self.request.user)


class LeadListView(StaffRequiredMixin, LeadFiltradoMixin, ListView):
    template_name = "crm/lead_list.html"
    seccion = "cotizaciones"
    context_object_name = "leads"
    paginate_by = 20

    def get_queryset(self):
        return self.leads_filtrados()


class LeadEmbudoView(StaffRequiredMixin, LeadFiltradoMixin, TemplateView):
    template_name = "crm/lead_embudo.html"
    seccion = "cotizaciones"
    DIAS_CERRADAS = 30

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        leads = self.leads_filtrados()
        columnas = []
        for estado in services.ESTADOS_ABIERTOS:
            items = list(leads.filter(estado_embudo=estado).order_by("created_at"))
            for lead in items:
                lead.siguiente = services.siguiente_estado(lead)
            columnas.append({
                "estado": estado,
                "leads": items,
                "valor": sum((lead.valor_estimado for lead in items), 0),
            })
        desde = timezone.now() - timezone.timedelta(days=self.DIAS_CERRADAS)
        cerradas = list(leads.filter(estado_embudo=Estado.CERRADA, fecha_cierre__gte=desde).order_by("-fecha_cierre"))
        columnas.append({
            "estado": Estado.CERRADA,
            "leads": cerradas,
            "ganadas": sum(1 for lead in cerradas if lead.resultado_cierre == LeadCotizacion.ResultadoCierre.GANADA),
        })
        context["columnas"] = columnas
        context["dias_cerradas"] = self.DIAS_CERRADAS
        return context


class LeadCreateView(StaffRequiredMixin, PermissionRequiredMixin, CreateView):
    permission_required = "tours.add_leadcotizacion"
    template_name = "crm/lead_form.html"
    seccion = "cotizaciones"
    form_class = LeadForm

    @transaction.atomic
    def form_valid(self, form):
        response = super().form_valid(form)
        services.registrar_creacion(self.object, self.request.user)
        if self.object.responsable:
            services.agregar_nota(
                self.object, f"Responsable inicial: {services.nombre_de(self.object.responsable)}.", self.request.user
            )
        messages.success(self.request, f"Cotización de {self.object.nombre_cliente} registrada.")
        return response

    def get_success_url(self):
        return reverse("lead_detail", args=[self.object.pk])


class LeadDetailView(StaffRequiredMixin, FichaFlotanteMixin, DetailView):
    template_name = "crm/lead_detail.html"
    seccion = "cotizaciones"
    context_object_name = "lead"

    def get_queryset(self):
        return LeadCotizacion.objects.select_related("tour__destination", "responsable")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        lead = self.object
        contactos = list(lead.contactos.all())
        for contacto in contactos:
            contacto.whatsapp = re.sub(r"\D", "", contacto.telefono)
        pagos = list(lead.pagos.all())
        context.update({
            "contactos": contactos,
            "pasajeros": lead.pasajeros.all(),
            "pagos": pagos,
            "total_aprobado": sum(
                (p.monto for p in pagos if p.estado_transaccion == PagoHito.EstadoTransaccion.APROBADA), 0
            ),
            "actividades": lead.actividades.select_related("autor"),
            "siguiente": services.siguiente_estado(lead),
            "viaje_pasado": lead.fecha_estimada < timezone.localdate(),
        })
        for clase in AccionLead.todas():  # recorre la lista de acciones, sean cuales sean
            form = clase.form_inicial(lead)
            if form is not None:
                context.setdefault(f"form_{clase.clave}", form)
        return context

    def post(self, request, *args, **kwargs):
        self.object = lead = self.get_object()
        clase = AccionLead.buscar(request.POST.get("accion"))  # 1. ¿existe esa acción?
        if clase is None:
            return HttpResponseBadRequest("Acción no válida.")
        if not request.user.has_perm(clase.permiso):  # 2. el permiso lo dice la propia acción
            raise PermissionDenied

        accion = clase(lead, request.user, request.POST)  # 3. la prepara con los datos enviados
        if not accion.es_valida():  # 4. ¿los datos están bien?
            messages.error(request, "Revisa los datos del formulario.")
            context = self.get_context_data(object=lead, **{f"form_{clase.clave}": accion.form})
            return self.render_to_response(context, status=400)

        try:
            mensaje = accion.ejecutar()  # 5. ¡hazlo!, cada acción a su manera (sin ningún if por acción)
        except ValueError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, mensaje)

        if request.POST.get("volver") == "embudo":
            return redirect(reverse("lead_embudo") + "?" + request.POST.get("filtros", ""))
        return redirect(destino_seguro(request, reverse("lead_detail", args=[lead.pk])))

