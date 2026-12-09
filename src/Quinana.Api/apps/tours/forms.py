from django import forms
from django.core.validators import FileExtensionValidator
from django.db.models import Q
from django.utils.text import slugify

from . import iconos
from .models import Categoria, DiaItinerario, Destination, FotoTour, InclusionExclusion, Tour

FOTO_MAX_MB = 5
FOTO_FORMATOS = ["jpg", "jpeg", "png", "webp"]
FOTO_AYUDA = f"JPG, PNG o WebP de hasta {FOTO_MAX_MB} MB. Mejor horizontal y de al menos 1600 px de ancho."


def validar_peso_foto(foto):
    if foto and foto.size > FOTO_MAX_MB * 1024 * 1024:
        raise forms.ValidationError(f"La foto pesa más de {FOTO_MAX_MB} MB. Redúcela e inténtalo de nuevo.")


class FotoInput(forms.ClearableFileInput):
    """Selector de archivo con la casilla para quitar la foto actual (sin el «Actualmente/Modificar»)."""

    template_name = "tours/widgets/foto.html"

    def __init__(self, quitar_texto, attrs=None):
        super().__init__(attrs)
        self.quitar_texto = quitar_texto

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context["quitar_texto"] = self.quitar_texto
        return context


def campo_foto(label, quitar_texto):
    return forms.ImageField(
        label=label,
        required=False,
        help_text=FOTO_AYUDA,
        validators=[FileExtensionValidator(FOTO_FORMATOS), validar_peso_foto],
        widget=FotoInput(quitar_texto, attrs={"class": "form-input", "accept": "image/jpeg,image/png,image/webp"}),
        error_messages={
            "invalid_image": "El archivo no es una imagen válida. Sube una foto JPG, PNG o WebP.",
            "invalid_extension": "Formato no admitido. Sube una foto JPG, PNG o WebP.",
        },
    )


def tendra_foto(form, cleaned):
    """Si el registro quedará con foto al guardar: una nueva, o la actual si no se marcó «Borrar».

    Django deja en cleaned["foto"] el archivo nuevo, la foto actual si no se tocó el campo,
    o False si se marcó «Borrar». Si el campo tiene errores, se mira la foto actual.
    """
    if "foto" in cleaned:
        return bool(cleaned["foto"])
    return bool(form.instance.foto)


def _texto(placeholder="", **attrs):
    return forms.TextInput(attrs={"class": "form-input", "placeholder": placeholder, **attrs})


def _descripcion_foto():
    """La descripción de la foto suele ser una frase larga: caja de varias líneas."""
    return forms.Textarea(attrs={"class": "form-input", "rows": 3, "maxlength": 250})


class IconoSelect(forms.RadioSelect):
    """Opciones de ícono como una cuadrícula de botones con el dibujo de cada uno."""

    template_name = "tours/widgets/iconos.html"

    def create_option(self, *args, **kwargs):
        option = super().create_option(*args, **kwargs)
        option["svg"] = iconos.trazo(option["value"])
        return option


def _lista(texto):
    """Una línea por elemento: quita viñetas, espacios y líneas vacías."""
    return [linea.strip().lstrip("-•*·").strip() for linea in texto.splitlines() if linea.strip().lstrip("-•*·").strip()]


