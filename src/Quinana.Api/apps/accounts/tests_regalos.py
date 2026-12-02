"""Regalos del viajero: los ve en /api/auth/me/ y los marca como leídos."""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from tours.models import Destination, Regalo, RegaloEntregado, Tour

PASSWORD = "Quinana-2026!"


class RegalosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.ana = User.objects.create_user(username="ana@example.com", email="ana@example.com", password=PASSWORD)
        cls.luis = User.objects.create_user(username="luis@example.com", email="luis@example.com", password=PASSWORD)
        destino = Destination.objects.get(name="Andes")
        cls.tour = Tour.objects.create(title="Quilotoa", destination=destino, duration_days=1, description="Un tour.", price_usd=Decimal("55"))
        cls.borrador = Tour.objects.create(title="Borrador", destination=destino, duration_days=1, description="Un tour.", price_usd=Decimal("55"), publicado=False)
        hoy = timezone.localdate()
        cls.vigente = Regalo.objects.create(titulo="10% en Quilotoa", mensaje="Por ser de los primeros.", descuento_pct=10, tour=cls.tour, vence=hoy)
        cls.vencido = Regalo.objects.create(titulo="Vencido", mensaje="Ya no.", vence=hoy - timedelta(days=1))
        cls.con_borrador = Regalo.objects.create(titulo="Sin tour visible", mensaje="Tour en borrador.", tour=cls.borrador)
        for regalo in (cls.vigente, cls.vencido, cls.con_borrador):
            RegaloEntregado.objects.create(regalo=regalo, usuario=cls.ana)
        RegaloEntregado.objects.create(regalo=Regalo.objects.create(titulo="De Luis", mensaje="Solo Luis."), usuario=cls.luis)

    def setUp(self):
        self.client = APIClient()
        self.client.force_login(self.ana)

    def regalos(self):
        return self.client.get("/api/auth/me/").json()["regalos"]

    def test_solo_ve_sus_regalos_vigentes(self):
        titulos = [r["titulo"] for r in self.regalos()]
        self.assertCountEqual(titulos, ["10% en Quilotoa", "Sin tour visible"])

    def test_datos_del_regalo(self):
        regalo = next(r for r in self.regalos() if r["titulo"] == "10% en Quilotoa")
        self.assertEqual(regalo["descuento"], 10)
        self.assertEqual(regalo["tour"], self.tour.pk)
        self.assertEqual(regalo["tour_titulo"], "Quilotoa")
        self.assertFalse(regalo["leido"])
        # Un tour en borrador no se ofrece.
        self.assertIsNone(next(r for r in self.regalos() if r["titulo"] == "Sin tour visible")["tour"])

    def test_marcar_leidos(self):
        uno = self.regalos()[0]["id"]
        respuesta = self.client.post("/api/auth/regalos/leidos/", {"ids": [uno]}, format="json")
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual({r["id"]: r["leido"] for r in respuesta.json()["regalos"]}[uno], True)
        self.assertEqual(sum(not r["leido"] for r in respuesta.json()["regalos"]), 1)
        # Sin ids: todos.
        self.client.post("/api/auth/regalos/leidos/", {}, format="json")
        self.assertTrue(all(r["leido"] for r in self.regalos()))

    def test_no_puede_marcar_regalos_de_otro(self):
        de_luis = RegaloEntregado.objects.get(usuario=self.luis)
        self.client.post("/api/auth/regalos/leidos/", {"ids": [de_luis.pk]}, format="json")
        de_luis.refresh_from_db()
        self.assertIsNone(de_luis.leido)

    def test_exige_sesion_y_csrf(self):
        self.assertEqual(APIClient().post("/api/auth/regalos/leidos/", {}, format="json").status_code, 403)
        con_csrf = APIClient(enforce_csrf_checks=True)
        con_csrf.force_login(self.ana)
        self.assertEqual(con_csrf.post("/api/auth/regalos/leidos/", {}, format="json").status_code, 403)
