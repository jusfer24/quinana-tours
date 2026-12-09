"""Modelo (M del patrón MVC) del catálogo de tours.

Las reglas de datos viven aquí y en la base de datos (CheckConstraint), no solo en
el navegador: un dato inválido no se puede guardar aunque se desactive JavaScript.
"""



from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import (
    MaxValueValidator,
    MinLengthValidator,
    MinValueValidator,
)
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone


# ==========================================================
# 1. DESTINO
# ==========================================================

class Destination(models.Model):
    """Región del sitio público (sección «Destinos», filtro de tours y foto por defecto).

    Todo lo que el sitio muestra de un destino se edita aquí, en los dos idiomas del sitio.
    """

    name = models.CharField("nombre", max_length=100)
    name_en = models.CharField("nombre en inglés", max_length=100, blank=True)
    frase = models.CharField("frase", max_length=120, blank=True)
    frase_en = models.CharField("frase en inglés", max_length=120, blank=True)

    foto = models.ImageField("foto", upload_to="destinos/", blank=True)
    foto_alt = models.CharField("descripción de la foto", max_length=250, blank=True)
    foto_alt_en = models.CharField("descripción de la foto en inglés", max_length=250, blank=True)
    # Las fotos con licencia CC exigen dar crédito: el sitio lo muestra en el pie de página.
    credito_tema = models.CharField("qué muestra la foto", max_length=100, blank=True)
    credito_autor = models.CharField("autor de la foto", max_length=100, blank=True)
    credito_licencia = models.CharField("licencia", max_length=50, blank=True)
    credito_url = models.URLField("enlace a la foto original", max_length=500, blank=True)

    orden = models.PositiveSmallIntegerField("orden en el sitio", default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["orden", "name"]
        verbose_name = "destino"
        verbose_name_plural = "destinos"
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="destination_name_ci_unique",
            ),
        ]

    def __str__(self):
        return self.name

    @property
    def tiene_credito(self):
        return bool(self.credito_autor and self.credito_url)


# ==========================================================
# 2. CATEGORIA
# ==========================================================

class Categoria(models.Model):
    """Tipo de viaje (Aventura, Cultura, Playa…). Filtra los tours en el sitio público y
    describe las preferencias del perfil del viajero.

    `slug` es la clave del filtro en el sitio; el CRM lo genera a partir del nombre.
    Para HubSpot, el slug es el valor de la opción de `intereses_de_viaje`: solo se envían los
    que están en INTERESES_HUBSPOT. Una categoría nueva no llega a HubSpot hasta que se crea
    esa opción allí y se añade a INTERESES_HUBSPOT.
    """

    nombre = models.CharField("nombre", max_length=100)
    nombre_en = models.CharField("nombre en inglés", max_length=100, blank=True)
    slug = models.SlugField("slug", max_length=120, unique=True)
    # Clave de tours/iconos.py. Sin `choices` en el modelo: sumar un ícono no pide migración.
    icono = models.CharField("ícono", max_length=30, blank=True)
    orden = models.PositiveSmallIntegerField("orden en el sitio", default=0)

    class Meta:
        ordering = ["orden", "nombre"]
        verbose_name = "categoría"
        verbose_name_plural = "categorías"

    def __str__(self):
        return self.nombre

    @property
    def icono_svg(self):
        from .iconos import trazo

        return trazo(self.icono)


# Opciones de `intereses_de_viaje` en HubSpot (propiedad de Contact ya creada en el portal).
# Las categorías con estos slugs se sincronizan; las demás (p. ej. «naturaleza» o las creadas
# en el CRM) se quedan solo en el sitio hasta que exista la opción en HubSpot.
INTERESES_HUBSPOT = {
    "aventura": "Aventura",
    "cultural": "Cultural",
    "playa": "Playa",
    "crucero": "Crucero",
    "lujo": "Lujo",
}


# ==========================================================
# 3. TOUR
# ==========================================================

