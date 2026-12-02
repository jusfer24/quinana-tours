"""Carga los destinos y los tours de Quinana que muestra el sitio público.

Ejecutar con:
    python manage.py cargar_catalogo
    python manage.py cargar_catalogo --fotos "C:/ruta/src_QuinanaTours/Fotos"
    python manage.py cargar_catalogo --reemplazar-ejemplos --fotos "…/Fotos"

Los tours salen de tours/datos/tours_quinana.json, generado a partir de los documentos Word de
Quinana (circuitos, cumbres, Galápagos, Amazonía y Sierra) con las correcciones acordadas con el
equipo. Cada tour trae su itinerario por días, incluye / no incluye, información adicional,
precio (y precio anterior si hay oferta) y la lista de fotos elegidas de la carpeta de Quinana.

Se puede correr varias veces sin duplicar: solo crea los tours que faltan (se buscan por título)
y no toca los que ya existen, porque el catálogo se edita en el CRM. A los destinos solo les
completa los textos y la foto vacíos.

--fotos        Carpeta «Fotos» de Quinana: sube la portada y la galería (comprimidas a WebP) a
               los tours que todavía no tienen fotos. Sin ella, los tours usan la foto del destino.
--reemplazar-ejemplos
               Borra los 9 tours de ejemplo del inicio del proyecto y sus cotizaciones de
               demostración (correos @demo.quinana.test). No borra cotizaciones reales: si un tour
               de ejemplo tiene alguna, se deja como borrador y se avisa.
"""

import io
import json
import pathlib
from decimal import Decimal

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from PIL import Image, ImageOps

from tours.datos import DESTINOS, completar_categorias, completar_destinos, completar_iconos, quitar_fotos_perdidas
from tours.models import Categoria, DiaItinerario, Destination, FotoTour, InclusionExclusion, LeadCotizacion, PagoHito, Tour

DATOS = pathlib.Path(__file__).resolve().parents[2] / "datos" / "tours_quinana.json"

# Tours inventados al inicio del proyecto (antes del catálogo real de Quinana).
TOURS_DE_EJEMPLO = [
    "Galápagos: crucero por las islas centrales",
    "Galápagos island hopping",
    "Laguna del Quilotoa y Cotopaxi",
    "Avenida de los Volcanes y Baños",
    "Quito colonial y Mitad del Mundo",
    "Lodge en la Reserva Cuyabeno",
    "Río Napo y selva de Tena",
    "Puerto López e Isla de la Plata",
    "Ruta del Spondylus: Montañita y Puerto López",
]
CORREO_DEMO = "@demo.quinana.test"
ANCHO_MAXIMO = 1600  # px: suficiente para la portada a pantalla completa
CALIDAD_WEBP = 80


def cargar_tours():
    return json.loads(DATOS.read_text(encoding="utf-8"))


def webp(ruta):
    """La foto, girada según su EXIF, de hasta 1600 px de ancho y comprimida a WebP."""
    with Image.open(ruta) as original:
        img = ImageOps.exif_transpose(original).convert("RGB")
    if img.width > ANCHO_MAXIMO:
        img = img.resize((ANCHO_MAXIMO, round(img.height * ANCHO_MAXIMO / img.width)), Image.LANCZOS)
    salida = io.BytesIO()
    img.save(salida, "WEBP", quality=CALIDAD_WEBP, method=6)
    return salida.getvalue()


def nombre_archivo(tour, n):
    from django.utils.text import slugify

    return f"{slugify(tour.title)[:60]}-{n}.webp"


