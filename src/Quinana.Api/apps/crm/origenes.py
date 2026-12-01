"""De dónde llegó cada cotización (omnicanalidad).

Un único vocabulario para los tres sitios donde aparece el origen:
- el formulario del panel, cuando el equipo registra un contacto de WhatsApp o del teléfono;
- la API pública, que recibe el `utm_source` del sitio Astro;
- la gráfica "cotizaciones por origen" del panel (crm/metricas.py agrupa por `origen_lead`).

Si cada sitio escribiera su propia etiqueta, la gráfica mostraría "Instagram", "instagram" y
"IG" como tres orígenes distintos. Por eso lo que llega del navegador se traduce aquí.
"""

SITIO_WEB = "Sitio web"
OTRO = "Otro"

# Opciones que ve el equipo al registrar una cotización a mano.
ORIGENES = [
    "Teléfono",
    "WhatsApp",
    "Email",
    "Instagram",
    "Facebook",
    "TikTok",
    "Buscador",
    "Redes sociales",
    "Referido",
    "Feria / evento",
    SITIO_WEB,
    OTRO,
]

# utm_source (o dominio del referrer) → etiqueta del CRM. En minúsculas: la comparación
# normaliza antes de buscar.
FUENTES = {
    "instagram": "Instagram",
    "ig": "Instagram",
    "facebook": "Facebook",
    "fb": "Facebook",
    "meta": "Facebook",
    "tiktok": "TikTok",
    "youtube": "Redes sociales",
    "twitter": "Redes sociales",
    "x": "Redes sociales",
    "linkedin": "Redes sociales",
    "pinterest": "Redes sociales",
    "whatsapp": "WhatsApp",
    "wa": "WhatsApp",
    "email": "Email",
    "newsletter": "Email",
    "mail": "Email",
    "google": "Buscador",
    "bing": "Buscador",
    "duckduckgo": "Buscador",
    "yahoo": "Buscador",
    "tripadvisor": "Referido",
    "referral": "Referido",
    "referido": "Referido",
}


def normalizar(fuente):
    """Traduce lo que manda el navegador a una etiqueta del CRM.

    Nunca devuelve texto libre del cliente: una fuente desconocida cae en "Sitio web", porque
    la visita sí llegó por la web aunque no se sepa de dónde venía. Así la gráfica del panel no
    se llena de valores inventados ni de texto que alguien pueda colar en la URL.
    """
    clave = (fuente or "").strip().lower()
    if not clave:
        return SITIO_WEB
    if clave in FUENTES:
        return FUENTES[clave]
    # "instagram.com", "l.facebook.com", "www.google.es": se busca la marca dentro del dominio.
    for marca, etiqueta in FUENTES.items():
        if marca in clave.split("."):
            return etiqueta
    return SITIO_WEB