class Tour(models.Model):
    MAX_DURATION_DAYS = 60
    MAX_PRICE_USD = Decimal("100000.00")

    title = models.CharField(
        "título",
        max_length=200,
        validators=[MinLengthValidator(3)],
    )

    destination = models.ForeignKey(
        Destination,
        verbose_name="destino",
        on_delete=models.PROTECT,
        related_name="tours",
    )

    # Un tour puede ser de varios tipos (p. ej. Crucero y Lujo). Son las mismas etiquetas que
    # elige el viajero en su perfil, así se puede recomendar por coincidencia.
    categorias = models.ManyToManyField(
        Categoria,
        related_name="tours",
        verbose_name="categorías",
        blank=True,
    )

    # Usuario administrativo que gestiona el tour.
    managed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tours_gestionados",
        verbose_name="responsable del catálogo",
    )

    duration_days = models.PositiveSmallIntegerField(
        "duración (días)",
        validators=[
            MinValueValidator(1),
            MaxValueValidator(MAX_DURATION_DAYS),
        ],
    )

    description = models.TextField(
        "descripción",
        validators=[MinLengthValidator(10)],
    )

    # Precio por persona que se muestra en el sitio. Puede quedar vacío mientras el tour es un
    # borrador (publicado=False): para publicarlo hay que ponerlo (ver clean()).
    price_usd = models.DecimalField(
        "precio (USD)",
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[
            MinValueValidator(Decimal("0.01")),
            MaxValueValidator(MAX_PRICE_USD),
        ],
    )

    # ---------- Información adicional (ventana del tour en el sitio) ----------
    publicado = models.BooleanField(
        "publicado en el sitio",
        default=True,
        help_text="Desmárcalo para guardarlo como borrador: no aparece en el sitio hasta publicarlo.",
    )
    pago_en_linea = models.BooleanField(
        "pago en línea",
        default=False,
        help_text="Muestra «Pagar ahora» en el sitio. Solo para tours publicados con precio fijo por persona.",
    )
    subtitulo = models.CharField(
        "subtítulo",
        max_length=200,
        blank=True,
        help_text="Una línea bajo el título. Ej.: «Full Day – Naturaleza y alta montaña».",
    )
    horario = models.CharField(
        "horario",
        max_length=200,
        blank=True,
        help_text="Ej.: «Salida 07:00 · Retorno 17:00 aprox.».",
    )
    precio_anterior = models.DecimalField(
        "precio anterior (USD)",
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01")), MaxValueValidator(MAX_PRICE_USD)],
        help_text="Solo si hay oferta: se muestra tachado junto al precio actual.",
    )
    notas_precio = models.CharField(
        "notas del precio",
        max_length=300,
        blank=True,
        help_text="Ej.: «$355 en compartido / $575 en privado».",
    )
    informacion_adicional = models.TextField(
        "información adicional",
        blank=True,
        help_text="Recomendaciones, qué llevar, condiciones, alojamiento u operador local. Un párrafo por línea.",
    )

    # Foto de la tarjeta en el sitio. Sin foto, el sitio usa la de su destino.
    foto = models.ImageField("foto", upload_to="tours/", blank=True)
    foto_alt = models.CharField("descripción de la foto", max_length=250, blank=True)

    seo_title = models.CharField(
        "título SEO",
        max_length=200,
        blank=True,
    )
    meta_description = models.CharField(
        "descripción SEO",
        max_length=300,
        blank=True,
    )
    seo_keywords = models.CharField(
        "palabras clave SEO",
        max_length=500,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(price_usd__isnull=True) | Q(price_usd__gt=0),
                name="tour_price_gt_0",
            ),
            models.CheckConstraint(
                condition=Q(price_usd__isnull=True) | Q(price_usd__lte=Decimal("100000.00")),
                name="tour_price_lte_max",
            ),
            models.CheckConstraint(
                condition=Q(duration_days__gte=1),
                name="tour_duration_gte_1",
            ),
            models.CheckConstraint(
                condition=Q(duration_days__lte=60),
                name="tour_duration_lte_max",
            ),
        ]

    def __str__(self):
        return self.title

    def clean(self):
        super().clean()
        errores = {}
        if self.publicado and self.price_usd is None:
            errores["price_usd"] = "Pon el precio para publicar el tour (o desmarca «Publicado» para dejarlo como borrador)."
        if self.precio_anterior is not None and self.price_usd is not None and self.precio_anterior <= self.price_usd:
            errores["precio_anterior"] = "El precio anterior debe ser mayor que el precio actual (es el precio antes de la oferta)."
        if self.pago_en_linea and not self.admite_pago_en_linea:
            errores["pago_en_linea"] = "El pago en línea necesita un tour publicado y con precio."
        if errores:
            raise ValidationError(errores)

    @property
    def admite_pago_en_linea(self):
        return self.publicado and self.price_usd is not None

    @property
    def se_puede_pagar_en_linea(self):
        # Se vuelve a mirar al cobrar: cargar_catalogo despublica sin pasar por clean().
        return self.pago_en_linea and self.admite_pago_en_linea

    @property
    def duration_label(self):
        days = self.duration_days
        return f"{days} día" if days == 1 else f"{days} días"

    @property
    def foto_visible(self):
        """La foto que muestra la tarjeta del sitio: la del tour o, si no tiene, la del destino."""
        return self.foto or self.destination.foto


