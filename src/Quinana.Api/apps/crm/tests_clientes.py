"""Clientes y Regalos del CRM: listas, ficha del cliente, envío de regalos y permisos."""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from tours.models import Categoria, Destination, Favorito, LeadCotizacion, PerfilViajero, Regalo, RegaloEntregado, Tour

PASSWORD = "Quinana-2026!"


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_superuser("jefa", "jefa@quinana.test", PASSWORD)
        cls.vendedor = User.objects.create_user("vendedor", "vendedor@quinana.test", PASSWORD, is_staff=True)
        cls.ana = User.objects.create_user("ana@example.com", "ana@example.com", PASSWORD, first_name="Ana Pérez")
        cls.luis = User.objects.create_user("luis@example.com", "luis@example.com", PASSWORD, first_name="Luis Mora")
        cls.inactivo = User.objects.create_user("baja@example.com", "baja@example.com", PASSWORD, is_active=False)
        cls.galapagos, _ = Destination.objects.get_or_create(name="Galápagos")
        cls.playa, _ = Categoria.objects.get_or_create(slug="playa", defaults={"nombre": "Playa"})
        cls.tour = Tour.objects.create(title="Isla Bonita", destination=cls.galapagos, duration_days=4, description="Islas.", price_usd=Decimal("900"))
        cls.tour.categorias.set([cls.playa])
        perfil = PerfilViajero.objects.create(usuario=cls.ana, destino_preferido=cls.galapagos, frecuencia_viaje="mensual")
        perfil.intereses.set([cls.playa])
        Favorito.objects.create(usuario=cls.ana, tour=cls.tour)

    def entrar(self, user=None):
        self.client.force_login(user or self.admin)


class ClientesTests(Base):
    def test_solo_el_equipo_ve_los_clientes(self):
        self.assertEqual(self.client.get(reverse("cliente_list")).status_code, 302)
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get(reverse("cliente_list")).status_code, 403)

    def test_lista_solo_viajeros_activos(self):
        self.entrar(self.vendedor)
        clientes = list(self.client.get(reverse("cliente_list")).context["clientes"])
        self.assertCountEqual(clientes, [self.ana, self.luis])

    def test_filtros(self):
        self.entrar()
        url = reverse("cliente_list")
        self.assertEqual(list(self.client.get(url, {"q": "luis"}).context["clientes"]), [self.luis])
        self.assertEqual(list(self.client.get(url, {"interes": self.playa.pk}).context["clientes"]), [self.ana])
        self.assertEqual(list(self.client.get(url, {"preferencias": "sin"}).context["clientes"]), [self.luis])
        self.assertEqual(list(self.client.get(url, {"orden": "-favoritos"}).context["clientes"])[0], self.ana)

    def test_ficha_con_preferencias_favoritos_y_cotizaciones(self):
        LeadCotizacion.objects.create(
            nombre_cliente="Ana", email_cliente="ANA@example.com", tour=self.tour, numero_pasajeros=2,
            fecha_estimada=timezone.localdate() + timedelta(days=30),
        )
        self.entrar(self.vendedor)
        respuesta = self.client.get(reverse("cliente_detail", args=[self.ana.pk]))
        self.assertContains(respuesta, "Ana Pérez")
        self.assertContains(respuesta, "Mensual")
        self.assertEqual(respuesta.context["favoritos"], [self.tour])
        self.assertEqual(len(respuesta.context["cotizaciones"]), 1)  # por su correo, sin importar mayúsculas

    def test_el_equipo_no_es_cliente(self):
        self.entrar()
        self.assertEqual(self.client.get(reverse("cliente_detail", args=[self.vendedor.pk])).status_code, 404)