class Command(BaseCommand):
    help = "Carga los destinos y los tours de Quinana (se puede repetir sin duplicar)."

    def add_arguments(self, parser):
        parser.add_argument("--fotos", help="Carpeta «Fotos» de Quinana para subir la portada y la galería de cada tour.")
        parser.add_argument(
            "--reemplazar-ejemplos",
            action="store_true",
            help="Borra los tours de ejemplo del inicio del proyecto y sus cotizaciones de demostración.",
        )

    def handle(self, *args, **options):
        carpeta_fotos = pathlib.Path(options["fotos"]) if options["fotos"] else None
        if carpeta_fotos and not carpeta_fotos.is_dir():
            raise CommandError(f"No existe la carpeta de fotos: {carpeta_fotos}")

        with transaction.atomic():
            if options["reemplazar_ejemplos"]:
                self.reemplazar_ejemplos()
            for nombre in quitar_fotos_perdidas(Destination):
                self.stderr.write(f"  «{nombre}»: su foto ya no existe; vuelve la inicial hasta subirla de nuevo en el CRM.")
            completar_destinos(Destination, crear=True, con_fotos=True)
            destinos = {d["name"]: Destination.objects.get(name__iexact=d["name"]) for d in DESTINOS}
            completar_categorias(Categoria, Tour)
            completar_iconos(Categoria)
            categorias = {c.slug: c for c in Categoria.objects.all()}

            datos = cargar_tours()
            creados = 0
            for data in datos:
                if Tour.objects.filter(title=data["title"]).exists():
                    continue
                self.crear_tour(data, destinos, categorias)
                creados += 1

        # Las fotos van fuera de la transacción: si una falla, los textos ya quedaron guardados.
        con_fotos = self.subir_fotos(datos, carpeta_fotos) if carpeta_fotos else 0

        borradores = Tour.objects.filter(publicado=False).count()
        self.stdout.write(
            self.style.SUCCESS(
                f"Catálogo listo: {len(destinos)} destinos, {creados} tours creados "
                f"({len(datos) - creados} ya existían y no se tocaron), fotos subidas a {con_fotos} tours."
                + (f" {borradores} en borrador (completarlos en el CRM para publicarlos)." if borradores else "")
            )
        )

    def crear_tour(self, data, destinos, categorias):
        precio = data["price_usd"]
        anterior = data["precio_anterior"]
        tour = Tour(
            title=data["title"],
            subtitulo=data["subtitulo"][:200],
            destination=destinos[data["destination"]],
            duration_days=data["duration_days"],
            horario=data["horario"][:200],
            description=data["description"],
            price_usd=Decimal(str(precio)) if precio is not None else None,
            precio_anterior=Decimal(str(anterior)) if anterior is not None else None,
            notas_precio=data["notas_precio"][:300],
            informacion_adicional=data["informacion_adicional"],
            publicado=data["publicado"],
        )
        # full_clean aplica las mismas validaciones del modelo que el CRM.
        tour.full_clean()
        tour.save()
        tour.categorias.set([categorias[slug] for slug in data["categorias"] if slug in categorias])
        DiaItinerario.objects.bulk_create(
            [DiaItinerario(tour=tour, numero_dia=d["dia"], titulo_dia=d["titulo"][:200], descripcion_detallada=d["descripcion"] or d["titulo"]) for d in data["itinerario"]]
        )
        Tipo = InclusionExclusion.Tipo
        InclusionExclusion.objects.bulk_create(
            [InclusionExclusion(tour=tour, tipo=Tipo.INCLUYE, descripcion=i[:300]) for i in data["incluye"]]
            + [InclusionExclusion(tour=tour, tipo=Tipo.NO_INCLUYE, descripcion=i[:300]) for i in data["no_incluye"]]
        )
        return tour

    def subir_fotos(self, datos, carpeta):
        """Portada y galería para los tours que todavía no tienen ninguna foto propia."""
        con_fotos = 0
        for data in datos:
            tour = Tour.objects.filter(title=data["title"]).first()
            if tour is None or tour.foto or tour.galeria.exists() or not data.get("fotos"):
                continue
            fotos = []
            for foto in data["fotos"]:
                ruta = carpeta / foto["archivo"]
                if ruta.is_file():
                    fotos.append((ruta, foto["alt"]))
                else:
                    self.stderr.write(f"  No se encontró {ruta}: se omite.")
            if not fotos:
                continue
            (portada, alt), *galeria = fotos
            tour.foto.save(nombre_archivo(tour, 0), ContentFile(webp(portada)), save=False)
            tour.foto_alt = alt[:250]
            tour.save(update_fields=["foto", "foto_alt"])
            for orden, (ruta, alt) in enumerate(galeria, start=1):
                foto = FotoTour(tour=tour, foto_alt=alt[:250], orden=orden)
                foto.foto.save(nombre_archivo(tour, orden), ContentFile(webp(ruta)), save=True)
            con_fotos += 1
            self.stdout.write(f"  Fotos: {tour.title} ({len(fotos)})")
        return con_fotos

    def reemplazar_ejemplos(self):
        ejemplos = Tour.objects.filter(title__in=TOURS_DE_EJEMPLO)
        demo = LeadCotizacion.objects.filter(tour__in=ejemplos, email_cliente__endswith=CORREO_DEMO)
        n_demo = demo.count()
        PagoHito.objects.filter(lead__in=demo).delete()  # PROTECT: los pagos se borran antes
        demo.delete()
        borrados = conservados = 0
        for tour in ejemplos:
            if tour.cotizaciones.exists():
                # Tiene cotizaciones reales: no se borra; queda oculto del sitio.
                tour.publicado = False
                tour.save(update_fields=["publicado"])
                conservados += 1
                self.stderr.write(f"  «{tour.title}» tiene cotizaciones reales: queda como borrador.")
                continue
            for archivo in [tour.foto, *[f.foto for f in tour.galeria.all()]]:
                if archivo:
                    archivo.storage.delete(archivo.name)
            tour.delete()
            borrados += 1
        self.stdout.write(f"Tours de ejemplo: {borrados} borrados, {conservados} conservados; {n_demo} cotizaciones de demostración borradas.")