# ==========================================================
# 4. DIA_ITINERARIO
# ==========================================================

class DiaItinerario(models.Model):
    numero_dia = models.PositiveSmallIntegerField("número de día")
    titulo_dia = models.CharField("título del día", max_length=200)
    descripcion_detallada = models.TextField("descripción detallada")

    tour = models.ForeignKey(
        Tour,
        on_delete=models.CASCADE,
        related_name="itinerario",
    )

    class Meta:
        ordering = ["tour", "numero_dia"]
        verbose_name = "día de itinerario"
        verbose_name_plural = "días de itinerario"
        constraints = [
            models.CheckConstraint(
                condition=Q(numero_dia__gte=1),
                name="itinerary_day_gte_1",
            ),
            models.UniqueConstraint(
                fields=["tour", "numero_dia"],
                name="unique_itinerary_day_per_tour",
            ),
        ]

    def __str__(self):
        return f"{self.tour} - Día {self.numero_dia}"


# ==========================================================
# 5. INCLUSION_EXCLUSION
# ==========================================================

class InclusionExclusion(models.Model):
    class Tipo(models.TextChoices):
        INCLUYE = "INCLUYE", "Incluye"
        NO_INCLUYE = "NO_INCLUYE", "No incluye"

    tipo = models.CharField(
        "tipo",
        max_length=20,
        choices=Tipo.choices,
    )
    descripcion = models.CharField(
        "descripción",
        max_length=300,
    )

    tour = models.ForeignKey(
        Tour,
        on_delete=models.CASCADE,
        related_name="inclusiones_exclusiones",
    )

    class Meta:
        ordering = ["id"]
        verbose_name = "inclusión o exclusión"
        verbose_name_plural = "inclusiones y exclusiones"

    def __str__(self):
        return f"{self.get_tipo_display()}: {self.descripcion}"


# ==========================================================
# 6. IMAGEN_TOUR
# ==========================================================

class ImagenTour(models.Model):
    url_webp = models.URLField("URL de imagen WebP", max_length=500)
    alt_text = models.CharField("texto alternativo", max_length=250)

    tour = models.ForeignKey(
        Tour,
        on_delete=models.CASCADE,
        related_name="imagenes",
    )

    def __str__(self):
        return f"Imagen de {self.tour}"


# ==========================================================
# 6b. FOTO_TOUR (galería de la ventana del tour; se suben en el CRM)
# ==========================================================

class FotoTour(models.Model):
    tour = models.ForeignKey(Tour, on_delete=models.CASCADE, related_name="galeria", verbose_name="tour")
    foto = models.ImageField("foto", upload_to="tours/galeria/")
    foto_alt = models.CharField("descripción de la foto", max_length=250)
    orden = models.PositiveSmallIntegerField("orden", default=0)

    class Meta:
        ordering = ["orden", "id"]
        verbose_name = "foto de la galería"
        verbose_name_plural = "galería de fotos"

    def __str__(self):
        return f"Foto de {self.tour}"


# ==========================================================
# 7. LEAD_COTIZACION
# ==========================================================

