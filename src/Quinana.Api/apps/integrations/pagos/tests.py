"""Pruebas del pago en línea. No usan credenciales ni red: PayPal se simula.

Ejecutar con:  python manage.py test integrations.pagos

ContratoPasarela es el contrato del patrón Adapter: toda pasarela nueva hereda esas pruebas
(ver PayPalContratoTests y SimuladaContratoTests).
"""

import re
from datetime import timedelta
from decimal import Decimal
from unittest import mock

import requests
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from tours.models import (
    ActividadLead,
    Contacto,
    Destination,
    EventoComportamiento,
    LeadCotizacion,
    PagoHito,
    Regalo,
    RegaloEntregado,
    Tour,
)

from . import services
from .base import EstadoCaptura, OrdenCreada, PasarelaPago, ResultadoCaptura
from .exceptions import PagoConfigError, PagoRequestError, PagoTimeoutError
from .paypal.adapter import PayPalAdapter
from .paypal.client import PayPalClient
from .registro import PASARELAS, obtener_pasarela
from .simulada.adapter import SimuladaAdapter

Estado = PagoHito.EstadoTransaccion
SIMULADA = dict(PAGOS_PASARELA="simulada", PAGOS_PERMITIR_SIMULADA=True)


# ---------------------------------------------------------------- dobles de PayPal

class Respuesta:
    def __init__(self, status_code, datos=None):
        self.status_code = status_code
        self._datos = datos
        self.content = b"{}" if datos is not None else b""

    def json(self):
        return self._datos


class FakePayPal:
    """Doble de la API de PayPal (solo lo que usa PayPalClient), con la misma interfaz que requests.Session."""

    def __init__(self):
        self.ordenes = {}
        self.llamadas = []
        self.tokens_emitidos = 0
        self.token_valido = None
        self.rechazo_captura = None  # issue de PayPal, p. ej. INSTRUMENT_DECLINED
        self.excepcion = None

    def request(self, method, url, timeout=None, json=None, data=None, auth=None, headers=None):
        path = url.split("paypal.com", 1)[1]
        self.llamadas.append((method, path))
        if self.excepcion:
            raise self.excepcion
        if path == "/v1/oauth2/token":
            self.tokens_emitidos += 1
            self.token_valido = f"tok-{self.tokens_emitidos}"
            return Respuesta(200, {"access_token": self.token_valido, "expires_in": 32400})
        if (headers or {}).get("Authorization") != f"Bearer {self.token_valido}":
            return Respuesta(401, {"error": "invalid_token"})
        if method == "POST" and path == "/v2/checkout/orders":
            request_id = headers.get("PayPal-Request-Id")
            for orden_id, orden in self.ordenes.items():
                if orden["request_id"] == request_id:
                    return Respuesta(200, {"id": orden_id, "status": "CREATED"})
            orden_id = f"ORD{len(self.ordenes) + 1:05d}"
            self.ordenes[orden_id] = {"request_id": request_id, "cuerpo": json, "captura": None}
            return Respuesta(201, {"id": orden_id, "status": "CREATED"})
        coincide = re.fullmatch(r"/v2/checkout/orders/(\w+)(/capture)?", path)
        orden = self.ordenes.get(coincide.group(1)) if coincide else None
        if orden is None:
            return Respuesta(404, {"name": "RESOURCE_NOT_FOUND"})
        if coincide.group(2):
            if self.rechazo_captura:
                return Respuesta(422, {"name": "UNPROCESSABLE_ENTITY", "details": [{"issue": self.rechazo_captura}]})
            if orden["captura"]:
                return Respuesta(422, {"name": "UNPROCESSABLE_ENTITY", "details": [{"issue": "ORDER_ALREADY_CAPTURED"}]})
            orden["captura"] = {
                "id": f"CAP{coincide.group(1)}",
                "status": "COMPLETED",
                "amount": orden["cuerpo"]["purchase_units"][0]["amount"],
            }
        capturas = [orden["captura"]] if orden["captura"] else []
        return Respuesta(200, {
            "id": coincide.group(1),
            "status": "COMPLETED" if capturas else "APPROVED",
            "purchase_units": [{"payments": {"captures": capturas}}],
        })


def paypal_de_prueba(fake=None):
    return PayPalAdapter(PayPalClient(client_id="cid-de-prueba", secret="secret-de-prueba", entorno="sandbox", session=fake or FakePayPal()))


# ---------------------------------------------------------------- contrato del Adapter

