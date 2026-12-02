"""Favoritos y recomendaciones del viajero con sesión (/api/auth/favoritos/ y /api/auth/me/)."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from tours.models import Categoria, Destination, PerfilViajero, Tour

PASSWORD = "Quinana-2026!"


class FavoritosYRecomendacionesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.galapagos = Destination.objects.get(name="Galápagos")
        cls.andes = Destination.objects.get(name="Andes")
        cls.aventura = Categoria.objects.get(slug="aventura")
        cls.playa = Categoria.objects.get(slug="playa")

        def tour(titulo, destino, categorias, **datos):
            t = Tour.objects.create(title=titulo, destination=destino, duration_days=2, description="Un tour de prueba.", price_usd=Decimal("100"), **datos)
            t.categorias.set(categorias)
            return t

        cls.isla_aventura_playa = tour("Islas: aventura y playa", cls.galapagos, [cls.aventura, cls.playa])
        cls.isla_playa = tour("Islas: playa", cls.galapagos, [cls.playa])
        cls.andes_aventura = tour("Andes: aventura", cls.andes, [cls.aventura])
        cls.andes_otro = tour("Andes: otro", cls.andes, [])
        cls.borrador = tour("Borrador de aventura", cls.galapagos, [cls.aventura, cls.playa], publicado=False)
        cls.usuario = get_user_model().objects.create_user(username="ana@example.com", email="ana@example.com", password=PASSWORD, first_name="Ana Pérez")

    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=False)
        self.client.force_login(self.usuario)

    def perfil(self, intereses=(), destino=None):
        perfil = PerfilViajero.objects.create(usuario=self.usuario, destino_preferido=destino)
        perfil.intereses.set(intereses)
        return perfil

    def test_me_sin_sesion(self):
        self.client.logout()
        self.assertEqual(self.client.get("/api/auth/me/").json(), {"user": None})

    def test_me_trae_nombre_favoritos_y_recomendados(self):
        self.perfil([self.aventura, self.playa], self.galapagos)
        datos = self.client.get("/api/auth/me/").json()
        self.assertEqual(datos["user"]["full_name"], "Ana Pérez")
        self.assertEqual(datos["favoritos"], [])
        # Más intereses en común primero; nunca un borrador; como mucho 3.
        self.assertEqual(datos["recomendados"], [self.isla_aventura_playa.pk, self.isla_playa.pk, self.andes_aventura.pk])

    def test_sin_preferencias_no_hay_recomendaciones(self):
        self.assertEqual(self.client.get("/api/auth/me/").json()["recomendados"], [])

    def test_el_primer_me_gusta_ya_trae_recomendaciones(self):
        # Sin preferencias: cuentan los tipos de viaje y el destino de lo que guardó.
        respuesta = self.client.post("/api/auth/favoritos/", {"tour": self.isla_aventura_playa.pk}, format="json")
        self.assertEqual(respuesta.json()["recomendados"], [self.isla_playa.pk, self.andes_aventura.pk])

    def test_los_favoritos_suman_intereses_a_las_preferencias(self):
        self.perfil([self.playa])
        self.assertNotIn(self.andes_aventura.pk, self.client.get("/api/auth/me/").json()["recomendados"])
        self.client.post("/api/auth/favoritos/", {"tour": self.isla_aventura_playa.pk}, format="json")
        self.assertIn(self.andes_aventura.pk, self.client.get("/api/auth/me/").json()["recomendados"])

    def test_solo_destino_completa_con_sus_tours(self):
        self.perfil([], self.andes)
        self.assertEqual(sorted(self.client.get("/api/auth/me/").json()["recomendados"]), sorted([self.andes_aventura.pk, self.andes_otro.pk]))

    def test_guardar_y_quitar_favorito(self):
        self.perfil([self.aventura, self.playa], self.galapagos)
        respuesta = self.client.post("/api/auth/favoritos/", {"tour": self.isla_aventura_playa.pk}, format="json")
        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(respuesta.json()["favoritos"], [self.isla_aventura_playa.pk])
        # Lo que ya está en favoritos no se recomienda.
        self.assertNotIn(self.isla_aventura_playa.pk, respuesta.json()["recomendados"])
        # Guardarlo otra vez no lo duplica.
        self.assertEqual(self.client.post("/api/auth/favoritos/", {"tour": self.isla_aventura_playa.pk}, format="json").status_code, 200)
        respuesta = self.client.delete(f"/api/auth/favoritos/{self.isla_aventura_playa.pk}/")
        self.assertEqual(respuesta.json()["favoritos"], [])

    def test_no_se_guarda_un_borrador_ni_un_tour_inexistente(self):
        self.assertEqual(self.client.post("/api/auth/favoritos/", {"tour": self.borrador.pk}, format="json").status_code, 400)
        self.assertEqual(self.client.post("/api/auth/favoritos/", {"tour": 99999}, format="json").status_code, 400)

    def test_favoritos_exige_sesion_y_csrf(self):
        anonimo = APIClient()
        self.assertEqual(anonimo.get("/api/auth/favoritos/").status_code, 403)
        con_csrf = APIClient(enforce_csrf_checks=True)
        con_csrf.force_login(self.usuario)
        self.assertEqual(con_csrf.post("/api/auth/favoritos/", {"tour": self.isla_playa.pk}, format="json").status_code, 403)