class LeadCotizacion(models.Model):

    class EstadoEmbudo(models.TextChoices):
        NUEVA = "NUEVA", "Nueva"
        SEGUIMIENTO = "SEGUIMIENTO", "En seguimiento"
        COTIZADA = "COTIZADA", "Cotizada"
        NEGOCIACION = "NEGOCIACION", "En negociación"
        CERRADA = "CERRADA", "Cerrada"

    class ResultadoCierre(models.TextChoices):
        GANADA = "GANADA", "Ganada"
        PERDIDA = "PERDIDA", "Perdida"
        CANCELADA = "CANCELADA", "Cancelada"

    class EstadoSincronizacion(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        COMPLETADO = "COMPLETADO", "Completado"
        ERROR = "ERROR", "Error"

    # Datos históricos del cliente: se conservan según lo aprobado.
    email_cliente = models.EmailField("email del cliente", max_length=254)
    nombre_cliente = models.CharField("nombre del cliente", max_length=200)

    numero_pasajeros = models.PositiveSmallIntegerField(
        "número de pasajeros",
        validators=[MinValueValidator(1)],
    )
    fecha_estimada = models.DateField("fecha estimada del viaje")

    origen_lead = models.CharField(
        "origen del lead",
        max_length=100,
        blank=True,
    )

    # Lo que el cliente escribió al pedir la cotización (intereses, dudas, presupuesto).
    mensaje = models.TextField("mensaje del cliente", blank=True)

    # Si la pidió con su cuenta del sitio: el viajero y el regalo que aplicó (si alguno).
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="cotizaciones", verbose_name="cuenta del viajero",
    )
    regalo = models.ForeignKey(
        "Regalo", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="cotizaciones", verbose_name="beneficio aplicado",
    )
    # Descuento de bienvenida (%) de la primera cotización de un viajero con cuenta. Se guarda el
    # % de ese momento: si cambia la política, las cotizaciones anteriores no cambian.
    descuento_bienvenida = models.PositiveSmallIntegerField("descuento de bienvenida (%)", null=True, blank=True)

    # Cuándo llegó la solicitud: ordena el CRM y detecta las que llevan días sin atender.
    created_at = models.DateTimeField("fecha de solicitud", default=timezone.now, editable=False)

    estado_embudo = models.CharField(
        "estado comercial",
        max_length=20,
        choices=EstadoEmbudo.choices,
        default=EstadoEmbudo.NUEVA,
    )

    resultado_cierre = models.CharField(
        "resultado del cierre",
        max_length=20,
        choices=ResultadoCierre.choices,
        null=True,
        blank=True,
    )

    fecha_cierre = models.DateTimeField(
        "fecha de cierre",
        null=True,
        blank=True,
    )
    motivo_cierre = models.TextField(
        "motivo de cierre",
        blank=True,
    )

    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cotizaciones_asignadas",
        verbose_name="responsable",
    )

    estado_sincronizacion = models.CharField(
        "estado de sincronización",
        max_length=20,
        choices=EstadoSincronizacion.choices,
        default=EstadoSincronizacion.PENDIENTE,
    )

    hubspot_id = models.CharField(
        "ID externo en HubSpot",
        max_length=100,
        blank=True,
    )
    fecha_ultima_sincronizacion = models.DateTimeField(
        null=True,
        blank=True,
    )

    tour = models.ForeignKey(
        Tour,
        on_delete=models.PROTECT,
        related_name="cotizaciones",
    )

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "cotización"
        verbose_name_plural = "cotizaciones"
        constraints = [
            models.CheckConstraint(
                condition=Q(numero_pasajeros__gte=1),
                name="lead_passengers_gte_1",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(estado_embudo="CERRADA")
                    | (
                        Q(resultado_cierre__isnull=False)
                        & Q(fecha_cierre__isnull=False)
                    )
                ),
                name="closed_lead_requires_result_and_date",
            ),
            models.CheckConstraint(
                condition=(
                    Q(resultado_cierre__isnull=True)
                    | Q(estado_embudo="CERRADA")
                ),
                name="lead_result_requires_closed_status",
            ),
        ]

    def __str__(self):
        return f"{self.nombre_cliente} - {self.tour}"

    @property
    def esta_cerrada(self):
        return self.estado_embudo == self.EstadoEmbudo.CERRADA

    @property
    def valor_estimado(self):
        """Precio del tour por el número de pasajeros (referencia para el embudo)."""
        # Un tour en borrador puede no tener precio todavía.
        return (self.tour.price_usd or Decimal("0")) * self.numero_pasajeros


# ==========================================================
# 7b. ACTIVIDAD_LEAD (historial y notas de seguimiento del CRM)
# ==========================================================

