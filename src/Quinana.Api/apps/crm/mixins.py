from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.utils.http import url_has_allowed_host_and_scheme


class StaffRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    seccion = ""

    def test_func(self):
        return self.request.user.is_staff

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["seccion"] = self.seccion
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

