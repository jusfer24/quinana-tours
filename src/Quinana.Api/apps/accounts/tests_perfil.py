"""Pruebas del perfil de preferencias del viajero (registro, consulta y edición).

Ejecutar con:  python manage.py test accounts
"""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from tours.models import INTERESES_HUBSPOT, Categoria, Destination, PerfilViajero, Tour

PASSWORD = "Quinana-2026!"


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.destino = Destination.objects.create(name="Galápagos perfil")
        cls.otro_destino = Destination.objects.create(name="Andes perfil")
        cls.categorias = {
            slug: Categoria.objects.get_or_create(slug=slug, defaults={"nombre": nombre})[0]
            for slug, nombre in INTERESES_HUBSPOT.items()
        }

    def csrf(self):
        return self.client.get(reverse("api_csrf")).data["csrfToken"]

    def registrar(self, payload):
        return self.client.post(
            reverse("api_register"), payload, content_type="application/json",
            HTTP_X_CSRFTOKEN=self.csrf(),
        )


class RegistroConPreferenciasTests(Base):
    def test_registro_sin_preferencias_sigue_funcionando(self):
        resp = self.registrar({"full_name": "John Smith", "email": "john@example.com", "password": PASSWORD})
        self.assertEqual(resp.status_code, 201)
        usuario = get_user_model().objects.get(email="john@example.com")
        self.assertFalse(PerfilViajero.objects.filter(usuario=usuario).exists())

    def test_registro_guarda_las_preferencias(self):
        resp = self.registrar({
            "full_name": "Ana Pérez", "email": "ana@example.com", "password": PASSWORD,
            "preferencias": {
                "destino_preferido": "Galápagos perfil",
                "intereses": ["crucero", "lujo"],
                "frecuencia_viaje": "varias_veces_al_ano",
                "canal_preferido": "whatsapp",
            },
        })
        self.assertEqual(resp.status_code, 201)
        perfil = PerfilViajero.objects.get(usuario__email="ana@example.com")
        self.assertEqual(perfil.destino_preferido, self.destino)
        self.assertEqual(sorted(perfil.intereses.values_list("slug", flat=True)), ["crucero", "lujo"])
        self.assertEqual(perfil.frecuencia_viaje, "varias_veces_al_ano")
        self.assertEqual(perfil.canal_preferido, "whatsapp")

    def test_preferencias_parciales(self):
        resp = self.registrar({
            "full_name": "Lia Ruiz", "email": "lia@example.com", "password": PASSWORD,
            "preferencias": {"intereses": ["playa"]},
        })
        self.assertEqual(resp.status_code, 201)
        perfil = PerfilViajero.objects.get(usuario__email="lia@example.com")
        self.assertEqual(list(perfil.intereses.values_list("slug", flat=True)), ["playa"])
        self.assertEqual(perfil.frecuencia_viaje, "")
        self.assertIsNone(perfil.destino_preferido)

    def test_interes_desconocido_es_error_y_no_crea_la_cuenta(self):
        resp = self.registrar({
            "full_name": "Bot", "email": "bot@example.com", "password": PASSWORD,
            "preferencias": {"intereses": ["esqui"]},
        })
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(get_user_model().objects.filter(email="bot@example.com").exists())

    def test_frecuencia_invalida_es_error(self):
        resp = self.registrar({
            "full_name": "Bot", "email": "bot2@example.com", "password": PASSWORD,
            "preferencias": {"frecuencia_viaje": "cada_decada"},
        })
        self.assertEqual(resp.status_code, 400)