class RegalosTests(Base):
    def datos(self, **extra):
        return {"titulo": "10% de temporada", "mensaje": "Para tu próximo viaje.", "descuento_pct": "10", "tour": "", "vence": "", **extra}

    def test_enviar_a_clientes_elegidos(self):
        self.entrar()
        respuesta = self.client.post(reverse("regalo_create"), self.datos(para="elegidos", destinatarios=[self.ana.pk]))
        regalo = Regalo.objects.get()
        self.assertRedirects(respuesta, reverse("regalo_detail", args=[regalo.pk]))
        self.assertEqual(list(regalo.entregas.values_list("usuario", flat=True)), [self.ana.pk])
        self.assertEqual(regalo.creado_por, self.admin)

    def test_enviar_a_todos_los_clientes_activos(self):
        self.entrar()
        self.client.post(reverse("regalo_create"), self.datos(para="todos"))
        self.assertCountEqual(
            Regalo.objects.get().entregas.values_list("usuario", flat=True), [self.ana.pk, self.luis.pk]
        )

    def test_elegidos_sin_clientes_es_error(self):
        self.entrar()
        respuesta = self.client.post(reverse("regalo_create"), self.datos(para="elegidos"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Regalo.objects.exists())
        self.assertIn("destinatarios", respuesta.context["form"].errors)

    def test_no_se_regala_al_equipo_ni_con_fecha_pasada(self):
        self.entrar()
        respuesta = self.client.post(reverse("regalo_create"), self.datos(
            para="elegidos", destinatarios=[self.vendedor.pk], vence=(timezone.localdate() - timedelta(days=1)).isoformat(),
        ))
        self.assertEqual(set(respuesta.context["form"].errors), {"destinatarios", "vence"})
        self.assertFalse(Regalo.objects.exists())

    def test_llega_con_clientes_elegidos(self):
        self.entrar()
        form = self.client.get(reverse("regalo_create"), {"c": [self.ana.pk, self.luis.pk]}).context["form"]
        self.assertCountEqual(form.initial["destinatarios"], [self.ana, self.luis])
        form = self.client.get(reverse("regalo_create"), {"para": str(self.ana.pk)}).context["form"]
        self.assertEqual(form.initial["destinatarios"], [self.ana])
        self.assertEqual(self.client.get(reverse("regalo_create"), {"todos": "1"}).context["form"].initial["para"], "todos")

    def test_el_cliente_lo_ve_en_el_sitio(self):
        self.entrar()
        self.client.post(reverse("regalo_create"), self.datos(para="elegidos", destinatarios=[self.luis.pk]))
        self.client.force_login(self.luis)
        regalos = self.client.get("/api/auth/me/").json()["regalos"]
        self.assertEqual([r["titulo"] for r in regalos], ["10% de temporada"])
        self.assertEqual(regalos[0]["descuento"], 10)

    def test_detalle_cuenta_leidos_y_usados(self):
        regalo = Regalo.objects.create(titulo="Traslado", mensaje="Gratis.")
        RegaloEntregado.objects.create(regalo=regalo, usuario=self.ana, leido=timezone.now())
        RegaloEntregado.objects.create(regalo=regalo, usuario=self.luis)
        LeadCotizacion.objects.create(
            nombre_cliente="Ana", email_cliente="ana@example.com", tour=self.tour, numero_pasajeros=2,
            fecha_estimada=timezone.localdate() + timedelta(days=30), usuario=self.ana, regalo=regalo,
        )
        self.entrar(self.vendedor)
        respuesta = self.client.get(reverse("regalo_detail", args=[regalo.pk]))
        self.assertEqual((respuesta.context["n_leidos"], respuesta.context["n_usados"]), (1, 1))
        lista = self.client.get(reverse("regalo_list")).context["regalos"][0]
        self.assertEqual((lista.n_entregas, lista.n_leidos, lista.n_usados), (2, 1, 1))

    def test_retirar_lo_quita_de_los_clientes(self):
        regalo = Regalo.objects.create(titulo="Traslado", mensaje="Gratis.")
        RegaloEntregado.objects.create(regalo=regalo, usuario=self.ana)
        self.entrar()
        self.client.post(reverse("regalo_delete", args=[regalo.pk]))
        self.assertFalse(RegaloEntregado.objects.exists())

    def test_crear_y_retirar_piden_permiso(self):
        regalo = Regalo.objects.create(titulo="Traslado", mensaje="Gratis.")
        self.entrar(self.vendedor)
        self.assertEqual(self.client.get(reverse("regalo_list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("regalo_create")).status_code, 403)
        self.assertEqual(self.client.post(reverse("regalo_delete", args=[regalo.pk])).status_code, 403)
        self.vendedor.user_permissions.add(Permission.objects.get(codename="add_regalo"))
        self.assertEqual(self.client.get(reverse("regalo_create")).status_code, 200)
