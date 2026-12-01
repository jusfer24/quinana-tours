"""Información adicional del tour: se edita en el CRM y la API la entrega al sitio.

Cubre: borradores (sin precio y ocultos), oferta (precio anterior), itinerario por días,
incluye / no incluye (una línea por elemento) y galería de fotos.
"""

import shutil
import tempfile
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Destination, DiaItinerario, FotoTour, InclusionExclusion, Tour
from .tests import crear_tour, foto

MEDIA_DE_PRUEBA = tempfile.mkdtemp(prefix="quinana-media-detalle-")


def tearDownModule():
    shutil.rmtree(MEDIA_DE_PRUEBA, ignore_errors=True)


def formsets(dias=(), fotos=()):
    """Datos de los formsets del formulario: itinerario («dias») y galería («galeria»)."""
    datos = {
        "dias-TOTAL_FORMS": str(len(dias)), "dias-INITIAL_FORMS": "0",
        "galeria-TOTAL_FORMS": str(len(fotos)), "galeria-INITIAL_FORMS": "0",
    }
    for i, (numero, titulo, descripcion) in enumerate(dias):
        datos.update({f"dias-{i}-numero_dia": str(numero), f"dias-{i}-titulo_dia": titulo, f"dias-{i}-descripcion_detallada": descripcion})
    for i, (archivo, alt) in enumerate(fotos):
        datos.update({f"galeria-{i}-foto": archivo, f"galeria-{i}-foto_alt": alt, f"galeria-{i}-orden": str(i)})
    return datos


class BorradorYOfertaTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.andes = Destination.objects.get(name="Andes")

    def test_un_borrador_puede_no_tener_precio_y_no_sale_en_la_api(self):
        crear_tour(self.andes, title="Volcán Chimborazo", price_usd=None, publicado=False).full_clean()
        crear_tour(self.andes, title="Cotopaxi")
        titulos = [t["title"] for t in self.client.get("/api/tours/").json()]
        self.assertEqual(titulos, ["Cotopaxi"])

    def test_para_publicar_hace_falta_el_precio(self):
        tour = Tour(title="Volcán Chimborazo", destination=self.andes, duration_days=1, description="Páramo y glaciar.", price_usd=None)
        with self.assertRaises(ValidationError) as error:
            tour.full_clean()
        self.assertIn("price_usd", error.exception.message_dict)

    def test_el_precio_anterior_debe_ser_mayor_que_el_actual(self):
        tour = crear_tour(self.andes, price_usd=Decimal("60"), precio_anterior=Decimal("50"))
        with self.assertRaises(ValidationError) as error:
            tour.full_clean()
        self.assertIn("precio_anterior", error.exception.message_dict)

    def test_valor_estimado_de_un_tour_sin_precio_es_cero(self):
        from .models import LeadCotizacion

        tour = crear_tour(self.andes, price_usd=None, publicado=False)
        lead = LeadCotizacion(tour=tour, numero_pasajeros=3)
        self.assertEqual(lead.valor_estimado, Decimal("0"))