class EndpointPerfilTests(Base):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user(
            username="viajero@example.com", email="viajero@example.com", password=PASSWORD,
            first_name="Viajero Uno",
        )
        self.client.login(username="viajero@example.com", password=PASSWORD)

    def patch_perfil(self, payload):
        return self.client.patch(
            reverse("api_perfil"), payload, content_type="application/json",
            HTTP_X_CSRFTOKEN=self.csrf(),
        )

    def test_sin_sesion_no_se_puede_ver(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("api_perfil")).status_code, 403)

    def test_perfil_vacio_devuelve_null(self):
        self.assertIsNone(self.client.get(reverse("api_perfil")).data["perfil"])

    def test_patch_crea_el_perfil(self):
        resp = self.patch_perfil({"intereses": ["aventura"], "frecuencia_viaje": "mensual"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["perfil"]["intereses"], ["aventura"])
        self.assertEqual(resp.data["perfil"]["frecuencia_viaje"], "mensual")

    def test_patch_parcial_no_borra_lo_anterior(self):
        self.patch_perfil({"intereses": ["aventura"], "canal_preferido": "email"})
        self.patch_perfil({"frecuencia_viaje": "ocasional"})
        perfil = PerfilViajero.objects.get(usuario=self.usuario)
        self.assertEqual(list(perfil.intereses.values_list("slug", flat=True)), ["aventura"])
        self.assertEqual(perfil.canal_preferido, "email")
        self.assertEqual(perfil.frecuencia_viaje, "ocasional")

    def test_me_incluye_el_perfil(self):
        self.patch_perfil({"intereses": ["lujo"]})
        data = self.client.get(reverse("api_me")).data
        self.assertEqual(data["user"]["email"], "viajero@example.com")
        self.assertEqual(data["perfil"]["intereses"], ["lujo"])

    def test_cada_viajero_solo_ve_su_perfil(self):
        otro = get_user_model().objects.create_user(
            username="otro@example.com", email="otro@example.com", password=PASSWORD,
        )
        PerfilViajero.objects.create(usuario=otro, frecuencia_viaje="mensual")
        self.assertIsNone(self.client.get(reverse("api_perfil")).data["perfil"])


class RecomendacionesTests(Base):
    def crear_tour(self, title, destino, etiquetas):
        tour = Tour.objects.create(
            title=title, destination=destino, duration_days=4,
            description="Descripción de prueba del tour.", price_usd=Decimal("900.00"),
        )
        tour.categorias.set([self.categorias[slug] for slug in etiquetas])
        return tour

    def test_sin_intereses_no_recomienda(self):
        usuario = get_user_model().objects.create_user(username="a@a.com", password=PASSWORD)
        perfil = PerfilViajero.objects.create(usuario=usuario)
        self.assertEqual(list(perfil.tours_recomendados()), [])

    def test_ordena_por_cantidad_de_coincidencias(self):
        self.crear_tour("Solo playa", self.destino, ["playa"])
        mejor = self.crear_tour("Playa y lujo", self.destino, ["playa", "lujo"])
        self.crear_tour("Nada que ver", self.destino, ["cultural"])
        usuario = get_user_model().objects.create_user(username="b@b.com", password=PASSWORD)
        perfil = PerfilViajero.objects.create(usuario=usuario)
        perfil.intereses.set([self.categorias["playa"], self.categorias["lujo"]])
        recomendados = list(perfil.tours_recomendados())
        self.assertEqual(recomendados[0], mejor)
        self.assertEqual(len(recomendados), 2)

    def test_prioriza_el_destino_preferido_cuando_hay_coincidencias(self):
        # Primero los del destino preferido; después, para completar, los de otros destinos
        # con los mismos intereses (así se llega a las 3 recomendaciones del sitio).
        otro = self.crear_tour("Aventura en Andes", self.otro_destino, ["aventura"])
        esperado = self.crear_tour("Aventura en Galápagos", self.destino, ["aventura"])
        usuario = get_user_model().objects.create_user(username="c@c.com", password=PASSWORD)
        perfil = PerfilViajero.objects.create(usuario=usuario, destino_preferido=self.destino)
        perfil.intereses.set([self.categorias["aventura"]])
        self.assertEqual(list(perfil.tours_recomendados()), [esperado, otro])

    def test_tiene_preferencias(self):
        usuario = get_user_model().objects.create_user(username="d@d.com", password=PASSWORD)
        perfil = PerfilViajero.objects.create(usuario=usuario)
        self.assertFalse(perfil.tiene_preferencias)
        perfil.intereses.set([self.categorias["playa"]])
        self.assertTrue(perfil.tiene_preferencias)