class ContratoPasarela:
    """Lo que el sistema espera de cualquier PasarelaPago."""

    def crear_pasarela(self):
        raise NotImplementedError

    def setUp(self):
        cache.clear()
        self.pasarela = self.crear_pasarela()

    def _orden(self, monto="123.45"):
        return self.pasarela.crear_orden(monto=Decimal(monto), moneda="USD", referencia="pago-1", descripcion="Tour de prueba")

    def test_implementa_el_target_y_esta_registrada(self):
        self.assertIsInstance(self.pasarela, PasarelaPago)
        self.assertIs(PASARELAS[self.pasarela.nombre], type(self.pasarela))

    def test_config_publica_sin_secretos(self):
        config = self.pasarela.config_publica()
        self.assertIsInstance(config, dict)
        self.assertNotIn("secret-de-prueba", str(config))

    def test_crear_y_capturar_cobra_el_monto_de_la_orden(self):
        orden = self._orden()
        self.assertIsInstance(orden, OrdenCreada)
        self.assertTrue(orden.id)
        resultado = self.pasarela.capturar_orden(orden.id)
        self.assertIsInstance(resultado, ResultadoCaptura)
        self.assertEqual((resultado.estado, resultado.monto, resultado.moneda), (EstadoCaptura.APROBADA, Decimal("123.45"), "USD"))
        self.assertTrue(resultado.referencia)

    def test_capturar_dos_veces_no_cobra_dos_veces(self):
        orden = self._orden()
        primera = self.pasarela.capturar_orden(orden.id)
        segunda = self.pasarela.capturar_orden(orden.id)
        self.assertEqual(primera.referencia, segunda.referencia)
        self.assertEqual(segunda.estado, EstadoCaptura.APROBADA)


class PayPalContratoTests(ContratoPasarela, TestCase):
    def crear_pasarela(self):
        return paypal_de_prueba()


@override_settings(PAGOS_PERMITIR_SIMULADA=True)
class SimuladaContratoTests(ContratoPasarela, TestCase):
    def crear_pasarela(self):
        return SimuladaAdapter()


# ---------------------------------------------------------------- registro y PayPal

class RegistroTests(TestCase):
    @override_settings(PAGOS_PASARELA="stripe")
    def test_pasarela_desconocida(self):
        with self.assertRaises(PagoConfigError):
            obtener_pasarela()

    @override_settings(PAGOS_PASARELA="paypal", PAYPAL_CLIENT_ID="", PAYPAL_SECRET="")
    def test_paypal_sin_credenciales(self):
        with self.assertRaises(PagoConfigError):
            obtener_pasarela()

    @override_settings(PAGOS_PASARELA="simulada", PAGOS_PERMITIR_SIMULADA=False)
    def test_simulada_bloqueada_fuera_de_desarrollo(self):
        with self.assertRaises(PagoConfigError):
            obtener_pasarela()

    @override_settings(PAGOS_PASARELA="paypal", PAYPAL_CLIENT_ID="cid", PAYPAL_SECRET="s", PAYPAL_ENTORNO="sandbox")
    def test_elige_el_adapter_segun_settings(self):
        self.assertIsInstance(obtener_pasarela(), PayPalAdapter)


class PayPalAdapterTests(TestCase):
    def setUp(self):
        cache.clear()
        self.fake = FakePayPal()
        self.pasarela = paypal_de_prueba(self.fake)

    def test_el_token_se_reutiliza(self):
        self.pasarela.crear_orden(monto=Decimal("10"), moneda="USD", referencia="pago-1", descripcion="x")
        self.pasarela.crear_orden(monto=Decimal("10"), moneda="USD", referencia="pago-2", descripcion="x")
        self.assertEqual(self.fake.tokens_emitidos, 1)

    def test_token_revocado_se_renueva_una_vez(self):
        self.pasarela.crear_orden(monto=Decimal("10"), moneda="USD", referencia="pago-1", descripcion="x")
        self.fake.token_valido = "otro"
        self.pasarela.crear_orden(monto=Decimal("10"), moneda="USD", referencia="pago-2", descripcion="x")
        self.assertEqual(self.fake.tokens_emitidos, 2)

    def test_misma_referencia_misma_orden(self):
        a = self.pasarela.crear_orden(monto=Decimal("10"), moneda="USD", referencia="pago-7", descripcion="x")
        b = self.pasarela.crear_orden(monto=Decimal("10"), moneda="USD", referencia="pago-7", descripcion="x")
        self.assertEqual(a.id, b.id)

    def test_orden_sin_envio_y_con_monto_en_texto(self):
        orden = self.pasarela.crear_orden(monto=Decimal("1377"), moneda="USD", referencia="pago-1", descripcion="x")
        cuerpo = self.fake.ordenes[orden.id]["cuerpo"]
        self.assertEqual(cuerpo["purchase_units"][0]["amount"], {"currency_code": "USD", "value": "1377.00"})
        self.assertEqual(cuerpo["application_context"]["shipping_preference"], "NO_SHIPPING")

    def test_tarjeta_rechazada(self):
        orden = self.pasarela.crear_orden(monto=Decimal("10"), moneda="USD", referencia="pago-1", descripcion="x")
        self.fake.rechazo_captura = "INSTRUMENT_DECLINED"
        self.assertEqual(self.pasarela.capturar_orden(orden.id).estado, EstadoCaptura.RECHAZADA)

    def test_otros_errores_de_paypal_se_propagan(self):
        with self.assertRaises(PagoRequestError) as ctx:
            self.pasarela.capturar_orden("NOEXISTE")
        self.assertEqual(ctx.exception.status_code, 404)

    def test_timeout(self):
        self.fake.excepcion = requests.Timeout()
        with self.assertRaises(PagoTimeoutError):
            self.pasarela.crear_orden(monto=Decimal("10"), moneda="USD", referencia="pago-1", descripcion="x")


