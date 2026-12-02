"""Un solo vocabulario de orígenes para el panel, la API y la gráfica."""

SITIO_WEB = "Sitio web"
OTRO = "Otro"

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

# Claves en minúsculas: se normaliza antes de buscar.
# SOLID (O): una fuente nueva se agrega aquí; normalizar() no cambia.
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
    """Nunca devuelve texto del cliente: lo desconocido cae en «Sitio web»."""
    clave = (fuente or "").strip().lower()
    if not clave:
        return SITIO_WEB
    if clave in FUENTES:
        return FUENTES[clave]
    for marca, etiqueta in FUENTES.items():
        if marca in clave.split("."):
            return etiqueta
    return SITIO_WEB
