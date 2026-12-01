"""Pruebas del origen de las cotizaciones (omnicanalidad).

Ejecutar con:  python manage.py test crm.tests_origenes
"""

from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from tours.models import Destination, LeadCotizacion, Tour

from . import origenes


class NormalizarOrigenTests(TestCase):
    def test_traduce_utm_source_conocido(self):
        self.assertEqual(origenes.normalizar("instagram"), "Instagram")
        self.assertEqual(origenes.normalizar("IG"), "Instagram")
        self.assertEqual(origenes.normalizar("  FaceBook  "), "Facebook")
        self.assertEqual(origenes.normalizar("google"), "Buscador")
        self.assertEqual(origenes.normalizar("whatsapp"), "WhatsApp")

    def test_traduce_dominios_del_referrer(self):
        self.assertEqual(origenes.normalizar("instagram.com"), "Instagram")
        self.assertEqual(origenes.normalizar("l.facebook.com"), "Facebook")
        self.assertEqual(origenes.normalizar("google.es"), "Buscador")

    def test_sin_origen_es_sitio_web(self):
        for vacio in ["", "   ", None]:
            self.assertEqual(origenes.normalizar(vacio), "Sitio web")

    def test_fuente_desconocida_no_guarda_texto_del_cliente(self):
        """Nada que venga del navegador acaba tal cual en la gráfica del panel."""
        for sucio in ["<script>alert(1)</script>", "cualquier-cosa", "Instagram'; DROP TABLE"]:
            self.assertEqual(origenes.normalizar(sucio), "Sitio web")

    def test_todas_las_etiquetas_estan_en_las_opciones_del_equipo(self):
        """La API y el formulario del panel comparten vocabulario: una sola gráfica coherente."""
        for etiqueta in origenes.FUENTES.values():
            self.assertIn(etiqueta, origenes.ORIGENES)


class OrigenEnLaApiPublicaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        destino = Destination.objects.create(name="Destino origen")
        cls.tour = Tour.objects.create(
            title="Tour de prueba de origen", destination=destino, duration_days=3,
            description="Descripción de prueba.", price_usd=Decimal("500.00"),
        )

    def setUp(self):
        cache.clear()  # el throttle de cotizaciones usa la caché

    def solicitar(self, **extra):
        datos = {
            "nombre": "John Smith", "email": "john@example.com", "tour": self.tour.pk,
            "pasajeros": 2, "fecha": (timezone.localdate() + timedelta(days=20)).isoformat(),
        }
        datos.update(extra)
        return self.client.post(reverse("api_cotizaciones"), datos)

    def test_guarda_el_origen_traducido(self):
        self.assertEqual(self.solicitar(origen="instagram").status_code, 201)
        self.assertEqual(LeadCotizacion.objects.get().origen_lead, "Instagram")

    def test_sin_origen_sigue_siendo_sitio_web(self):
        self.assertEqual(self.solicitar().status_code, 201)
        self.assertEqual(LeadCotizacion.objects.get().origen_lead, "Sitio web")

    def test_origen_invalido_no_rompe_el_formulario(self):
        self.assertEqual(self.solicitar(origen="basura-inventada").status_code, 201)
        self.assertEqual(LeadCotizacion.objects.get().origen_lead, "Sitio web")

    def test_origen_demasiado_largo_es_error_de_validacion(self):
        self.assertEqual(self.solicitar(origen="x" * 200).status_code, 400)
        self.assertFalse(LeadCotizacion.objects.exists())
