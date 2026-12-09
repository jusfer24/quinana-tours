"""API pública de solo lectura del catálogo, para el sitio Astro.

Astro la consulta al generar la página (SSG), así que no necesita sesión ni CSRF.
Solo expone lo que se publica en el sitio; la edición sigue siendo exclusiva del CRM.

- /api/destinos/    Regiones del sitio: nombre y frase (es/en), foto y su crédito.
- /api/categorias/  Tipos de viaje (es/en) con su slug, que es la clave del filtro del sitio,
                    y su ícono (el trazo SVG, para que el sitio dibuje el mismo que el CRM).
- /api/tours/       Tours publicados con su foto (vacía si el tour usa la de su destino), los
                    slugs de sus categorías y la información adicional que se ve al abrir el
                    tour: subtítulo, horario, oferta, itinerario por días, incluye / no incluye,
                    información adicional y galería. Los borradores (publicado=False) no salen.
                    `pago_en_linea` dice si el sitio muestra «Pagar ahora» (ver integrations.pagos).

Las fotos van con URL absoluta (Astro las descarga y optimiza al compilar).
"""

from rest_framework import serializers
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny

from .models import Categoria, DiaItinerario, Destination, FotoTour, InclusionExclusion, Tour


class PublicDestinationSerializer(serializers.ModelSerializer):
    credito = serializers.SerializerMethodField()

    class Meta:
        model = Destination
        fields = ["id", "name", "name_en", "frase", "frase_en", "foto", "foto_alt", "foto_alt_en", "credito"]

    def get_credito(self, destino):
        if not destino.tiene_credito:
            return None
        return {
            "tema": destino.credito_tema or destino.name,
            "autor": destino.credito_autor,
            "licencia": destino.credito_licencia,
            "url": destino.credito_url,
        }


class PublicCategoriaSerializer(serializers.ModelSerializer):
    icono_svg = serializers.CharField(read_only=True)

    class Meta:
        model = Categoria
        fields = ["id", "slug", "nombre", "nombre_en", "icono", "icono_svg"]


class PublicDiaSerializer(serializers.ModelSerializer):
    dia = serializers.IntegerField(source="numero_dia")
    titulo = serializers.CharField(source="titulo_dia")
    descripcion = serializers.CharField(source="descripcion_detallada")

    class Meta:
        model = DiaItinerario
        fields = ["dia", "titulo", "descripcion"]


class PublicFotoTourSerializer(serializers.ModelSerializer):
    class Meta:
        model = FotoTour
        fields = ["foto", "foto_alt"]


class PublicTourSerializer(serializers.ModelSerializer):
    destination = serializers.CharField(source="destination.name")
    duration_label = serializers.CharField()
    categorias = serializers.SlugRelatedField(many=True, read_only=True, slug_field="slug")
    itinerario = PublicDiaSerializer(many=True, read_only=True)
    incluye = serializers.SerializerMethodField()
    no_incluye = serializers.SerializerMethodField()
    galeria = PublicFotoTourSerializer(many=True, read_only=True)
    pago_en_linea = serializers.BooleanField(source="se_puede_pagar_en_linea", read_only=True)

    class Meta:
        model = Tour
        fields = [
            "id", "title", "subtitulo", "destination", "duration_days", "duration_label", "horario", "description",
            "price_usd", "precio_anterior", "notas_precio", "pago_en_linea", "foto", "foto_alt", "categorias",
            "itinerario", "incluye", "no_incluye", "informacion_adicional", "galeria",
        ]

    def _items(self, tour, tipo):
        return [item.descripcion for item in tour.inclusiones_exclusiones.all() if item.tipo == tipo]

    def get_incluye(self, tour):
        return self._items(tour, InclusionExclusion.Tipo.INCLUYE)

    def get_no_incluye(self, tour):
        return self._items(tour, InclusionExclusion.Tipo.NO_INCLUYE)


class PublicDestinationListView(ListAPIView):
    queryset = Destination.objects.all()
    serializer_class = PublicDestinationSerializer
    permission_classes = [AllowAny]
    authentication_classes = []  # catálogo público: no lee la sesión


class PublicCategoriaListView(ListAPIView):
    queryset = Categoria.objects.all()
    serializer_class = PublicCategoriaSerializer
    permission_classes = [AllowAny]
    authentication_classes = []


class PublicTourListView(ListAPIView):
    queryset = (
        Tour.objects.filter(publicado=True)
        .select_related("destination")
        .prefetch_related("categorias", "itinerario", "inclusiones_exclusiones", "galeria")
    )
    serializer_class = PublicTourSerializer
    permission_classes = [AllowAny]
    authentication_classes = []