@override_settings(MEDIA_ROOT=MEDIA_DE_PRUEBA)
class DetalleEnElCrmTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.andes = Destination.objects.get(name="Andes")
        cls.tour = crear_tour(cls.andes, title="Cumbre Cotopaxi", duration_days=2)
        cls.editor = get_user_model().objects.create_user(username="editor", password="x", is_staff=True)
        cls.editor.user_permissions.add(*Permission.objects.filter(codename__in=["change_tour", "add_tour"]))

    def setUp(self):
        self.client.force_login(self.editor)

    def guardar(self, **datos):
        valores = {
            "title": self.tour.title, "destination": self.andes.pk, "duration_days": 2,
            "description": self.tour.description, "price_usd": "355.00", "publicado": "on", "foto_alt": "",
            "subtitulo": "Expedición de alta montaña", "horario": "Salida 08:00",
            "precio_anterior": "400.00", "notas_precio": "$355 en compartido / $575 en privado",
            "informacion_adicional": "La cumbre no puede garantizarse.",
            "incluye": "- Transporte privado\n\n• Guía de alta montaña\n", "no_incluye": "Seguro de viaje",
            **formsets(dias=[(1, "Refugio José Rivas", "Subida al refugio."), (2, "Cumbre", "Ascenso de madrugada.")]),
            **datos,
        }
        return self.client.post(reverse("tour_update", args=[self.tour.pk]), valores)

    def test_formulario_muestra_las_secciones_nuevas(self):
        response = self.client.get(reverse("tour_update", args=[self.tour.pk]))
        for texto in ["Itinerario por días", "Incluye / No incluye", "Información adicional", "Galería de fotos", "+ Agregar día"]:
            self.assertContains(response, texto)

    def test_guardar_la_informacion_adicional_llega_a_la_api(self):
        response = self.guardar(**formsets(
            dias=[(1, "Refugio José Rivas", "Subida al refugio."), (2, "Cumbre", "Ascenso de madrugada.")],
            fotos=[(foto("cumbre.jpg"), "Cordada en el glaciar")],
        ))
        self.assertRedirects(response, reverse("tour_list"))
        tour = self.client.get("/api/tours/").json()[0]
        self.assertEqual(tour["subtitulo"], "Expedición de alta montaña")
        self.assertEqual(tour["horario"], "Salida 08:00")
        self.assertEqual(tour["precio_anterior"], "400.00")
        self.assertEqual(tour["notas_precio"], "$355 en compartido / $575 en privado")
        self.assertEqual([d["dia"] for d in tour["itinerario"]], [1, 2])
        self.assertEqual(tour["itinerario"][1]["titulo"], "Cumbre")
        # Viñetas, espacios y líneas vacías se limpian; se conserva el orden.
        self.assertEqual(tour["incluye"], ["Transporte privado", "Guía de alta montaña"])
        self.assertEqual(tour["no_incluye"], ["Seguro de viaje"])
        self.assertEqual(tour["galeria"][0]["foto_alt"], "Cordada en el glaciar")
        self.assertTrue(tour["galeria"][0]["foto"].startswith("http://testserver/media/tours/galeria/"))

    def test_volver_a_guardar_reemplaza_el_incluye(self):
        self.guardar()
        self.guardar(incluye="Solo transporte", **formsets())
        self.assertEqual(
            list(InclusionExclusion.objects.filter(tour=self.tour, tipo="INCLUYE").values_list("descripcion", flat=True)),
            ["Solo transporte"],
        )

    def test_dia_repetido_no_se_guarda(self):
        response = self.guardar(**formsets(dias=[(1, "Uno", "Algo."), (1, "Otro", "Algo más.")]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "El día 1 está repetido.")
        self.assertFalse(DiaItinerario.objects.filter(tour=self.tour).exists())

    def test_quitar_un_dia(self):
        self.guardar()
        dia = DiaItinerario.objects.get(tour=self.tour, numero_dia=2)
        primero = DiaItinerario.objects.get(tour=self.tour, numero_dia=1)
        self.guardar(**{
            "dias-TOTAL_FORMS": "2", "dias-INITIAL_FORMS": "2",
            "dias-0-id": str(primero.pk), "dias-0-numero_dia": "1", "dias-0-titulo_dia": "Refugio", "dias-0-descripcion_detallada": "Subida.",
            "dias-1-id": str(dia.pk), "dias-1-numero_dia": "2", "dias-1-titulo_dia": "Cumbre", "dias-1-descripcion_detallada": "Ascenso.",
            "dias-1-DELETE": "on",
            "galeria-TOTAL_FORMS": "0", "galeria-INITIAL_FORMS": "0",
        })
        self.assertEqual(list(DiaItinerario.objects.filter(tour=self.tour).values_list("numero_dia", flat=True)), [1])

    def test_foto_de_galeria_sin_descripcion_no_se_guarda(self):
        response = self.guardar(**formsets(fotos=[(foto(), "")]))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(FotoTour.objects.exists())

    def test_guardar_como_borrador_sin_precio(self):
        datos = {"price_usd": "", "precio_anterior": ""}
        response = self.client.post(reverse("tour_update", args=[self.tour.pk]), {
            "title": self.tour.title, "destination": self.andes.pk, "duration_days": 2,
            "description": self.tour.description, "foto_alt": "", **datos, **formsets(),
        })
        self.assertRedirects(response, reverse("tour_list"))
        self.tour.refresh_from_db()
        self.assertFalse(self.tour.publicado)
        self.assertContains(self.client.get(reverse("tour_list")), "Borrador")

    def test_publicar_sin_precio_muestra_el_error(self):
        response = self.guardar(price_usd="", precio_anterior="")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Pon el precio para publicar el tour")
