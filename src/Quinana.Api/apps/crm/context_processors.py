import os

from django.conf import settings
from django.contrib.staticfiles import finders

from tours.models import LeadCotizacion


def version_css():
    """Sin ?v= el navegador usa un app.css viejo: Django no manda Cache-Control."""
    path = finders.find("css/app.css")
    try:
        return int(os.path.getmtime(path))
    except (TypeError, OSError):
        return 0


def panel(request):
    context = {"frontend_url": settings.FRONTEND_URL, "css_version": version_css()}
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated and user.is_staff:
        context["cotizaciones_nuevas"] = LeadCotizacion.objects.filter(
            estado_embudo=LeadCotizacion.EstadoEmbudo.NUEVA
        ).count()
    return context