class ActividadLead(models.Model):
    """Cada cosa que pasa con una cotización: notas del equipo y cambios automáticos."""

    class Tipo(models.TextChoices):
        CREACION = "CREACION", "Cotización registrada"
        NOTA = "NOTA", "Nota"
        ESTADO = "ESTADO", "Cambio de estado"
        ASIGNACION = "ASIGNACION", "Asignación"
        PAGO = "PAGO", "Pago registrado"

    lead = models.ForeignKey(
        LeadCotizacion,
        on_delete=models.CASCADE,
        related_name="actividades",
    )
    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="actividades_crm",
        verbose_name="autor",
    )
    tipo = models.CharField("tipo", max_length=20, choices=Tipo.choices)
    texto = models.TextField("texto")
    fecha = models.DateTimeField("fecha", default=timezone.now, editable=False)

    class Meta:
        ordering = ["-fecha", "-id"]
        verbose_name = "actividad de cotización"
        verbose_name_plural = "actividades de cotizaciones"

    def __str__(self):
        return f"{self.get_tipo_display()} - {self.lead}"


# ==========================================================
# 8. CONTACTO
# ==========================================================

class Contacto(models.Model):

    class CanalPreferido(models.TextChoices):
        EMAIL = "EMAIL", "Email"
        TELEFONO = "TELEFONO", "Teléfono"
        WHATSAPP = "WHATSAPP", "WhatsApp"

    lead = models.ForeignKey(
        LeadCotizacion,
        on_delete=models.CASCADE,
        related_name="contactos",
    )

    nombre = models.CharField("nombre", max_length=200)
    email = models.EmailField("email", max_length=254)
    telefono = models.CharField("teléfono", max_length=30, blank=True)

    canal_preferido = models.CharField(
        "canal preferido",
        max_length=20,
        choices=CanalPreferido.choices,
        default=CanalPreferido.EMAIL,
    )

    def __str__(self):
        return f"{self.nombre} ({self.email})"


# ==========================================================
# 8b. PERFIL_VIAJERO (preferencias de la cuenta del sitio público)
# ==========================================================

class PerfilViajero(models.Model):
    """Cómo le gusta viajar al viajero registrado: alimenta las recomendaciones y HubSpot.

    Los valores de `frecuencia_viaje` y `canal_preferido` son exactamente las opciones de las
    propiedades `frecuencia_de_viaje` y `canal_de_contacto_preferido` que ya existen en HubSpot;
    `intereses` usa el slug de Categoria (ver INTERESES_HUBSPOT). Todo es opcional: el registro
    funciona igual si el viajero no responde nada.
    """

    class Frecuencia(models.TextChoices):
        UNA_VEZ_AL_ANO = "una_vez_al_ano", "Una vez al año"
        VARIAS_VECES_AL_ANO = "varias_veces_al_ano", "Varias veces al año"
        MENSUAL = "mensual", "Mensual"
        OCASIONAL = "ocasional", "Ocasional"

    class Canal(models.TextChoices):
        EMAIL = "email", "Email"
        TELEFONO = "telefono", "Teléfono"
        WHATSAPP = "whatsapp", "WhatsApp"
        REDES_SOCIALES = "redes_sociales", "Redes sociales"

    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="perfil_viajero",
        verbose_name="viajero",
    )

    destino_preferido = models.ForeignKey(
        Destination,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="perfiles",
        verbose_name="destino preferido",
    )

    intereses = models.ManyToManyField(
        Categoria,
        related_name="perfiles",
        verbose_name="intereses de viaje",
        blank=True,
    )

    frecuencia_viaje = models.CharField(
        "frecuencia de viaje",
        max_length=30,
        choices=Frecuencia.choices,
        blank=True,
    )

    canal_preferido = models.CharField(
        "canal de contacto preferido",
        max_length=20,
        choices=Canal.choices,
        blank=True,
    )

    actualizado_en = models.DateTimeField("última actualización", auto_now=True)

    class Meta:
        verbose_name = "perfil de viajero"
        verbose_name_plural = "perfiles de viajeros"

    def __str__(self):
        return f"Perfil de {self.usuario.get_username()}"

    @property
    def tiene_preferencias(self):
        """Si el viajero respondió algo: evita sincronizar perfiles vacíos a HubSpot."""
        return bool(
            self.destino_preferido_id
            or self.frecuencia_viaje
            or self.canal_preferido
            or self.intereses.exists()
        )

    def tours_recomendados(self, limite=6, excluir=()):
        """Tours publicados que encajan con el viajero (ver recomendar_tours)."""
        return recomendar_tours(
            self.intereses.values_list("pk", flat=True), self.destino_preferido_id, limite, excluir
        )


