"""Equipo del CRM: lista, alta, edición, roles con sus permisos y protecciones."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from . import roles

PASSWORD = "Quinana-2026!"
User = get_user_model()


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.jefa = User.objects.create_superuser("jefa", "jefa@quinana.test", PASSWORD, first_name="Jefa")
        cls.admin = User.objects.create_user("admin2", "admin2@quinana.test", PASSWORD, first_name="Ada", is_staff=True)
        roles.asignar_rol(cls.admin, "administracion")
        cls.vendedor = User.objects.create_user("vende", "vende@quinana.test", PASSWORD, first_name="Vero", is_staff=True)
        roles.asignar_rol(cls.vendedor, "ventas")
        cls.viajero = User.objects.create_user("viajero@example.com", "viajero@example.com", PASSWORD)

    def nueva(self, **extra):
        datos = {
            "first_name": "Carla", "last_name": "Ríos", "email": "carla@quinana.test", "username": "carla",
            "password1": "Otra-Clave-2026!", "password2": "Otra-Clave-2026!", "rol": "catalogo", **extra,
        }
        return self.client.post(reverse("equipo_create"), datos)


class EquipoTests(Base):
    def test_la_lista_es_solo_del_equipo(self):
        self.assertEqual(self.client.get(reverse("equipo_list")).status_code, 302)
        self.client.force_login(self.viajero)
        self.assertEqual(self.client.get(reverse("equipo_list")).status_code, 403)
        self.client.force_login(self.vendedor)
        respuesta = self.client.get(reverse("equipo_list"))
        self.assertCountEqual(respuesta.context["personas"], [self.jefa, self.admin, self.vendedor])
        self.assertNotContains(respuesta, "Agregar persona")  # ventas no administra el equipo

    def test_administracion_agrega_una_persona_con_su_rol(self):
        self.client.force_login(self.admin)
        self.assertRedirects(self.nueva(), reverse("equipo_list"))
        carla = User.objects.get(username="carla")
        self.assertTrue(carla.is_staff)
        self.assertTrue(carla.check_password("Otra-Clave-2026!"))
        self.assertEqual(roles.rol_de(carla), "catalogo")
        self.assertTrue(carla.has_perm("tours.change_tour"))
        self.assertFalse(carla.has_perm("tours.change_leadcotizacion"))
        # Ya puede entrar al panel.
        respuesta = self.client.post(reverse("api_staff_login"), {"username": "carla", "password": "Otra-Clave-2026!"}, content_type="application/json")
        self.assertEqual(respuesta.status_code, 200)

    def test_valida_contrasena_y_correo_repetido(self):
        self.client.force_login(self.admin)
        respuesta = self.nueva(password2="distinta-2026!")
        self.assertIn("password2", respuesta.context["form"].errors)
        respuesta = self.nueva(password1="123", password2="123")
        self.assertIn("password1", respuesta.context["form"].errors)
        respuesta = self.nueva(email="VENDE@quinana.test")
        self.assertIn("email", respuesta.context["form"].errors)
        self.assertFalse(User.objects.filter(username="carla").exists())

    def test_ventas_no_puede_agregar_ni_editar(self):
        self.client.force_login(self.vendedor)
        self.assertEqual(self.client.get(reverse("equipo_create")).status_code, 403)
        self.assertEqual(self.client.get(reverse("equipo_update", args=[self.admin.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("equipo_contrasena", args=[self.admin.pk])).status_code, 403)

    def test_cambiar_rol_y_quitar_acceso(self):
        self.client.force_login(self.admin)
        datos = {"first_name": "Vero", "last_name": "", "email": "vende@quinana.test", "username": "vende", "rol": ""}
        self.client.post(reverse("equipo_update", args=[self.vendedor.pk]), datos)
        self.vendedor.refresh_from_db()
        self.assertEqual(roles.rol_de(self.vendedor), roles.SOLO_CONSULTA)
        self.assertFalse(self.vendedor.is_active)  # casilla «Puede entrar» sin marcar
        self.assertFalse(User.objects.get(pk=self.vendedor.pk).has_perm("tours.add_regalo"))

    def test_nadie_se_quita_su_acceso_ni_su_rol(self):
        self.client.force_login(self.admin)
        datos = {"first_name": "Ada", "last_name": "", "email": "admin2@quinana.test", "username": "admin2", "rol": "ventas"}
        self.client.post(reverse("equipo_update", args=[self.admin.pk]), datos)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.assertEqual(roles.rol_de(self.admin), "administracion")

    def test_un_superusuario_solo_lo_edita_otro(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("equipo_update", args=[self.jefa.pk])).status_code, 403)
        self.client.force_login(self.jefa)
        self.assertEqual(self.client.get(reverse("equipo_update", args=[self.admin.pk])).status_code, 200)

    def test_los_viajeros_no_se_editan_desde_equipo(self):
        self.client.force_login(self.jefa)
        self.assertEqual(self.client.get(reverse("equipo_update", args=[self.viajero.pk])).status_code, 404)

    def test_cambiar_contrasena(self):
        self.client.force_login(self.admin)
        datos = {"password1": "Nueva-Clave-2026!", "password2": "Nueva-Clave-2026!"}
        self.assertRedirects(self.client.post(reverse("equipo_contrasena", args=[self.vendedor.pk]), datos), reverse("equipo_list"))
        self.vendedor.refresh_from_db()
        self.assertTrue(self.vendedor.check_password("Nueva-Clave-2026!"))
        # La propia: la sesión sigue abierta.
        self.client.post(reverse("equipo_contrasena", args=[self.admin.pk]), datos)
        self.assertEqual(self.client.get(reverse("equipo_list")).status_code, 200)


class RolesTests(Base):
    def test_cada_rol_tiene_los_permisos_de_sus_pantallas(self):
        roles.asegurar_roles()
        ventas = User.objects.get(pk=self.vendedor.pk)
        self.assertTrue(ventas.has_perms(roles.VENTAS))
        self.assertFalse(ventas.has_perm("tours.add_tour"))
        admin = User.objects.get(pk=self.admin.pk)
        self.assertTrue(admin.has_perms(roles.VENTAS + roles.CATALOGO + roles.EQUIPO))

    def test_un_solo_rol_a_la_vez(self):
        roles.asignar_rol(self.vendedor, "catalogo")
        self.assertEqual(list(self.vendedor.groups.values_list("name", flat=True)), ["Catálogo"])