# ---------------------------------------------------------------- modelo y catálogo

class TourPagoEnLineaTests(TestCase):
    def setUp(self):
        destino, _ = Destination.objects.get_or_create(name="Galápagos")
        self.tour = Tour(title="Isla Bonita", destination=destino, duration_days=4, description="Islas encantadas.", price_usd=Decimal("900"))

    def test_requiere_precio(self):
        self.tour.price_usd = None
        self.tour.publicado = False
        self.tour.pago_en_linea = True
        with self.assertRaises(ValidationError) as ctx:
            self.tour.full_clean()
        self.assertIn("pago_en_linea", ctx.exception.message_dict)

    def test_apagado_por_defecto(self):
        self.tour.save()
        self.assertFalse(self.tour.se_puede_pagar_en_linea)
        fila = self.client.get(reverse("api_tours")).json()[0]
        self.assertFalse(fila["pago_en_linea"])

    def test_despublicado_sin_clean_deja_de_cobrarse(self):
        self.tour.pago_en_linea = True
        self.tour.save()
        self.assertTrue(self.tour.se_puede_pagar_en_linea)
        self.tour.publicado = False
        self.tour.save(update_fields=["publicado"])
        self.assertFalse(self.tour.se_puede_pagar_en_linea)


# ---------------------------------------------------------------- flujo completo (API + servicios)

class ContadorSimulada(SimuladaAdapter):
    capturas = 0

    def capturar_orden(self, orden_id):
        type(self).capturas += 1
        return super().capturar_orden(orden_id)