def recomendar_tours(intereses, destino_id=None, limite=6, excluir=()):
    """Tours publicados que encajan con unos intereses (ids de categoría) y un destino.

    Orden: los que comparten más intereses (y, entre ellos, los del destino); si no alcanzan,
    se completa con tours del destino. `excluir`: ids que no se recomiendan (p. ej. los que
    el viajero ya tiene en favoritos).
    """
    intereses = list(intereses)
    publicados = Tour.objects.filter(publicado=True).exclude(pk__in=list(excluir))
    elegidos = []
    if intereses:
        consulta = (
            publicados.filter(categorias__in=intereses)
            .annotate(coincidencias=models.Count("categorias", filter=Q(categorias__in=intereses), distinct=True))
            .distinct()
        )
        if destino_id:
            # El destino preferido no excluye: desempata a favor de sus tours.
            consulta = consulta.annotate(
                del_destino=models.Case(
                    models.When(destination_id=destino_id, then=1),
                    default=0,
                    output_field=models.IntegerField(),
                )
            ).order_by("-coincidencias", "-del_destino", "-created_at")
        else:
            consulta = consulta.order_by("-coincidencias", "-created_at")
        elegidos = list(consulta[:limite])
    if len(elegidos) < limite and destino_id:
        faltan = publicados.filter(destination_id=destino_id).exclude(pk__in=[t.pk for t in elegidos])
        elegidos += list(faltan.order_by("-created_at")[: limite - len(elegidos)])
    return elegidos


# ==========================================================
# 8b2. FAVORITO (tours que el viajero guarda en el sitio)
# ==========================================================

class Favorito(models.Model):
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="favoritos", verbose_name="viajero")
    tour = models.ForeignKey(Tour, on_delete=models.CASCADE, related_name="favoritos", verbose_name="tour")
    creado = models.DateTimeField("guardado el", auto_now_add=True)

    class Meta:
        ordering = ["-creado"]
        verbose_name = "favorito"
        verbose_name_plural = "favoritos"
        constraints = [models.UniqueConstraint(fields=["usuario", "tour"], name="favorito_unico_por_viajero")]

    def __str__(self):
        return f"{self.usuario} ♥ {self.tour}"


# ==========================================================
# 8b3. REGALO (beneficios que el equipo envía a los viajeros desde el CRM)
# ==========================================================

class Regalo(models.Model):
    """Un regalo o beneficio: descuento, tour al que aplica, mensaje y vencimiento.

    Se entrega a uno, varios o todos los viajeros (RegaloEntregado); el viajero lo ve en el
    círculo de regalos del sitio como una notificación.
    """

    titulo = models.CharField("título", max_length=120)
    mensaje = models.TextField("mensaje", max_length=1000)
    descuento_pct = models.PositiveSmallIntegerField(
        "descuento (%)", null=True, blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(100)],
        help_text="Opcional. Porcentaje de descuento que se aplicará al cotizar.",
    )
    tour = models.ForeignKey(
        Tour, on_delete=models.SET_NULL, null=True, blank=True, related_name="regalos",
        verbose_name="tour al que aplica", help_text="Opcional. Vacío: aplica a cualquier tour.",
    )
    vence = models.DateField("vence el", null=True, blank=True, help_text="Opcional. Después de esta fecha el viajero ya no lo ve.")
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="regalos_creados", verbose_name="creado por",
    )
    creado = models.DateTimeField("creado el", auto_now_add=True)

    class Meta:
        ordering = ["-creado"]
        verbose_name = "beneficio"
        verbose_name_plural = "beneficios"

    def __str__(self):
        return self.titulo

    @property
    def vigente(self):
        return self.vence is None or self.vence >= timezone.localdate()


# Descuento de bienvenida: el que promete la portada al crear la cuenta («queda reservado para tu
# primera cotización»). Se aplica solo, sin enviarlo como regalo.
DESCUENTO_BIENVENIDA = 10