class TourForm(forms.ModelForm):
    foto = campo_foto("Subir foto propia", "Quitar la foto propia (vuelve a la del destino)")
    # Incluye / No incluye: una línea por elemento (se guardan como InclusionExclusion).
    incluye = forms.CharField(
        label="Incluye",
        required=False,
        help_text="Una línea por cada cosa que incluye el tour.",
        widget=forms.Textarea(attrs={"class": "form-input", "rows": 6, "placeholder": "Transporte autorizado\nGuía de turismo\nAlmuerzo"}),
    )
    no_incluye = forms.CharField(
        label="No incluye",
        required=False,
        help_text="Una línea por cada cosa que no incluye.",
        widget=forms.Textarea(attrs={"class": "form-input", "rows": 6, "placeholder": "Comidas y bebidas extras\nPropinas"}),
    )

    class Meta:
        model = Tour
        fields = [
            "title", "subtitulo", "destination", "categorias", "duration_days", "horario", "description",
            "price_usd", "precio_anterior", "notas_precio", "publicado", "pago_en_linea", "informacion_adicional", "foto", "foto_alt",
        ]
        labels = {"foto_alt": "Descripción de la foto", "categorias": "Tipo de viaje"}
        help_texts = {
            "categorias": "Marca todas las que apliquen: en el sitio se puede filtrar los tours por tipo de viaje.",
            "description": "Se muestran unas 3 líneas en la tarjeta del sitio.",
            "foto_alt": "Qué se ve en la foto, para lectores de pantalla y Google. Ej.: «Kayak entre manglares».",
        }
        widgets = {
            "title": _texto("Ej. Galápagos Luxury Cruise"),
            "destination": forms.Select(attrs={"class": "form-input"}),
            "categorias": forms.CheckboxSelectMultiple(),
            "duration_days": forms.NumberInput(attrs={"class": "form-input", "min": "1", "max": str(Tour.MAX_DURATION_DAYS), "step": "1"}),
            "description": forms.Textarea(attrs={"class": "form-input", "rows": 4}),
            "price_usd": forms.NumberInput(attrs={"class": "form-input", "step": "0.01", "min": "0.01"}),
            "precio_anterior": forms.NumberInput(attrs={"class": "form-input", "step": "0.01", "min": "0.01"}),
            "notas_precio": _texto("Ej. $355 en compartido / $575 en privado"),
            "subtitulo": _texto("Ej. Full Day – Naturaleza y alta montaña"),
            "horario": _texto("Ej. Salida 07:00 · Retorno 17:00 aprox."),
            "informacion_adicional": forms.Textarea(attrs={"class": "form-input", "rows": 6}),
            "foto_alt": _descripcion_foto(),
        }
        error_messages = {
            "destination": {
                "required": "Selecciona un destino de la lista.",
                "invalid_choice": "El destino seleccionado no existe. Elige uno de la lista.",
            },
            "duration_days": {
                "required": "Indica la duración en días.",
                "invalid": "La duración debe ser un número entero de días.",
            },
            "price_usd": {
                "required": "Indica el precio.",
                "invalid": "Ingresa un precio válido (por ejemplo 1500.00).",
            },
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["destination"].queryset = Destination.objects.all()
        self.fields["destination"].empty_label = "— Selecciona un destino —"
        self.fields["price_usd"].help_text = "Por persona. Puede quedar vacío solo si el tour no está publicado."
        if self.instance.pk:
            items = self.instance.inclusiones_exclusiones.all()
            Tipo = InclusionExclusion.Tipo
            self.fields["incluye"].initial = "\n".join(i.descripcion for i in items if i.tipo == Tipo.INCLUYE)
            self.fields["no_incluye"].initial = "\n".join(i.descripcion for i in items if i.tipo == Tipo.NO_INCLUYE)

    def _validar_lista(self, campo):
        lineas = _lista(self.cleaned_data.get(campo, ""))
        maximo = InclusionExclusion._meta.get_field("descripcion").max_length
        largas = [n for n, linea in enumerate(lineas, start=1) if len(linea) > maximo]
        if largas:
            raise forms.ValidationError(f"La línea {largas[0]} pasa de {maximo} caracteres: divídela en dos.")
        return lineas

    def clean_incluye(self):
        return self._validar_lista("incluye")

    def clean_no_incluye(self):
        return self._validar_lista("no_incluye")

    def guardar_inclusiones(self, tour):
        """Reemplaza el incluye / no incluye del tour por las líneas del formulario."""
        Tipo = InclusionExclusion.Tipo
        tour.inclusiones_exclusiones.all().delete()
        InclusionExclusion.objects.bulk_create(
            [InclusionExclusion(tour=tour, tipo=Tipo.INCLUYE, descripcion=d) for d in self.cleaned_data["incluye"]]
            + [InclusionExclusion(tour=tour, tipo=Tipo.NO_INCLUYE, descripcion=d) for d in self.cleaned_data["no_incluye"]]
        )

    def clean_title(self):
        title = " ".join(self.cleaned_data["title"].split())
        if len(title) < 3:
            raise forms.ValidationError("El título debe tener al menos 3 caracteres.")
        return title

    def clean_description(self):
        description = self.cleaned_data["description"].strip()
        if len(description) < 10:
            raise forms.ValidationError("La descripción debe tener al menos 10 caracteres.")
        return description

    def clean(self):
        cleaned = super().clean()
        if tendra_foto(self, cleaned) and not cleaned.get("foto_alt", "").strip():
            self.add_error("foto_alt", "Describe la foto: la leen los lectores de pantalla y Google.")
        return cleaned


class DestinationForm(forms.ModelForm):
    foto = campo_foto("Subir foto", "Quitar la foto actual")

    class Meta:
        model = Destination
        fields = [
            "name", "name_en", "frase", "frase_en",
            "foto", "foto_alt", "foto_alt_en",
            "orden",
        ]
        labels = {"name": "Nombre", "name_en": "Nombre en inglés"}
        help_texts = {
            "frase": "Aparece bajo el nombre en la sección «Destinos».",
            "orden": "Los destinos se muestran de menor a mayor.",
        }
        widgets = {
            "name": _texto("Ej. Galápagos"),
            "name_en": _texto("Ej. Galápagos"),
            "frase": _texto("Ej. Islas encantadas"),
            "frase_en": _texto("Ej. The Enchanted Isles"),
            "foto_alt": _descripcion_foto(),
            "foto_alt_en": _descripcion_foto(),
            "orden": forms.NumberInput(attrs={"class": "form-input", "min": "0", "step": "1"}),
        }
        error_messages = {"name": {"required": "Indica el nombre del destino."}}

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        repetido = Destination.objects.filter(name__iexact=name).exclude(pk=self.instance.pk)
        if repetido.exists():
            raise forms.ValidationError("Ya existe un destino con ese nombre.")
        return name

    def clean(self):
        cleaned = super().clean()
        if tendra_foto(self, cleaned):
            for campo in ("foto_alt", "foto_alt_en"):
                if not cleaned.get(campo, "").strip():
                    self.add_error(campo, "Describe la foto: la leen los lectores de pantalla y Google.")
        return cleaned

    def save(self, commit=True):
        # Las fotos que sube el equipo son propias: al cambiar o quitar la foto se borra el
        # crédito de la anterior (las cuatro fotos iniciales son de Wikimedia, con licencia CC).
        destino = super().save(commit=False)
        if "foto" in self.changed_data:
            destino.credito_tema = destino.credito_autor = destino.credito_licencia = destino.credito_url = ""
        if commit:
            destino.save()
        return destino


class CategoriaForm(forms.ModelForm):
    """El slug (clave del filtro en el sitio) se genera del nombre al crear y no cambia al editar."""

    icono = forms.ChoiceField(
        label="Elige el ícono de la categoría",
        choices=iconos.OPCIONES,
        required=False,
        widget=IconoSelect,
        help_text="Se muestra junto al nombre en el filtro y en las etiquetas de los tours del sitio.",
        error_messages={"invalid_choice": "Elige un ícono de la lista."},
    )

    class Meta:
        model = Categoria
        fields = ["nombre", "nombre_en", "icono", "orden"]
        labels = {"nombre": "Nombre", "nombre_en": "Nombre en inglés"}
        help_texts = {"orden": "Los botones del filtro del sitio se muestran de menor a mayor."}
        widgets = {
            "nombre": _texto("Ej. Aventura"),
            "nombre_en": _texto("Ej. Adventure"),
            "orden": forms.NumberInput(attrs={"class": "form-input", "min": "0", "step": "1"}),
        }
        error_messages = {"nombre": {"required": "Indica el nombre de la categoría."}}

    def clean_nombre(self):
        nombre = " ".join(self.cleaned_data["nombre"].split())
        repetida = Categoria.objects.filter(nombre__iexact=nombre).exclude(pk=self.instance.pk)
        if repetida.exists():
            raise forms.ValidationError("Ya existe una categoría con ese nombre.")
        if not slugify(nombre):
            raise forms.ValidationError("El nombre debe tener letras o números.")
        return nombre

    def save(self, commit=True):
        categoria = super().save(commit=False)
        if not categoria.slug:
            base = slugify(categoria.nombre)[:110]
            slug, n = base, 2
            while Categoria.objects.filter(slug=slug).exists():
                slug, n = f"{base}-{n}", n + 1
            categoria.slug = slug
        if commit:
            categoria.save()
        return categoria


# ---------------------------------------------------------------- Itinerario y galería del tour

class DiaItinerarioForm(forms.ModelForm):
    class Meta:
        model = DiaItinerario
        fields = ["numero_dia", "titulo_dia", "descripcion_detallada"]
        labels = {"numero_dia": "Día", "titulo_dia": "Título del día", "descripcion_detallada": "Qué se hace"}
        widgets = {
            "numero_dia": forms.NumberInput(attrs={"class": "form-input", "min": "1", "max": str(Tour.MAX_DURATION_DAYS)}),
            "titulo_dia": _texto("Ej. Parque Nacional Cotopaxi – Refugio José Rivas"),
            "descripcion_detallada": forms.Textarea(attrs={"class": "form-input", "rows": 4}),
        }
        error_messages = {
            "titulo_dia": {"required": "Ponle un título al día."},
            "descripcion_detallada": {"required": "Describe qué se hace este día."},
            "numero_dia": {"required": "Indica el número del día."},
        }


class BaseItinerarioFormSet(forms.BaseInlineFormSet):
    def clean(self):
        # Antes que la validación de Django, para mostrar el error en el día repetido
        # (la de Django solo da un mensaje general de «información duplicada»).
        vistos = set()
        for form in self.forms:
            if not form.cleaned_data or form.cleaned_data.get("DELETE"):
                continue
            numero = form.cleaned_data.get("numero_dia")
            if numero in vistos:
                form.add_error("numero_dia", f"El día {numero} está repetido.")
            vistos.add(numero)
        super().clean()


ItinerarioFormSet = forms.inlineformset_factory(
    Tour, DiaItinerario, form=DiaItinerarioForm, formset=BaseItinerarioFormSet, extra=0, can_delete=True,
)


class FotoTourForm(forms.ModelForm):
    foto = forms.ImageField(
        label="Foto",
        help_text=FOTO_AYUDA,
        validators=[FileExtensionValidator(FOTO_FORMATOS), validar_peso_foto],
        # La misma zona de «Elegir una foto o arrastrarla aquí» que la foto de la tarjeta.
        widget=FotoInput("", attrs={"class": "form-input", "accept": "image/jpeg,image/png,image/webp"}),
        error_messages={
            "required": "Elige una foto.",
            "invalid_image": "El archivo no es una imagen válida. Sube una foto JPG, PNG o WebP.",
            "invalid_extension": "Formato no admitido. Sube una foto JPG, PNG o WebP.",
        },
    )

    class Meta:
        model = FotoTour
        fields = ["foto", "foto_alt", "orden"]
        labels = {"foto_alt": "Descripción de la foto", "orden": "Orden"}
        widgets = {
            # Varias líneas: la descripción completa se ve sin desplazarse (crece al escribir).
            "foto_alt": forms.Textarea(attrs={"class": "form-input", "rows": 3, "maxlength": 250, "placeholder": "Ej. Tortuga gigante en la Reserva El Chato", "data-crece": ""}),
            # El orden no se escribe: lo pone el script según la posición de la tarjeta.
            "orden": forms.HiddenInput(),
        }
        error_messages = {"foto_alt": {"required": "Describe la foto: la leen los lectores de pantalla y Google."}}


GaleriaFormSet = forms.inlineformset_factory(Tour, FotoTour, form=FotoTourForm, extra=0, can_delete=True)


# ---------------------------------------------------------------- Filtros de la lista de tours (CRM)

class TourFiltroForm(forms.Form):
    """Buscar, filtrar y ordenar la lista de tours del CRM (formulario GET)."""

    DURACIONES = {"1": (1, 1), "2-3": (2, 3), "4-7": (4, 7), "8+": (8, 99)}
    ORDENES = {
        "recientes": ("-created_at",),
        "nombre": ("title",),
        "precio": ("price_usd", "title"),
        "-precio": ("-price_usd", "title"),
        "duracion": ("duration_days", "title"),
    }

    q = forms.CharField(label="Buscar", required=False, widget=forms.SearchInput(attrs={"placeholder": "Nombre o descripción del tour"}))
    destino = forms.ModelChoiceField(label="Destino", required=False, queryset=Destination.objects.all(), empty_label="Todos")
    categoria = forms.ModelChoiceField(label="Tipo de viaje", required=False, queryset=Categoria.objects.all(), empty_label="Todos")
    estado = forms.ChoiceField(
        label="Estado",
        required=False,
        choices=[("", "Todos"), ("publicados", "Publicados"), ("borradores", "Borradores"), ("sin-precio", "Sin precio"), ("oferta", "Con oferta")],
    )
    duracion = forms.ChoiceField(
        label="Duración",
        required=False,
        choices=[("", "Cualquiera"), ("1", "1 día"), ("2-3", "2 a 3 días"), ("4-7", "4 a 7 días"), ("8+", "8 días o más")],
    )
    orden = forms.ChoiceField(
        label="Ordenar por",
        required=False,
        choices=[("recientes", "Más recientes"), ("nombre", "Nombre (A–Z)"), ("precio", "Precio: menor a mayor"), ("-precio", "Precio: mayor a menor"), ("duracion", "Duración")],
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-input")

    def filtrar(self, queryset):
        if not self.is_valid():
            return queryset.order_by("-created_at")
        data = self.cleaned_data
        if data["q"]:
            queryset = queryset.filter(Q(title__icontains=data["q"]) | Q(description__icontains=data["q"]) | Q(subtitulo__icontains=data["q"]))
        if data["destino"]:
            queryset = queryset.filter(destination=data["destino"])
        if data["categoria"]:
            queryset = queryset.filter(categorias=data["categoria"])
        estado = data["estado"]
        if estado == "publicados":
            queryset = queryset.filter(publicado=True)
        elif estado == "borradores":
            queryset = queryset.filter(publicado=False)
        elif estado == "sin-precio":
            queryset = queryset.filter(price_usd__isnull=True)
        elif estado == "oferta":
            queryset = queryset.filter(precio_anterior__isnull=False)
        if data["duracion"] in self.DURACIONES:
            minimo, maximo = self.DURACIONES[data["duracion"]]
            queryset = queryset.filter(duration_days__gte=minimo, duration_days__lte=maximo)
        return queryset.order_by(*self.ORDENES.get(data["orden"] or "recientes"))

    @property
    def activo(self):
        """True si hay algún filtro aplicado (el orden no cuenta), para mostrar «Quitar filtros»."""
        return self.is_valid() and any(v for k, v in self.cleaned_data.items() if k != "orden")
