"""Equipo del CRM: las personas que trabajan en el panel (is_staff), su rol y su acceso.

Ver la lista: cualquiera del equipo. Agregar personas: auth.add_user. Editar, cambiar el rol o
la contraseña: auth.change_user (rol «Administración»). Un superusuario solo lo edita otro
superusuario, y nadie se quita a sí mismo el acceso ni el rol.
"""

from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.functional import cached_property
from django.views.generic import CreateView, FormView, ListView, UpdateView

from tours.models import LeadCotizacion

from . import roles
from .forms_equipo import ContrasenaForm, MiembroForm
from .mixins import StaffRequiredMixin

User = get_user_model()
Estado = LeadCotizacion.EstadoEmbudo
Resultado = LeadCotizacion.ResultadoCierre


def equipo():
    return User.objects.filter(is_staff=True)


class EquipoListView(StaffRequiredMixin, ListView):
    template_name = "crm/equipo_list.html"
    context_object_name = "personas"
    seccion = "equipo"

    def get_queryset(self):
        return (
            equipo()
            .prefetch_related("groups")
            .annotate(
                abiertas=Count("cotizaciones_asignadas", filter=~Q(cotizaciones_asignadas__estado_embudo=Estado.CERRADA), distinct=True),
                ganadas=Count("cotizaciones_asignadas", filter=Q(cotizaciones_asignadas__resultado_cierre=Resultado.GANADA), distinct=True),
            )
            .order_by("-is_active", "first_name", "username")
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        for persona in context["personas"]:
            clave = roles.rol_de(persona)
            persona.rol_nombre = "Superusuario" if persona.is_superuser else dict((c, n) for c, n, _ in roles.opciones())[clave]
            persona.rol_clave = "super" if persona.is_superuser else (clave or "consulta")
        context["roles"] = roles.opciones()
        context["activos"] = sum(1 for p in context["personas"] if p.is_active)
        return context


class MiembroMixin:
    model = User
    form_class = MiembroForm
    template_name = "crm/equipo_form.html"
    seccion = "equipo"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["editor"] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["roles"] = roles.opciones()
        return context

    def get_success_url(self):
        return reverse("equipo_list")


class MiembroCreateView(StaffRequiredMixin, PermissionRequiredMixin, MiembroMixin, CreateView):
    permission_required = "auth.add_user"

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        messages.success(self.request, f"{self.object.first_name} ya puede entrar al panel con el usuario «{self.object.username}».")
        return respuesta


class SuperusuarioProtegidoMixin:
    """Un superusuario solo lo edita otro superusuario."""

    def get_object(self, queryset=None):
        persona = get_object_or_404(equipo(), pk=self.kwargs["pk"])
        if persona.is_superuser and not self.request.user.is_superuser:
            raise PermissionDenied
        return persona


class MiembroUpdateView(StaffRequiredMixin, PermissionRequiredMixin, SuperusuarioProtegidoMixin, MiembroMixin, UpdateView):
    permission_required = "auth.change_user"
    context_object_name = "persona"

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        messages.success(self.request, f"Datos de {self.object.first_name or self.object.username} guardados.")
        return respuesta


class MiembroContrasenaView(StaffRequiredMixin, PermissionRequiredMixin, SuperusuarioProtegidoMixin, FormView):
    form_class = ContrasenaForm
    template_name = "crm/equipo_contrasena.html"
    permission_required = "auth.change_user"
    seccion = "equipo"

    @cached_property
    def persona(self):
        # Se busca después de comprobar sesión y permisos (dispatch de los mixins).
        return self.get_object()

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.persona
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["persona"] = self.persona
        return context

    def form_valid(self, form):
        self.persona.set_password(form.cleaned_data["password1"])
        self.persona.save(update_fields=["password"])
        if self.persona.pk == self.request.user.pk:
            update_session_auth_hash(self.request, self.persona)  # no cerrar su propia sesión
        messages.success(self.request, f"Contraseña de {self.persona.first_name or self.persona.username} cambiada.")
        return redirect("equipo_list")