def bienvenida_pendiente(user):
    """% de bienvenida del viajero si todavía no tiene cotizaciones (con su cuenta o con su
    correo); None si ya cotizó, si es del equipo o si no hay sesión."""
    if not getattr(user, "is_authenticated", False) or user.is_staff:
        return None
    ya_cotizo = LeadCotizacion.objects.filter(Q(usuario=user) | Q(email_cliente__iexact=user.email)).exists()
    return None if ya_cotizo else DESCUENTO_BIENVENIDA


class RegaloEntregadoQuerySet(models.QuerySet):
    def vigentes(self):
        return self.filter(Q(regalo__vence__isnull=True) | Q(regalo__vence__gte=timezone.localdate()))

    def activos(self):
        """Los que el viajero todavía ve y puede usar: vigentes, sin usar y sin retirar."""
        return self.vigentes().filter(usado__isnull=True, retirado__isnull=True)


class RegaloEntregado(models.Model):
    """Un regalo en la bandeja de un viajero: cuándo lo leyó, si lo usó (y en qué cotización) o si
    el equipo se lo retiró. Usado o retirado, deja de verse en el sitio."""

    regalo = models.ForeignKey(Regalo, on_delete=models.CASCADE, related_name="entregas", verbose_name="beneficio")
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="regalos", verbose_name="viajero",
    )
    entregado = models.DateTimeField("entregado el", auto_now_add=True)
    leido = models.DateTimeField("leído el", null=True, blank=True)
    usado = models.DateTimeField("usado el", null=True, blank=True)
    cotizacion = models.ForeignKey(
        LeadCotizacion, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="regalos_usados", verbose_name="usado en la cotización",
    )
    retirado = models.DateTimeField("retirado el", null=True, blank=True, help_text="El equipo se lo quitó de sus notificaciones.")

    objects = RegaloEntregadoQuerySet.as_manager()

    class Meta:
        ordering = ["-entregado"]
        verbose_name = "beneficio entregado"
        verbose_name_plural = "beneficios entregados"
        constraints = [models.UniqueConstraint(fields=["regalo", "usuario"], name="regalo_unico_por_viajero")]

    def __str__(self):
        return f"{self.regalo} → {self.usuario}"

    @property
    def estado(self):
        """usado, retirado, vencido, leido o sin_leer (para el CRM)."""
        if self.usado:
            return "usado"
        if self.retirado:
            return "retirado"
        if not self.regalo.vigente:
            return "vencido"
        return "leido" if self.leido else "sin_leer"


# ==========================================================
# 8c. SINCRONIZACION_CONTACTO (cola de viajeros registrados hacia HubSpot)
# ==========================================================

class SincronizacionContacto(models.Model):
    """Estado de sincronización del viajero registrado como Contact de HubSpot.

    Existe porque la sincronización del CDP arranca desde `LeadCotizacion`, y un viajero
    puede crear su cuenta y su perfil **sin pedir todavía ninguna cotización**: sin esta cola
    no llegaría nunca al CRM. Se crea al registrarse y vuelve a PENDIENTE cada vez que el
    viajero cambia sus preferencias, para que el comando reenvíe lo nuevo.

    Ojo: aquí `hubspot_id` guarda el ID del **Contact** (en LeadCotizacion guarda el del Deal).
    """

    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sincronizacion_hubspot",
        verbose_name="viajero",
    )

    estado_sincronizacion = models.CharField(
        "estado de sincronización",
        max_length=20,
        choices=LeadCotizacion.EstadoSincronizacion.choices,
        default=LeadCotizacion.EstadoSincronizacion.PENDIENTE,
    )

    hubspot_id = models.CharField(
        "ID del Contact en HubSpot",
        max_length=100,
        blank=True,
    )
    fecha_ultima_sincronizacion = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = "sincronización de contacto"
        verbose_name_plural = "sincronizaciones de contactos"
        indexes = [models.Index(fields=["estado_sincronizacion"])]

    def __str__(self):
        return f"{self.usuario.get_username()} → {self.get_estado_sincronizacion_display()}"


def marcar_contacto_pendiente(usuario):
    """Pone al viajero en la cola de HubSpot (al registrarse o al cambiar sus preferencias).

    Solo toca la base de datos: nunca llama a HubSpot desde la petición del usuario, así el
    registro y el perfil siguen funcionando aunque la integración esté caída o sin configurar.
    """
    Sync = LeadCotizacion.EstadoSincronizacion
    fila, creada = SincronizacionContacto.objects.get_or_create(usuario=usuario)
    if not creada and fila.estado_sincronizacion != Sync.PENDIENTE:
        fila.estado_sincronizacion = Sync.PENDIENTE
        fila.save(update_fields=["estado_sincronizacion"])
    return fila


