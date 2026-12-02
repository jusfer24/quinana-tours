"""Filtros, orden y paginación de la lista de tours del CRM (/crm/catalogo/tours/)."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from .models import Categoria, Destination, Tour


class FiltrosDeToursTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.andes = Destination.objects.get(name="Andes")
        cls.galapagos = Destination.objects.get(name="Galápagos")
        cls.aventura = Categoria.objects.get(slug="aventura")
        crear = lambda **d: Tour.objects.create(**{"description": "Un tour de prueba.", "duration_days": 1, "destination": cls.andes, **d})
        cls.cotopaxi = crear(title="Cumbre Cotopaxi", price_usd=Decimal("355"), duration_days=2)
        cls.cotopaxi.categorias.add(cls.aventura)
        cls.islas = crear(title="Island Hopping", destination=cls.galapagos, price_usd=Decimal("1600"), duration_days=6, precio_anterior=Decimal("1800"))
        cls.borrador = crear(title="Tour Volcán Chimborazo", price_usd=None, publicado=False)
        for n in range(12):
            crear(title=f"Tour de relleno {n:02d}", price_usd=Decimal("50"))
        cls.editor = get_user_model().objects.create_user(username="editor", password="x", is_staff=True)
        cls.editor.user_permissions.add(*Permission.objects.filter(codename="change_tour"))

    def setUp(self):
        self.client.force_login(self.editor)

    def titulos(self, **filtros):
        response = self.client.get(reverse("tour_list"), filtros)
        return [t.title for t in response.context["tours"]], response

    def test_paginacion_de_12(self):
        titulos, response = self.titulos()
        self.assertEqual(len(titulos), 12)
        self.assertEqual(response.context["paginator"].count, 15)
        self.assertContains(response, "Siguiente →")

    def test_buscar_y_filtrar(self):
        self.assertEqual(self.titulos(q="cotopaxi")[0], ["Cumbre Cotopaxi"])
        self.assertEqual(self.titulos(destino=self.galapagos.pk)[0], ["Island Hopping"])
        self.assertEqual(self.titulos(categoria=self.aventura.pk)[0], ["Cumbre Cotopaxi"])
        self.assertEqual(self.titulos(estado="borradores")[0], ["Tour Volcán Chimborazo"])
        self.assertEqual(self.titulos(estado="sin-precio")[0], ["Tour Volcán Chimborazo"])
        self.assertEqual(self.titulos(estado="oferta")[0], ["Island Hopping"])
        self.assertEqual(self.titulos(duracion="4-7")[0], ["Island Hopping"])

    def test_ordenar(self):
        self.assertEqual(self.titulos(orden="-precio", q="o")[0][:2], ["Island Hopping", "Cumbre Cotopaxi"])
        self.assertEqual(self.titulos(orden="nombre")[0][0], "Cumbre Cotopaxi")

    def test_filtros_invalidos_no_rompen_la_lista(self):
        titulos, response = self.titulos(destino="9999", orden="cualquiera")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(titulos), 12)

    def test_al_guardar_vuelve_a_la_lista_filtrada(self):
        self.client.get(reverse("tour_list"), {"estado": "publicados", "page": "2"})
        response = self.client.get(reverse("tour_update", args=[self.cotopaxi.pk]))
        self.assertContains(response, 'href="/crm/catalogo/tours/?estado=publicados&amp;page=2"')
        response = self.client.post(reverse("tour_update", args=[self.cotopaxi.pk]), {
            "title": "Cumbre Cotopaxi", "destination": self.andes.pk, "duration_days": 2,
            "description": "Un tour de prueba.", "price_usd": "355.00", "publicado": "on", "foto_alt": "",
        })
        self.assertRedirects(response, "/crm/catalogo/tours/?estado=publicados&page=2", fetch_redirect_response=False)
