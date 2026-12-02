from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.utils.http import url_has_allowed_host_and_scheme


# SOLID (I): mixins pequeños y de un solo propósito; cada vista hereda solo los que usa.
class StaffRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    seccion = ""

    def test_func(self):
        return self.request.user.is_staff

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["seccion"] = self.seccion
        return context


# SOLID (O): una lista nueva con filtros solo declara filtro_class; este código no se modifica.
class FiltroMixin:
    """filtro_class debe tener filtrar(queryset). La paginación no entra en el querystring."""

    filtro_class = None

    def get_filtro(self):
        if not hasattr(self, "_filtro"):
            self._filtro = self.filtro_class(self.request.GET or None)
        return self._filtro

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["filtro"] = self.get_filtro()
        params = self.request.GET.copy()
        params.pop("page", None)
        context["querystring"] = params.urlencode()
        return context


class FichaFlotanteMixin:
    """Con ?panel=1 se dibuja sin menú (ventana flotante); volver_url es la lista de origen."""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        en_panel = bool(self.request.GET.get("panel"))
        volver = self.request.GET.get("volver", "")
        if not url_has_allowed_host_and_scheme(volver, allowed_hosts={self.request.get_host()}):
            volver = self.request.path
        context.update({
            "base_ficha": "crm/base_panel.html" if en_panel else "crm/base_crm.html",
            "en_panel": en_panel,
            "volver_url": volver,
        })
        return context


def destino_seguro(request, por_defecto):
    """Evita redirecciones abiertas: solo acepta «next» del mismo sitio."""
    siguiente = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(siguiente, allowed_hosts={request.get_host()}):
        return siguiente
    return por_defecto