# ==========================================================
# 9. PASAJERO_DETALLE
# ==========================================================

class PasajeroDetalle(models.Model):
    nombre = models.CharField("nombre", max_length=200)

    edad = models.PositiveSmallIntegerField(
        "edad",
        validators=[MinValueValidator(0), MaxValueValidator(120)],
    )

    requerimientos_dieteticos = models.TextField(
        "requerimientos dietéticos",
        blank=True,
    )

    lead = models.ForeignKey(
        LeadCotizacion,
        on_delete=models.CASCADE,
        related_name="pasajeros",
    )

    def __str__(self):
        return f"{self.nombre} - {self.lead}"


# ==========================================================
# 10. PAGO_HITO
# ==========================================================

class PagoHito(models.Model):

    class TipoPago(models.TextChoices):
        ABONO = "ABONO", "Abono"
        TOTALIDAD = "TOTALIDAD", "Totalidad"

    class EstadoTransaccion(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        APROBADA = "APROBADA", "Aprobada"
        FALLIDA = "FALLIDA", "Fallida"
        REEMBOLSADA = "REEMBOLSADA", "Reembolsada"

    monto = models.DecimalField(
        "monto",
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )

    tipo_pago = models.CharField(
        "tipo de pago",
        max_length=20,
        choices=TipoPago.choices,
    )

    estado_transaccion = models.CharField(
        "estado de transacción",
        max_length=20,
        choices=EstadoTransaccion.choices,
        default=EstadoTransaccion.PENDIENTE,
    )

    pasarela = models.CharField("pasarela", max_length=100, blank=True)

    moneda = models.CharField("moneda", max_length=3, default="USD")

    # Guardar solo referencias seguras del proveedor; nunca CVV ni PAN.
    token_referencia = models.CharField(
        "referencia/token del proveedor",
        max_length=255,
    )

    # Orden en la pasarela (pagos en línea). Vacía en los pagos que el equipo anota a mano.
    orden_externa = models.CharField("orden en la pasarela", max_length=100, blank=True)

    fecha_pago = models.DateTimeField(
        "fecha de pago",
        null=True,
        blank=True,
    )

    lead = models.ForeignKey(
        LeadCotizacion,
        on_delete=models.PROTECT,
        related_name="pagos",
    )

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(monto__gt=0),
                name="payment_amount_gt_0",
            ),
            models.UniqueConstraint(
                fields=["pasarela", "orden_externa"],
                condition=~Q(orden_externa=""),
                name="pago_orden_unica_por_pasarela",
            ),
        ]

    def __str__(self):
        return f"{self.tipo_pago} - {self.monto} USD"


# ==========================================================
# 11. EVENTO_COMPORTAMIENTO
# ==========================================================

class EventoComportamiento(models.Model):

    class TipoEvento(models.TextChoices):
        DESC_ITINERARIO = "DESC_ITINERARIO", "Descarga de itinerario"
        PAGO_FALLIDO = "PAGO_FALLIDO", "Pago fallido"
        ABANDONO_COTIZACION = (
            "ABANDONO_COTIZACION",
            "Abandono de cotización",
        )

    tipo_evento = models.CharField(
        "tipo de evento",
        max_length=30,
        choices=TipoEvento.choices,
    )

    session_id = models.CharField(
        "ID de sesión",
        max_length=255,
        blank=True,
    )

    metadata = models.JSONField(
        "metadatos",
        default=dict,
        blank=True,
    )

    timestamp = models.DateTimeField(
        "fecha del evento",
        auto_now_add=True,
    )

    lead = models.ForeignKey(
        LeadCotizacion,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="eventos",
    )

    tour = models.ForeignKey(
        Tour,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="eventos",
    )

    class Meta:
        ordering = ["-timestamp"]
        indexes = [
            models.Index(fields=["tipo_evento", "timestamp"]),
            models.Index(fields=["session_id"]),
        ]

    def __str__(self):
        return f"{self.tipo_evento} - {self.timestamp}"
