"""Formularios de Clientes (viajeros con cuenta en el sitio) y de Regalos del CRM."""

from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Count, Exists, OuterRef, Q
from django.utils import timezone

from tours.models import Categoria, Destination, LeadCotizacion, Regalo, Tour

from .forms import EstiloPanelMixin


def clientes():
    """Viajeros con cuenta en el sitio: usuarios activos que no son del equipo."""
    return get_user_model().objects.filter(is_staff=False, is_active=True)


class ClienteFiltroForm(EstiloPanelMixin, forms.Form):
    ORDENES = [
        ("-date_joined", "Más recientes"),
        ("date_joined", "Más antiguos"),
        ("nombre", "Nombre (A-Z)"),
        ("-favoritos", "Más favoritos"),
        ("-cotizaciones", "Más cotizaciones"),
    ]
    PREFERENCIAS = [("", "Todos"), ("con", "Con preferencias"), ("sin", "Sin preferencias")]

    q = forms.CharField(label="Buscar", required=False, widget=forms.SearchInput(attrs={"placeholder": "Nombre o email"}))
    interes = forms.ModelChoiceField(label="Interés", required=False, queryset=Categoria.objects.order_by("nombre"), empty_label="Todos")
    destino = forms.ModelChoiceField(label="Destino preferido", required=False, queryset=Destination.objects.order_by("name"), empty_label="Todos")
    preferencias = forms.ChoiceField(label="Preferencias", required=False, choices=PREFERENCIAS)
    orden = forms.ChoiceField(label="Ordenar por", required=False, choices=ORDENES)

    def filtrar(self, queryset):
        queryset = queryset.annotate(
            n_favoritos=Count("favoritos", distinct=True),
            n_cotizaciones=Count("cotizaciones", distinct=True),
            n_regalos=Count("regalos", distinct=True),
            # Ya cotizó (con su cuenta o con su correo): si no, tiene la bienvenida pendiente.
            ya_cotizo=Exists(LeadCotizacion.objects.filter(
                Q(usuario=OuterRef("pk")) | Q(email_cliente__iexact=OuterRef("email"))
            )),
        )
        orden = "-date_joined"
        if self.is_valid():
            data = self.cleaned_data
            if data["q"]:
                queryset = queryset.filter(
                    Q(first_name__icontains=data["q"]) | Q(last_name__icontains=data["q"]) | Q(email__icontains=data["q"])
                )
            if data["interes"]:
                queryset = queryset.filter(perfil_viajero__intereses=data["interes"])
            if data["destino"]:
                queryset = queryset.filter(perfil_viajero__destino_preferido=data["destino"])
            con_preferencias = (
                Q(perfil_viajero__intereses__isnull=False)
                | Q(perfil_viajero__destino_preferido__isnull=False)
                | ~Q(perfil_viajero__frecuencia_viaje="")
            ) & Q(perfil_viajero__isnull=False)
            if data["preferencias"] == "con":
                queryset = queryset.filter(con_preferencias)
            elif data["preferencias"] == "sin":
                queryset = queryset.exclude(con_preferencias)
            orden = data["orden"] or orden
        campo = {
            "nombre": "first_name", "-favoritos": "-n_favoritos", "-cotizaciones": "-n_cotizaciones",
        }.get(orden, orden)
        return queryset.distinct().order_by(campo, "-date_joined")

    @property
    def activo(self):
        """True si hay algún filtro aplicado (el orden no cuenta)."""
        return self.is_valid() and any(v for k, v in self.cleaned_data.items() if k != "orden")


class ClienteChoiceField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, user):
        return f"{user.first_name or user.email} · {user.email}"


class RegaloForm(EstiloPanelMixin, forms.ModelForm):
    """Nuevo beneficio (modelo Regalo) y a quién se envía: a los clientes elegidos o a todos."""

    PARA_ELEGIDOS = "elegidos"
    PARA_TODOS = "todos"

    para = forms.ChoiceField(
        label="Enviar a",
        choices=[(PARA_ELEGIDOS, "Clientes elegidos"), (PARA_TODOS, "Todos los clientes")],
        initial=PARA_ELEGIDOS,
        widget=forms.RadioSelect,
    )
    destinatarios = ClienteChoiceField(
        label="Clientes", required=False, queryset=clientes().order_by("first_name", "email"),
        widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = Regalo
        fields = ["titulo", "mensaje", "descuento_pct", "tour", "vence"]
        widgets = {
            "mensaje": forms.Textarea(attrs={"rows": 4, "placeholder": "Por ser de nuestros primeros viajeros, te regalamos…"}),
            "titulo": forms.TextInput(attrs={"placeholder": "10% en tu próximo viaje"}),
            "descuento_pct": forms.NumberInput(attrs={"min": 1, "max": 100, "placeholder": "Opcional"}),
            "vence": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["tour"].queryset = Tour.objects.filter(publicado=True).order_by("title")
        self.fields["tour"].empty_label = "Cualquier tour"
        # Las casillas y los radios no llevan la clase de los campos de texto.
        for nombre in ("para", "destinatarios"):
            self.fields[nombre].widget.attrs.pop("class", None)

    def clean_vence(self):
        vence = self.cleaned_data.get("vence")
        if vence and vence < timezone.localdate():
            raise forms.ValidationError("La fecha de vencimiento ya pasó.")
        return vence

    def clean(self):
        data = super().clean()
        if data.get("para") == self.PARA_ELEGIDOS and not data.get("destinatarios"):
            self.add_error("destinatarios", "Elige al menos un cliente, o envíalo a todos.")
        return data

    def lista_destinatarios(self):
        """Clientes que recibirán el regalo (después de validar)."""
        if self.cleaned_data["para"] == self.PARA_TODOS:
            return list(clientes())
        return list(self.cleaned_data["destinatarios"])