@override_settings(**SIMULADA)
class FlujoDePagoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        destino, _ = Destination.objects.get_or_create(name="Galápagos")
        cls.tour = Tour.objects.create(
            title="Isla Bonita", destination=destino, duration_days=4, description="Islas encantadas.",
            price_usd=Decimal("900"), pago_en_linea=True,
        )
        cls.otro = Tour.objects.create(title="Quilotoa", destination=destino, duration_days=1, description="Laguna volcánica.", price_usd=Decimal("80"))

    def setUp(self):
        cache.clear()

    def datos(self, **extra):
        fecha = (timezone.localdate() + timedelta(days=30)).isoformat()
        return {"nombre": "Ana Pérez", "email": "ana@example.com", "tour": self.tour.pk, "pasajeros": 2, "fecha": fecha, **extra}

    def pagar(self, **extra):
        return self.client.post(reverse("api_pagos_ordenes"), self.datos(**extra), content_type="application/json")

    def capturar(self, orden):
        return self.client.post(reverse("api_pagos_captura", args=[orden]), content_type="application/json")

    def test_config(self):
        self.assertEqual(self.client.get(reverse("api_pagos_config")).json()["pasarela"], "simulada")
        with override_settings(PAGOS_PASARELA="paypal", PAYPAL_CLIENT_ID=""):
            self.assertEqual(self.client.get(reverse("api_pagos_config")).json(), {"activa": False})

    def test_flujo_completo(self):
        respuesta = self.pagar()
        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(respuesta.json()["total"], "1800.00")
        lead = LeadCotizacion.objects.get()
        pago = lead.pagos.get()
        self.assertEqual((pago.estado_transaccion, pago.monto, pago.pasarela), (Estado.PENDIENTE, Decimal("1800.00"), "simulada"))
        self.assertTrue(Contacto.objects.filter(lead=lead).exists())

        respuesta = self.capturar(respuesta.json()["orden"])
        self.assertEqual(respuesta.json()["estado"], "APROBADA")
        pago.refresh_from_db()
        lead.refresh_from_db()
        self.assertEqual(pago.estado_transaccion, Estado.APROBADA)
        self.assertIsNotNone(pago.fecha_pago)
        self.assertEqual(lead.estado_embudo, LeadCotizacion.EstadoEmbudo.NUEVA)
        self.assertTrue(lead.actividades.filter(tipo=ActividadLead.Tipo.PAGO, texto__startswith="Pago aprobado").exists())

    @override_settings(PAGOS_PASARELA="paypal")
    def test_mismo_flujo_con_paypal(self):
        with mock.patch("integrations.pagos.api.obtener_pasarela", return_value=paypal_de_prueba()):
            orden = self.pagar().json()["orden"]
            self.assertEqual(self.capturar(orden).json()["estado"], "APROBADA")
        self.assertEqual(PagoHito.objects.get().token_referencia, f"CAP{orden}")

    def test_capturar_dos_veces_no_cobra_dos_veces(self):
        ContadorSimulada.capturas = 0
        with mock.patch("integrations.pagos.api.obtener_pasarela", side_effect=ContadorSimulada):
            orden = self.pagar().json()["orden"]
            self.capturar(orden)
            self.capturar(orden)
        self.assertEqual(ContadorSimulada.capturas, 1)
        self.assertEqual(ActividadLead.objects.filter(texto__startswith="Pago aprobado").count(), 1)

    def test_tour_sin_pago_en_linea(self):
        respuesta = self.pagar(tour=self.otro.pk)
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("tour", respuesta.json())
        self.assertFalse(LeadCotizacion.objects.exists())

    def test_si_la_pasarela_falla_no_queda_nada(self):
        with mock.patch.object(SimuladaAdapter, "crear_orden", side_effect=PagoTimeoutError("lenta")):
            self.assertEqual(self.pagar().status_code, 502)
        self.assertFalse(LeadCotizacion.objects.exists())
        self.assertFalse(PagoHito.objects.exists())

    def test_pago_rechazado(self):
        orden = self.pagar().json()["orden"]
        with mock.patch.object(SimuladaAdapter, "capturar_orden", return_value=ResultadoCaptura(EstadoCaptura.RECHAZADA)):
            self.assertEqual(self.capturar(orden).json()["estado"], "FALLIDA")
        self.assertTrue(EventoComportamiento.objects.filter(tipo_evento=EventoComportamiento.TipoEvento.PAGO_FALLIDO).exists())
        # Puede reintentar con otro medio sobre la misma orden.
        self.assertEqual(self.capturar(orden).json()["estado"], "APROBADA")

    def test_monto_distinto_queda_para_revisar(self):
        orden = self.pagar().json()["orden"]
        cobro = ResultadoCaptura(EstadoCaptura.APROBADA, "CAP-X", Decimal("1.00"), "USD")
        with mock.patch.object(SimuladaAdapter, "capturar_orden", return_value=cobro):
            self.capturar(orden)
        pago = PagoHito.objects.get()
        self.assertEqual(pago.estado_transaccion, Estado.PENDIENTE)
        self.assertTrue(pago.lead.actividades.filter(texto__startswith="Revisar").exists())

    def test_orden_desconocida(self):
        self.assertEqual(self.capturar("NOEXISTE").status_code, 404)

    def test_descuentos_en_cascada_y_beneficio_de_otro_tour(self):
        usuario = get_user_model().objects.create_user(username="ana", email="ana@example.com", password="clave-de-prueba-123")
        self.client.force_login(usuario)
        entrega = RegaloEntregado.objects.create(regalo=Regalo.objects.create(titulo="15%", mensaje="Para ti.", descuento_pct=15), usuario=usuario)
        respuesta = self.client.post(reverse("api_pagos_resumen"), self.datos(regalo=entrega.pk), content_type="application/json")
        self.assertEqual(respuesta.json()["total"], "1377.00")  # 1800 − 10 % − 15 %
        self.assertEqual([d["tipo"] for d in respuesta.json()["descuentos"]], ["bienvenida", "beneficio"])
        self.assertFalse(LeadCotizacion.objects.exists())  # el resumen no guarda nada

        otra = RegaloEntregado.objects.create(
            regalo=Regalo.objects.create(titulo="Quilotoa", mensaje="Solo allá.", descuento_pct=20, tour=self.otro), usuario=usuario,
        )
        respuesta = self.client.post(reverse("api_pagos_resumen"), self.datos(regalo=otra.pk), content_type="application/json")
        self.assertIn("regalo", respuesta.json())

    def test_reintento_no_duplica_la_cotizacion(self):
        orden = self.pagar().json()["orden"]
        respuesta = self.pagar(orden_previa=orden)
        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(respuesta.json()["orden"], orden)
        self.assertEqual(LeadCotizacion.objects.count(), 1)
        self.assertEqual(PagoHito.objects.count(), 1)

    def test_reintento_conserva_bienvenida_y_beneficio(self):
        usuario = get_user_model().objects.create_user(username="ana", email="ana@example.com", password="clave-de-prueba-123")
        self.client.force_login(usuario)
        entrega = RegaloEntregado.objects.create(regalo=Regalo.objects.create(titulo="15%", mensaje="Para ti.", descuento_pct=15), usuario=usuario)
        orden = self.pagar(regalo=entrega.pk).json()["orden"]
        # El navegador puede seguir mandando el beneficio (ya usado) o no mandarlo.
        for regalo in (entrega.pk, None):
            resumen = self.client.post(reverse("api_pagos_resumen"), self.datos(regalo=regalo, orden_previa=orden), content_type="application/json")
            self.assertEqual(resumen.json()["total"], "1377.00")
            self.assertEqual(self.pagar(regalo=regalo, orden_previa=orden).json()["orden"], orden)
        self.assertEqual(LeadCotizacion.objects.count(), 1)

    def test_reintento_con_otros_datos_anula_la_orden_anterior(self):
        orden = self.pagar().json()["orden"]
        nueva = self.pagar(orden_previa=orden, pasajeros=3, nombre="Ana María Pérez").json()
        self.assertNotEqual(nueva["orden"], orden)
        self.assertEqual(nueva["total"], "2700.00")
        lead = LeadCotizacion.objects.get()
        self.assertEqual((lead.numero_pasajeros, lead.nombre_cliente), (3, "Ana María Pérez"))
        self.assertEqual(PagoHito.objects.get(orden_externa=orden).estado_transaccion, Estado.FALLIDA)
        self.assertEqual(self.capturar(orden).status_code, 409)  # la anulada ya no se cobra
        self.assertEqual(self.capturar(nueva["orden"]).json()["estado"], "APROBADA")

    def test_tras_un_rechazo_se_retoma_con_orden_nueva(self):
        orden = self.pagar().json()["orden"]
        with mock.patch.object(SimuladaAdapter, "capturar_orden", return_value=ResultadoCaptura(EstadoCaptura.RECHAZADA)):
            self.capturar(orden)
        self.assertNotEqual(self.pagar(orden_previa=orden).json()["orden"], orden)
        self.assertEqual(LeadCotizacion.objects.count(), 1)

    def test_no_se_retoma_lo_cobrado_lo_vencido_ni_lo_de_otro_tour(self):
        cobrada = self.pagar().json()["orden"]
        self.capturar(cobrada)
        self.pagar(orden_previa=cobrada)
        self.assertEqual(LeadCotizacion.objects.count(), 2)

        vencida = self.pagar().json()["orden"]
        LeadCotizacion.objects.filter(pagos__orden_externa=vencida).update(created_at=timezone.now() - timedelta(hours=4))
        self.pagar(orden_previa=vencida)
        self.assertEqual(LeadCotizacion.objects.count(), 4)

        self.otro.pago_en_linea = True
        self.otro.save()
        self.pagar(orden_previa=self.pagar().json()["orden"], tour=self.otro.pk)
        self.assertEqual(LeadCotizacion.objects.count(), 6)

    @override_settings(PAGOS_PASARELA="paypal")
    def test_paypal_no_comparte_referencia_entre_entornos(self):
        fake = FakePayPal()
        with mock.patch("integrations.pagos.api.obtener_pasarela", return_value=paypal_de_prueba(fake)):
            orden = self.pagar().json()["orden"]
        pago = PagoHito.objects.get()
        self.assertRegex(fake.ordenes[orden]["request_id"], rf"^quinana-pago-{pago.pk}-[0-9a-f]{{8}}$")

    def test_resumen_redondea(self):
        resumen = services.resumen(self.tour, 1, bienvenida=10, regalo=Regalo(descuento_pct=33))
        self.assertEqual(resumen.total, Decimal("542.70"))
