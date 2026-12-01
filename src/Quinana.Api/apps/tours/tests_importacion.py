"""Carga del catálogo real de Quinana (cargar_catalogo y tours/datos/tours_quinana.json)."""

import io
import json
import pathlib
import shutil
import tempfile
from decimal import Decimal

from django.core.management import call_command
from django.test import TestCase, override_settings
from PIL import Image


from .management.commands.cargar_catalogo import DATOS, TOURS_DE_EJEMPLO
from .models import Destination, LeadCotizacion, PagoHito, Tour

MEDIA_DE_PRUEBA = tempfile.mkdtemp(prefix="quinana-media-importacion-")


def tearDownModule():
    shutil.rmtree(MEDIA_DE_PRUEBA, ignore_errors=True)


def cargar(*args):
    salida = io.StringIO()
    call_command("cargar_catalogo", *args, stdout=salida, stderr=io.StringIO())
    return salida.getvalue()


class DatosDeQuinanaTestCase(TestCase):
    """El archivo de datos generado de los Word, con las correcciones acordadas."""

    @classmethod
    def setUpTestData(cls):
        cls.datos = {t["title"]: t for t in json.loads(DATOS.read_text(encoding="utf-8"))}

    def test_tildes_intactas(self):
        texto = DATOS.read_text(encoding="utf-8")
        self.assertNotIn(chr(0xFFFD), texto)
        self.assertIn("Cumbre Rumiñahui", self.datos)
        self.assertIn("Cañón del Cotundo", self.datos)

    def test_correcciones_acordadas(self):
        entradas = [i for t in self.datos.values() for i in t["no_incluye"] if "Parque Nacional Galápagos" in i]
        self.assertTrue(entradas)
        self.assertTrue(all(i == "Entrada al Parque Nacional Galápagos: nacionales USD 30; extranjeros USD 200" for i in entradas))
        otavalo = self.datos["Tour Otavalo, Cuicocha – Quitsato"]
        self.assertFalse(any("Pailón" in i for i in otavalo["incluye"]))
        self.assertIn("Propinas", self.datos["Tour Cotopaxi y Quilotoa"]["no_incluye"])
        # Papallacta estaba duplicado: una sola vez.
        self.assertEqual(sum(t.startswith("Papallacta") for t in self.datos), 1)
        # «Turismo Paradise» sale del itinerario y queda en la información adicional.
        classic = self.datos["Galápagos Classic"]
        self.assertFalse(any("Turismo Paradise" in d["descripcion"] for d in classic["itinerario"]))
        self.assertIn("Turismo Paradise", classic["informacion_adicional"])

    def test_borradores_sin_precio(self):
        borradores = sorted(t for t, d in self.datos.items() if not d["publicado"])
        self.assertEqual(borradores, ["Cuyabeno 4 días", "Cuyabeno 5 días", "Tour Volcán Chimborazo"])


class CargarCatalogoTestCase(TestCase):
    def test_carga_los_tours_reales_sin_duplicar(self):
        self.assertIn("43 tours creados", cargar())
        self.assertEqual(Tour.objects.count(), 43)
        self.assertEqual(Tour.objects.filter(publicado=True).count(), 40)
        self.assertIn("0 tours creados", cargar())  # se puede repetir
        self.assertEqual(Tour.objects.count(), 43)

    def test_tour_con_oferta_itinerario_e_incluye(self):
        cargar()
        tour = Tour.objects.get(title="Tour Cotopaxi – Bike")
        self.assertEqual(tour.price_usd, Decimal("60"))
        self.assertEqual(tour.precio_anterior, Decimal("75"))
        self.assertIn("Salida: 07:00", tour.horario)
        self.assertIn("Bicicleta y casco", tour.inclusiones_exclusiones.values_list("descripcion", flat=True))
        cumbre = Tour.objects.get(title="Cumbre Cotopaxi")
        self.assertEqual(cumbre.price_usd, Decimal("355"))
        self.assertEqual(cumbre.notas_precio, "$355 en compartido / $575 en privado")
        self.assertEqual(list(cumbre.itinerario.values_list("numero_dia", flat=True)), [1, 2])

    def test_api_publica_solo_los_publicados(self):
        cargar()
        titulos = [t["title"] for t in self.client.get("/api/tours/").json()]
        self.assertEqual(len(titulos), 40)
        self.assertNotIn("Tour Volcán Chimborazo", titulos)

    def test_reemplazar_ejemplos(self):
        andes = Destination.objects.get(name="Andes")
        ejemplo = Tour.objects.create(title=TOURS_DE_EJEMPLO[0], destination=andes, duration_days=1, description="Tour de ejemplo.", price_usd=Decimal("10"))
        con_cliente = Tour.objects.create(title=TOURS_DE_EJEMPLO[1], destination=andes, duration_days=1, description="Tour de ejemplo.", price_usd=Decimal("10"))
        datos = {"numero_pasajeros": 2, "fecha_estimada": "2027-01-10"}
        demo = LeadCotizacion.objects.create(tour=ejemplo, email_cliente="ana@demo.quinana.test", nombre_cliente="Ana", **datos)
        PagoHito.objects.create(lead=demo, monto=Decimal("5"), tipo_pago="ABONO", estado_transaccion="APROBADA")
        LeadCotizacion.objects.create(tour=con_cliente, email_cliente="cliente@real.com", nombre_cliente="Cliente", **datos)

        cargar("--reemplazar-ejemplos")

        self.assertFalse(Tour.objects.filter(pk=ejemplo.pk).exists())
        self.assertFalse(LeadCotizacion.objects.filter(email_cliente__endswith="@demo.quinana.test").exists())
        # Tiene una cotización real: no se borra, queda como borrador.
        con_cliente.refresh_from_db()
        self.assertFalse(con_cliente.publicado)


@override_settings(MEDIA_ROOT=MEDIA_DE_PRUEBA)
class FotosTestCase(TestCase):
    def test_sube_portada_y_galeria_en_webp(self):
        datos = next(t for t in json.loads(DATOS.read_text(encoding="utf-8")) if t["title"] == "Cumbre Pasochoa")
        carpeta = pathlib.Path(tempfile.mkdtemp(prefix="quinana-fotos-"))
        self.addCleanup(shutil.rmtree, carpeta, ignore_errors=True)
        for foto in datos["fotos"]:
            ruta = carpeta / foto["archivo"]
            ruta.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (2400, 1600), (30, 90, 60)).save(ruta, "JPEG" if ruta.suffix.lower() in (".jpg", ".jpeg") else "PNG")

        salida = cargar("--fotos", str(carpeta))

        tour = Tour.objects.get(title="Cumbre Pasochoa")
        self.assertIn("Cumbre Pasochoa", salida)
        self.assertTrue(tour.foto.name.endswith(".webp"))
        self.assertTrue(tour.foto_alt.startswith("Cumbre Pasochoa"))
        with Image.open(tour.foto.path) as img:
            self.assertEqual(img.width, 1600)  # reducida al ancho máximo
        self.assertEqual(tour.galeria.count(), len(datos["fotos"]) - 1)
        # Otra corrida no vuelve a subirlas.
        cargar("--fotos", str(carpeta))
        self.assertEqual(Tour.objects.get(pk=tour.pk).galeria.count(), len(datos["fotos"]) - 1)
