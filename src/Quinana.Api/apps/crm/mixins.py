"""Control de acceso del panel interno (CRM).

Solo entra el personal (is_staff). Sin sesión se redirige al "Acceso del equipo" del
sitio público (LOGIN_URL); un viajero con sesión recibe 403 (plantilla 403.html).
"""

from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.utils.http import url_has_allowed_host_and_scheme


class StaffRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    # Sección del menú lateral que se marca como activa (ver crm/base_crm.html).
    seccion = ""

    def test_func(self):
        return self.request.user.is_staff

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["seccion"] = self.seccion
        return context


class FichaFlotanteMixin:
    """Una ficha que también se abre en la ventana flotante del CRM (al tocar su fila en una lista).

    Con ?panel=1 la plantilla se dibuja sin menú ni cabecera (crm/base_panel.html). `volver_url`
    es adónde regresan sus acciones: la lista desde la que se abrió (?volver=…) o la propia ficha.
    """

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
    """URL de «next» si es de este sitio; si no, la indicada."""
    siguiente = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(siguiente, allowed_hosts={request.get_host()}):
        return siguiente
    return por_defecto

