"""Cotización pedida con la cuenta del sitio: queda ligada al viajero y al regalo que aplicó."""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from tours.models import Destination, LeadCotizacion, Regalo, RegaloEntregado, Tour


class CotizarConCuentaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        andes, _ = Destination.objects.get_or_create(name="Andes")
        cls.tour = Tour.objects.create(title="Quilotoa", destination=andes, duration_days=1, description="Laguna.", price_usd=Decimal("55"))
        User = get_user_model()
        cls.ana = User.objects.create_user(username="ana@example.com", email="ana@example.com", password="Quinana-2026!")
        cls.luis = User.objects.create_user(username="luis@example.com", email="luis@example.com", password="Quinana-2026!")
        cls.regalo = Regalo.objects.create(titulo="10% de temporada", mensaje="Para ti.", descuento_pct=10)
        cls.entrega = RegaloEntregado.objects.create(regalo=cls.regalo, usuario=cls.ana)
        vencido = Regalo.objects.create(titulo="Vencido", mensaje="Ya no.", vence=timezone.localdate() - timedelta(days=1))
        cls.entrega_vencida = RegaloEntregado.objects.create(regalo=vencido, usuario=cls.ana)
        cls.entrega_de_luis = RegaloEntregado.objects.create(regalo=Regalo.objects.create(titulo="De Luis", mensaje="."), usuario=cls.luis)

    def setUp(self):
        cache.clear()

    def post(self, **extra):
        datos = {
            "nombre": "Ana Pérez", "email": "ana@example.com", "tour": self.tour.pk, "pasajeros": 2,
            "fecha": (timezone.localdate() + timedelta(days=30)).isoformat(), **extra,
        }
        return self.client.post(reverse("api_cotizaciones"), datos, content_type="application/json")

    def test_sin_sesion_no_se_liga_a_ninguna_cuenta(self):
        self.assertEqual(self.post().status_code, 201)
        lead = LeadCotizacion.objects.get()
        self.assertIsNone(lead.usuario)
        self.assertIsNone(lead.regalo)

    def test_con_sesion_se_liga_a_la_cuenta_y_al_regalo(self):
        self.client.force_login(self.ana)
        self.assertEqual(self.post(regalo=self.entrega.pk).status_code, 201)
        lead = LeadCotizacion.objects.get()
        self.assertEqual(lead.usuario, self.ana)
        self.assertEqual(lead.regalo, self.regalo)

    def test_el_regalo_usado_sale_de_sus_notificaciones_y_no_se_repite(self):
        self.client.force_login(self.ana)
        self.post(regalo=self.entrega.pk)
        self.entrega.refresh_from_db()
        self.assertIsNotNone(self.entrega.usado)
        self.assertEqual(self.entrega.cotizacion, LeadCotizacion.objects.get())
        titulos = [r["titulo"] for r in self.client.get("/api/auth/me/").json()["regalos"]]
        self.assertNotIn("10% de temporada", titulos)
        self.assertEqual(self.post(regalo=self.entrega.pk).status_code, 400)

    def test_no_aplica_regalos_vencidos_ajenos_ni_sin_sesion(self):
        self.client.force_login(self.ana)
        for entrega in (self.entrega_vencida, self.entrega_de_luis):
            respuesta = self.post(regalo=entrega.pk)
            self.assertEqual(respuesta.status_code, 400)
            self.assertIn("regalo", respuesta.json())
        self.client.logout()
        self.assertEqual(self.post(regalo=self.entrega.pk).status_code, 400)
        self.assertFalse(LeadCotizacion.objects.exists())

    def test_el_crm_muestra_el_regalo_aplicado(self):
        self.client.force_login(self.ana)
        self.post(regalo=self.entrega.pk)
        staff = get_user_model().objects.create_user(username="staff", password="x", is_staff=True)
        self.client.force_login(staff)
        respuesta = self.client.get(reverse("lead_detail", args=[LeadCotizacion.objects.get().pk]))
        self.assertContains(respuesta, "Beneficio aplicado:")
        self.assertContains(respuesta, "10% de temporada")


class DescuentoDeBienvenidaTests(CotizarConCuentaTests):
    """El 10% de temporada se aplica solo en la primera cotización de un viajero con cuenta."""

    def test_me_avisa_la_bienvenida_hasta_que_cotiza(self):
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get("/api/auth/me/").json()["bienvenida"], 10)
        self.post()
        self.assertIsNone(self.client.get("/api/auth/me/").json()["bienvenida"])

    def test_solo_la_primera_cotizacion_lleva_la_bienvenida(self):
        self.client.force_login(self.ana)
        self.post()
        self.post()
        self.assertEqual(
            list(LeadCotizacion.objects.order_by("pk").values_list("descuento_bienvenida", flat=True)), [10, None]
        )

    def test_se_suma_al_regalo_aplicado(self):
        self.client.force_login(self.ana)
        self.post(regalo=self.entrega.pk)
        lead = LeadCotizacion.objects.get()
        self.assertEqual((lead.descuento_bienvenida, lead.regalo), (10, self.regalo))

    def test_sin_cuenta_no_hay_bienvenida(self):
        self.post()
        self.assertIsNone(LeadCotizacion.objects.get().descuento_bienvenida)

    def test_si_ya_cotizo_con_su_correo_sin_cuenta_no_hay_bienvenida(self):
        self.post()  # antes de crear la cuenta (mismo correo)
        self.client.force_login(self.ana)
        self.assertIsNone(self.client.get("/api/auth/me/").json()["bienvenida"])
        self.post()
        self.assertFalse(LeadCotizacion.objects.filter(descuento_bienvenida__isnull=False).exists())

    def test_el_crm_lo_muestra(self):
        self.client.force_login(self.ana)
        self.post()
        staff = get_user_model().objects.create_user(username="staff", password="x", is_staff=True)
        self.client.force_login(staff)
        respuesta = self.client.get(reverse("lead_detail", args=[LeadCotizacion.objects.get().pk]))
        self.assertContains(respuesta, "Beneficio de bienvenida:")
        self.assertContains(self.client.get(reverse("cliente_detail", args=[self.luis.pk])), "Beneficio de bienvenida pendiente (10%)")
        self.assertNotContains(self.client.get(reverse("cliente_detail", args=[self.ana.pk])), "Beneficio de bienvenida pendiente")

    def test_la_lista_de_beneficios_muestra_la_bienvenida_para_todos(self):
        self.client.force_login(self.ana)
        self.post()  # Ana usa su bienvenida; Luis la tiene pendiente.
        staff = get_user_model().objects.create_superuser(username="jefa", email="jefa@quinana.test", password="x")
        self.client.force_login(staff)
        respuesta = self.client.get(reverse("regalo_list"))
        self.assertContains(respuesta, "Beneficio de bienvenida")
        self.assertEqual(respuesta.context["bienvenida"], {"pct": 10, "pendientes": 1, "usados": 1})

