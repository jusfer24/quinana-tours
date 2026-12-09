"""HubSpot simulado: sin token ni red."""

from datetime import timedelta
from decimal import Decimal
from io import StringIO
from unittest import mock

import requests
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from django.contrib.auth import get_user_model

from crm import notificadores
from crm import services as crm_services
from tours.models import (
    INTERESES_HUBSPOT,
    Categoria,
    Contacto,
    Destination,
    LeadCotizacion,
    PerfilViajero,
    SincronizacionContacto,
    Tour,
)

from . import mapper, reintentos, services
from .client import HubSpotClient
from .fachada import CONTACTOS, COTIZACIONES, SincronizadorHubSpot
from .notificador import NotificadorHubSpot
from .reintentos import SincronizadorConReintentos
from .interfaces import ClienteContactos, ClienteDeals
from .exceptions import (
    DatosInvalidosError,
    HubSpotRequestError,
    HubSpotTimeoutError,
)

Sync = LeadCotizacion.EstadoSincronizacion
HUBSPOT = dict(HUBSPOT_ACCESS_TOKEN="token-de-prueba", HUBSPOT_PIPELINE_ID="default", HUBSPOT_DEAL_STAGE_ID="appointmentscheduled")


class FakeContactos(ClienteContactos):
    """Solo sabe de personas: prueba que quien solo envía Contacts no necesita nada de Deals."""

    def __init__(self):
        self.contactos = {}  # id -> props
        self.fallar_en = {}  # nombre de método -> excepción
        self._n = 0

    def _id(self):
        self._n += 1
        return str(1000 + self._n)

    def _quizas_fallar(self, metodo):
        exc = self.fallar_en.get(metodo)
        if exc:
            raise exc

    def buscar_contacto_por_email(self, email):
        self._quizas_fallar("buscar_contacto_por_email")
        for cid, p in self.contactos.items():
            if p["email"] == email:
                return {"id": cid, "properties": p}
        return None

    def crear_contacto(self, props):
        self._quizas_fallar("crear_contacto")
        cid = self._id()
        self.contactos[cid] = dict(props)
        return {"id": cid}

    def actualizar_contacto(self, cid, props):
        self._quizas_fallar("actualizar_contacto")
        self.contactos[cid].update(props)
        return {"id": cid}


class FakeHubSpot(FakeContactos, ClienteDeals):
    """HubSpot completo en memoria: personas (heredado) + oportunidades de venta."""

    def __init__(self):
        super().__init__()
        self.deals = {}  # id -> props
        self.asociaciones = set()

    def buscar_deal_por_lead_id(self, lead_id):
        self._quizas_fallar("buscar_deal_por_lead_id")
        for did, p in self.deals.items():
            if p["quinana_lead_id"] == str(lead_id):
                return {"id": did, "properties": p}
        return None

    def crear_deal(self, props):
        self._quizas_fallar("crear_deal")
        did = self._id()
        self.deals[did] = dict(props)
        return {"id": did}

    def actualizar_deal(self, did, props):
        self._quizas_fallar("actualizar_deal")
        self.deals[did].update(props)
        return {"id": did}

    def asociar_deal_con_contacto(self, did, cid):
        self._quizas_fallar("asociar_deal_con_contacto")
        self.asociaciones.add((did, cid))
        return {}


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.destino = Destination.objects.create(name="Destino de prueba HubSpot")
        cls.tour = Tour.objects.create(
            title="Islas Encantadas", destination=cls.destino, duration_days=5,
            description="Recorrido por las islas.", price_usd=Decimal("1200.00"),
        )
        for slug, nombre in INTERESES_HUBSPOT.items():
            Categoria.objects.get_or_create(slug=slug, defaults={"nombre": nombre})

    def crear_viajero(self, email="ana.perez@example.com", nombre="Ana María Pérez", **preferencias):
        usuario = get_user_model().objects.create_user(
            username=email, email=email, password="Quinana-2026!", first_name=nombre,
        )
        if preferencias:
            intereses = preferencias.pop("intereses", [])
            perfil = PerfilViajero.objects.create(usuario=usuario, **preferencias)
            if intereses:
                perfil.intereses.set([
                    Categoria.objects.get_or_create(
                        slug=slug, defaults={"nombre": INTERESES_HUBSPOT[slug]},
                    )[0]
                    for slug in intereses
                ])
        return usuario

    def crear_lead(self, email="Ana.Perez@Example.com ", nombre="Ana María Pérez", telefono="+1 415 555 0134"):
        lead = LeadCotizacion.objects.create(
            email_cliente=email, nombre_cliente=nombre, tour=self.tour,
            numero_pasajeros=2, fecha_estimada=timezone.localdate() + timedelta(days=30),
        )
        Contacto.objects.create(lead=lead, nombre=nombre, email=email.strip().lower(), telefono=telefono)
        return lead


@override_settings(**HUBSPOT)
class ContactoTests(Base):
    def test_crea_contacto_inexistente(self):
        hs = FakeHubSpot()
        cid = services.sincronizar_contacto(hs, self.crear_lead())
        self.assertEqual(hs.contactos[cid], {
            "email": "ana.perez@example.com", "firstname": "Ana",
            "lastname": "María Pérez", "phone": "+1 415 555 0134",
        })

    def test_actualiza_contacto_existente(self):
        hs = FakeHubSpot()
        hs.contactos["77"] = {"email": "ana.perez@example.com", "firstname": "Viejo"}
        cid = services.sincronizar_contacto(hs, self.crear_lead())
        self.assertEqual(cid, "77")
        self.assertEqual(len(hs.contactos), 1)
        self.assertEqual(hs.contactos["77"]["firstname"], "Ana")

    def test_conflicto_409_reutiliza_contacto(self):
        hs = FakeHubSpot()
        lead = self.crear_lead()
        busquedas = iter([None, {"id": "88"}])
        hs.buscar_contacto_por_email = lambda email: next(busquedas)
        hs.contactos["88"] = {"email": "ana.perez@example.com"}
        hs.fallar_en["crear_contacto"] = HubSpotRequestError(409, "Contact already exists")
        self.assertEqual(services.sincronizar_contacto(hs, lead), "88")

    def test_rechaza_email_invalido_sin_llamar_a_hubspot(self):
        hs = mock.Mock()
        with self.assertRaises(DatosInvalidosError):
            services.sincronizar_contacto(hs, self.crear_lead(email="no-es-un-email"))
        hs.buscar_contacto_por_email.assert_not_called()


@override_settings(**HUBSPOT)
class DealTests(Base):
    def test_crea_deal_inexistente_y_lo_asocia(self):
        hs = FakeHubSpot()
        lead = self.crear_lead()
        did = services.sincronizar_deal(hs, lead, "55")
        self.assertEqual(hs.deals[did], {
            "dealname": f"Cotización #{lead.pk} · Islas Encantadas",
            "quinana_lead_id": str(lead.pk), "pipeline": "default",
            "dealstage": "appointmentscheduled", "amount": "2400.00",
        })
        self.assertIn((did, "55"), hs.asociaciones)

    def test_recupera_deal_existente_sin_crear_otro(self):
        hs = FakeHubSpot()
        lead = self.crear_lead()
        hs.deals["999"] = {"quinana_lead_id": str(lead.pk)}
        self.assertEqual(services.sincronizar_deal(hs, lead, "55"), "999")
        self.assertEqual(len(hs.deals), 1)
        self.assertIn(("999", "55"), hs.asociaciones)

    @override_settings(HUBSPOT_DEAL_STAGE_ID="")
    def test_sin_etapa_configurada_es_error(self):
        lead = self.crear_lead()
        services.SincronizadorLeads(FakeHubSpot()).sincronizar_lote()
        lead.refresh_from_db()
        self.assertEqual(lead.estado_sincronizacion, Sync.ERROR)


@override_settings(**HUBSPOT)
class EtapasDelEmbudoTests(Base):
    def test_cada_estado_tiene_su_etapa(self):
        lead = self.crear_lead()
        esperado = {
            LeadCotizacion.EstadoEmbudo.NUEVA: "appointmentscheduled",
            LeadCotizacion.EstadoEmbudo.SEGUIMIENTO: "qualifiedtobuy",
            LeadCotizacion.EstadoEmbudo.COTIZADA: "decisionmakerboughtin",
            LeadCotizacion.EstadoEmbudo.NEGOCIACION: "contractsent",
        }
        for estado, etapa in esperado.items():
            lead.estado_embudo = estado
            self.assertEqual(mapper.MapperDeal(lead).etapa("appointmentscheduled"), etapa)

    def test_cerrada_distingue_ganada_de_perdida(self):
        lead = self.crear_lead()
        lead.estado_embudo = LeadCotizacion.EstadoEmbudo.CERRADA
        lead.resultado_cierre = LeadCotizacion.ResultadoCierre.GANADA
        self.assertEqual(mapper.MapperDeal(lead).etapa("x"), "closedwon")
        for perdida in [LeadCotizacion.ResultadoCierre.PERDIDA, LeadCotizacion.ResultadoCierre.CANCELADA]:
            lead.resultado_cierre = perdida
            self.assertEqual(mapper.MapperDeal(lead).etapa("x"), "closedlost")

    @override_settings(HUBSPOT_ETAPAS={LeadCotizacion.EstadoEmbudo.SEGUIMIENTO: "mi_etapa"})
    def test_se_puede_sobreescribir_el_mapa(self):
        lead = self.crear_lead()
        lead.estado_embudo = LeadCotizacion.EstadoEmbudo.SEGUIMIENTO
        self.assertEqual(mapper.MapperDeal(lead).etapa("x"), "mi_etapa")

    def test_crea_el_deal_en_la_etapa_del_estado_actual(self):
        hs = FakeHubSpot()
        lead = self.crear_lead()
        LeadCotizacion.objects.filter(pk=lead.pk).update(
            estado_embudo=LeadCotizacion.EstadoEmbudo.NEGOCIACION,
        )
        services.SincronizadorLeads(hs).sincronizar(lead.pk)
        (props,) = hs.deals.values()
        self.assertEqual(props["dealstage"], "contractsent")

    def test_resincronizar_actualiza_la_etapa_sin_crear_otro_deal(self):
        hs = FakeHubSpot()
        lead = self.crear_lead()
        services.SincronizadorLeads(hs).sincronizar(lead.pk)
        lead.refresh_from_db()
        deal_id = lead.hubspot_id

        crm_services.cambiar_estado(lead, LeadCotizacion.EstadoEmbudo.COTIZADA, None)
        lead.refresh_from_db()
        self.assertEqual(lead.estado_sincronizacion, Sync.PENDIENTE)
        self.assertEqual(services.SincronizadorLeads(hs).sincronizar(lead.pk), Sync.COMPLETADO)

        self.assertEqual(len(hs.deals), 1)
        self.assertEqual(hs.deals[deal_id]["dealstage"], "decisionmakerboughtin")
        lead.refresh_from_db()
        self.assertEqual(lead.hubspot_id, deal_id)

    def test_cerrar_en_el_panel_cierra_el_deal_como_ganado(self):
        hs = FakeHubSpot()
        lead = self.crear_lead()
        services.SincronizadorLeads(hs).sincronizar(lead.pk)
        lead.refresh_from_db()
        crm_services.cerrar(lead, LeadCotizacion.ResultadoCierre.GANADA, "", None)
        lead.refresh_from_db()
        services.SincronizadorLeads(hs).sincronizar(lead.pk)
        self.assertEqual(hs.deals[lead.hubspot_id]["dealstage"], "closedwon")

    def test_usa_el_hubspot_id_guardado_sin_volver_a_buscar(self):
        hs = FakeHubSpot()
        lead = self.crear_lead()
        hs.deals["555"] = {"quinana_lead_id": str(lead.pk), "dealstage": "viejo"}
        LeadCotizacion.objects.filter(pk=lead.pk).update(hubspot_id="555")
        lead.refresh_from_db()
        hs.fallar_en["buscar_deal_por_lead_id"] = AssertionError("no debería buscar")
        services.sincronizar_deal(hs, lead, "10")
        self.assertEqual(hs.deals["555"]["dealstage"], "appointmentscheduled")

    def test_la_actualizacion_no_pisa_el_nombre_del_deal(self):
        hs = FakeHubSpot()
        lead = self.crear_lead()
        hs.deals["777"] = {"quinana_lead_id": str(lead.pk), "dealname": "Nombre puesto a mano"}
        LeadCotizacion.objects.filter(pk=lead.pk).update(hubspot_id="777")
        lead.refresh_from_db()
        services.sincronizar_deal(hs, lead, "10")
        self.assertEqual(hs.deals["777"]["dealname"], "Nombre puesto a mano")


@override_settings(**HUBSPOT)
class OrigenEnHubSpotTests(Base):
    @override_settings(HUBSPOT_PROP_CANAL_ORIGEN="")
    def test_sin_propiedad_configurada_no_se_envia(self):
        lead = self.crear_lead()
        LeadCotizacion.objects.filter(pk=lead.pk).update(origen_lead="Instagram")
        lead.refresh_from_db()
        props = mapper.MapperDeal(lead).propiedades_nuevo("default", "appointmentscheduled")
        self.assertNotIn("Instagram", props.values())

    @override_settings(HUBSPOT_PROP_CANAL_ORIGEN="canal_de_captacion")
    def test_con_propiedad_configurada_viaja_el_origen(self):
        lead = self.crear_lead()
        LeadCotizacion.objects.filter(pk=lead.pk).update(origen_lead="Instagram")
        lead.refresh_from_db()
        props = mapper.MapperDeal(lead).propiedades_nuevo("default", "appointmentscheduled")
        self.assertEqual(props["canal_de_captacion"], "Instagram")


@override_settings(**HUBSPOT)
class SincronizacionLeadTests(Base):
    def test_exito_guarda_deal_id_fecha_y_completado(self):
        hs = FakeHubSpot()
        lead = self.crear_lead()
        antes = timezone.now()
        self.assertEqual(services.SincronizadorLeads(hs).sincronizar(lead.pk), Sync.COMPLETADO)
        lead.refresh_from_db()
        (deal_id,) = hs.deals
        self.assertEqual(lead.hubspot_id, deal_id)
        self.assertEqual(lead.estado_sincronizacion, Sync.COMPLETADO)
        self.assertGreaterEqual(lead.fecha_ultima_sincronizacion, antes)

    def test_fallo_http_marca_error_y_conserva_datos(self):
        hs = FakeHubSpot()
        hs.fallar_en["crear_deal"] = HubSpotRequestError(500, "boom")
        lead = self.crear_lead()
        self.assertEqual(services.SincronizadorLeads(hs).sincronizar(lead.pk), Sync.ERROR)
        lead.refresh_from_db()
        self.assertEqual(lead.estado_sincronizacion, Sync.ERROR)
        self.assertEqual(lead.hubspot_id, "")
        self.assertIsNotNone(lead.fecha_ultima_sincronizacion)
        self.assertEqual(lead.nombre_cliente, "Ana María Pérez")
        self.assertEqual(lead.email_cliente, "Ana.Perez@Example.com ")

    def test_timeout_marca_error(self):
        hs = FakeHubSpot()
        hs.fallar_en["buscar_contacto_por_email"] = HubSpotTimeoutError("timeout")
        lead = self.crear_lead()
        self.assertEqual(services.SincronizadorLeads(hs).sincronizar(lead.pk), Sync.ERROR)

    def test_email_invalido_marca_error(self):
        lead = self.crear_lead(email="sin-arroba")
        self.assertEqual(services.SincronizadorLeads(FakeHubSpot()).sincronizar(lead.pk), Sync.ERROR)

    def test_no_procesa_leads_que_no_estan_pendientes(self):
        lead = self.crear_lead()
        LeadCotizacion.objects.filter(pk=lead.pk).update(estado_sincronizacion=Sync.COMPLETADO)
        self.assertIsNone(services.SincronizadorLeads(FakeHubSpot()).sincronizar(lead.pk))

    def test_fallo_parcial_no_duplica_deal(self):
        hs = FakeHubSpot()
        hs.fallar_en["asociar_deal_con_contacto"] = HubSpotRequestError(502, "bad gateway")
        lead = self.crear_lead()
        services.SincronizadorLeads(hs).sincronizar(lead.pk)
        self.assertEqual(len(hs.deals), 1)
        LeadCotizacion.objects.filter(pk=lead.pk).update(estado_sincronizacion=Sync.PENDIENTE)
        hs.fallar_en.clear()
        self.assertEqual(services.SincronizadorLeads(hs).sincronizar(lead.pk), Sync.COMPLETADO)
        self.assertEqual(len(hs.deals), 1)
        lead.refresh_from_db()
        self.assertEqual(lead.hubspot_id, next(iter(hs.deals)))

    def test_ejecuciones_repetidas_no_duplican(self):
        hs = FakeHubSpot()
        lead = self.crear_lead()
        services.SincronizadorLeads(hs).sincronizar_lote()
        LeadCotizacion.objects.filter(pk=lead.pk).update(estado_sincronizacion=Sync.PENDIENTE)
        services.SincronizadorLeads(hs).sincronizar_lote()
        self.assertEqual(len(hs.deals), 1)
        self.assertEqual(len(hs.contactos), 1)


@override_settings(**HUBSPOT)
class LotesYComandoTests(Base):
    def test_continua_cuando_un_lead_falla(self):
        hs = FakeHubSpot()
        ok1 = self.crear_lead(email="uno@example.com")
        malo = self.crear_lead(email="malo")
        ok2 = self.crear_lead(email="dos@example.com")
        resumen = services.SincronizadorLeads(hs).sincronizar_lote(tamano_lote=1)
        self.assertEqual(resumen, {"pendientes": 3, "procesados": 3, "completados": 2, "errores": 1, "omitidos": 0})
        estados = dict(LeadCotizacion.objects.values_list("pk", "estado_sincronizacion"))
        self.assertEqual(estados, {ok1.pk: Sync.COMPLETADO, malo.pk: Sync.ERROR, ok2.pk: Sync.COMPLETADO})

    def test_error_inesperado_no_detiene_el_lote(self):
        hs = FakeHubSpot()
        hs.fallar_en["crear_deal"] = RuntimeError("inesperado")
        self.crear_lead(email="uno@example.com")
        self.crear_lead(email="dos@example.com")
        resumen = services.SincronizadorLeads(hs).sincronizar_lote()
        self.assertEqual(resumen["errores"], 2)
        self.assertEqual(LeadCotizacion.objects.filter(estado_sincronizacion=Sync.ERROR).count(), 2)

    def test_no_envia_las_cotizaciones_de_demo(self):
        hs = FakeHubSpot()
        real = self.crear_lead(email="uno@example.com")
        demo = self.crear_lead(email="emily.carter@Demo.Quinana.Test")
        resumen = services.SincronizadorLeads(hs).sincronizar_lote()
        self.assertEqual(resumen["pendientes"], 1)
        self.assertEqual([p["email"] for p in hs.contactos.values()], ["uno@example.com"])
        real.refresh_from_db()
        demo.refresh_from_db()
        self.assertEqual(real.estado_sincronizacion, Sync.COMPLETADO)
        self.assertEqual(demo.estado_sincronizacion, Sync.PENDIENTE)

    def test_comando_muestra_resumen(self):
        self.crear_lead()
        out = StringIO()
        with mock.patch("integrations.hubspot.fachada.HubSpotClient",
                        return_value=FakeHubSpot()):
            call_command("sincronizar_hubspot", stdout=out)
        self.assertIn("Pendientes: 1 | Procesados: 1 | Completados: 1 | Errores: 0", out.getvalue())

    @override_settings(HUBSPOT_ACCESS_TOKEN="")
    def test_comando_sin_token_falla_sin_tocar_leads(self):
        from django.core.management.base import CommandError
        lead = self.crear_lead()
        with self.assertRaises(CommandError):
            call_command("sincronizar_hubspot", stdout=StringIO())
        lead.refresh_from_db()
        self.assertEqual(lead.estado_sincronizacion, Sync.PENDIENTE)


@override_settings(**HUBSPOT)
class FachadaTests(Base):
    def test_sincronizar_todo_procesa_las_dos_colas(self):
        self.crear_lead()
        SincronizacionContacto.objects.get_or_create(usuario=self.crear_viajero(email="otro@example.com"))
        resumenes = SincronizadorHubSpot(FakeHubSpot()).sincronizar_todo()
        self.assertEqual(list(resumenes), [COTIZACIONES, CONTACTOS])
        self.assertEqual(resumenes[COTIZACIONES]["completados"], 1)
        self.assertEqual(resumenes[CONTACTOS]["completados"], 1)

    def test_solo_una_cola(self):
        lead = self.crear_lead()
        resumenes = SincronizadorHubSpot(FakeHubSpot()).sincronizar_todo(solo=CONTACTOS)
        self.assertEqual(list(resumenes), [CONTACTOS])
        lead.refresh_from_db()
        self.assertEqual(lead.estado_sincronizacion, Sync.PENDIENTE)

    def test_lote_invalido_se_corrige_a_uno(self):
        self.crear_lead(email="uno@example.com")
        self.crear_lead(email="dos@example.com")
        resumen = SincronizadorHubSpot(FakeHubSpot()).sincronizar_cotizaciones(lote=0)
        self.assertEqual(resumen["completados"], 2)

    def test_enviar_ahora_solo_toca_ese_registro(self):
        uno, dos = self.crear_lead(email="uno@example.com"), self.crear_lead(email="dos@example.com")
        self.assertEqual(SincronizadorHubSpot(FakeHubSpot()).enviar_ahora(COTIZACIONES, uno.pk), Sync.COMPLETADO)
        dos.refresh_from_db()
        self.assertEqual(dos.estado_sincronizacion, Sync.PENDIENTE)

    @override_settings(HUBSPOT_ACCESS_TOKEN="")
    def test_sin_token_falla_al_crearse(self):
        from .exceptions import HubSpotConfigError
        with self.assertRaises(HubSpotConfigError):
            SincronizadorHubSpot()


class ClienteHTTPTests(TestCase):
    def cliente(self, respuesta=None, error=None):
        session = mock.Mock(headers={})
        if error:
            session.request.side_effect = error
        else:
            session.request.return_value = respuesta
        return HubSpotClient(token="t", session=session), session

    def respuesta(self, status, data):
        r = mock.Mock(status_code=status, content=b"x")
        r.json.return_value = data
        return r

    def test_busca_contacto_por_email(self):
        c, s = self.cliente(self.respuesta(200, {"results": [{"id": "1"}]}))
        self.assertEqual(c.buscar_contacto_por_email("a@b.com"), {"id": "1"})
        metodo, url = s.request.call_args.args
        self.assertEqual((metodo, url), ("POST", "https://api.hubapi.com/crm/v3/objects/contacts/search"))
        self.assertEqual(s.headers["Authorization"], "Bearer t")
        self.assertEqual(s.request.call_args.kwargs["timeout"], 10)

    def test_asociacion_usa_v4_default(self):
        c, s = self.cliente(self.respuesta(200, {}))
        c.asociar_deal_con_contacto("10", "20")
        self.assertEqual(s.request.call_args.args,
                         ("PUT", "https://api.hubapi.com/crm/v4/objects/deals/10/associations/default/contacts/20"))

    def test_error_http_lanza_excepcion_con_codigo(self):
        c, _ = self.cliente(self.respuesta(401, {"message": "Authentication credentials not found"}))
        with self.assertRaises(HubSpotRequestError) as ctx:
            c.crear_deal({})
        self.assertEqual(ctx.exception.status_code, 401)
        self.assertNotIn("Bearer", str(ctx.exception))

    def test_timeout(self):
        c, _ = self.cliente(error=requests.Timeout())
        with self.assertRaises(HubSpotTimeoutError):
            c.buscar_deal_por_lead_id(1)

    @override_settings(HUBSPOT_ACCESS_TOKEN="")
    def test_sin_token_no_se_construye(self):
        from .exceptions import HubSpotConfigError
        with self.assertRaises(HubSpotConfigError):
            HubSpotClient()


@override_settings(**HUBSPOT)
class PerfilEnPropiedadesTests(Base):
    def test_perfil_completo_se_mapea(self):
        usuario = self.crear_viajero(
            intereses=["lujo", "crucero"], frecuencia_viaje="mensual",
            canal_preferido="whatsapp", destino_preferido=self.destino,
        )
        self.assertEqual(mapper.propiedades_perfil(usuario.perfil_viajero), {
            "intereses_de_viaje": "crucero;lujo",
            "frecuencia_de_viaje": "mensual",
            "canal_de_contacto_preferido": "whatsapp",
            "destino_preferido": "Destino de prueba HubSpot",
        })

    def test_perfil_parcial_solo_envia_lo_respondido(self):
        usuario = self.crear_viajero(frecuencia_viaje="ocasional")
        self.assertEqual(
            mapper.propiedades_perfil(usuario.perfil_viajero),
            {"frecuencia_de_viaje": "ocasional"},
        )

    def test_sin_perfil_no_envia_propiedades_de_preferencias(self):
        self.assertEqual(mapper.propiedades_perfil(None), {})
        usuario = self.crear_viajero()
        self.assertEqual(mapper.MapperContactoRegistrado(usuario).propiedades(), {
            "email": "ana.perez@example.com", "firstname": "Ana", "lastname": "María Pérez",
        })

    def test_la_cotizacion_envia_el_perfil_de_la_cuenta_con_ese_email(self):
        self.crear_viajero(email="ana.perez@example.com", intereses=["playa"])
        hs = FakeHubSpot()
        cid = services.sincronizar_contacto(hs, self.crear_lead())
        self.assertEqual(hs.contactos[cid]["intereses_de_viaje"], "playa")
        self.assertEqual(hs.contactos[cid]["phone"], "+1 415 555 0134")

    def test_no_envia_intereses_que_no_existen_en_hubspot(self):
        usuario = self.crear_viajero(email="ana.perez@example.com", intereses=["playa"])
        usuario.perfil_viajero.intereses.add(Categoria.objects.get_or_create(slug="naturaleza", defaults={"nombre": "Naturaleza"})[0])
        hs = FakeHubSpot()
        cid = services.sincronizar_contacto(hs, self.crear_lead())
        self.assertEqual(hs.contactos[cid]["intereses_de_viaje"], "playa")

    def test_cotizacion_sin_cuenta_no_envia_preferencias(self):
        hs = FakeHubSpot()
        cid = services.sincronizar_contacto(hs, self.crear_lead())
        self.assertNotIn("intereses_de_viaje", hs.contactos[cid])


@override_settings(**HUBSPOT)
class ColaDeContactosTests(Base):
    def fila_de(self, usuario):
        return SincronizacionContacto.objects.get(usuario=usuario)

    def test_crea_el_contact_y_guarda_su_id(self):
        usuario = self.crear_viajero(intereses=["aventura"], frecuencia_viaje="mensual")
        fila = SincronizacionContacto.objects.create(usuario=usuario)
        hs = FakeHubSpot()
        antes = timezone.now()
        self.assertEqual(services.SincronizadorContactos(hs).sincronizar(fila.pk), Sync.COMPLETADO)
        fila.refresh_from_db()
        (contact_id,) = hs.contactos
        self.assertEqual(fila.hubspot_id, contact_id)
        self.assertEqual(fila.estado_sincronizacion, Sync.COMPLETADO)
        self.assertGreaterEqual(fila.fecha_ultima_sincronizacion, antes)
        self.assertEqual(hs.contactos[contact_id]["intereses_de_viaje"], "aventura")

    def test_actualiza_el_contact_existente_sin_duplicar(self):
        usuario = self.crear_viajero(intereses=["lujo"])
        fila = SincronizacionContacto.objects.create(usuario=usuario)
        hs = FakeHubSpot()
        hs.contactos["42"] = {"email": "ana.perez@example.com", "firstname": "Viejo"}
        services.SincronizadorContactos(hs).sincronizar(fila.pk)
        self.assertEqual(len(hs.contactos), 1)
        self.assertEqual(hs.contactos["42"]["intereses_de_viaje"], "lujo")
        self.assertEqual(hs.contactos["42"]["firstname"], "Ana")

    def test_fallo_http_marca_error_sin_tocar_la_cuenta(self):
        usuario = self.crear_viajero()
        fila = SincronizacionContacto.objects.create(usuario=usuario)
        hs = FakeHubSpot()
        hs.fallar_en["crear_contacto"] = HubSpotRequestError(500, "boom")
        self.assertEqual(services.SincronizadorContactos(hs).sincronizar(fila.pk), Sync.ERROR)
        fila.refresh_from_db()
        self.assertEqual(fila.estado_sincronizacion, Sync.ERROR)
        self.assertEqual(fila.hubspot_id, "")
        usuario.refresh_from_db()
        self.assertEqual(usuario.email, "ana.perez@example.com")

    def test_timeout_marca_error(self):
        fila = SincronizacionContacto.objects.create(usuario=self.crear_viajero())
        hs = FakeHubSpot()
        hs.fallar_en["buscar_contacto_por_email"] = HubSpotTimeoutError("timeout")
        self.assertEqual(services.SincronizadorContactos(hs).sincronizar(fila.pk), Sync.ERROR)

    def test_email_invalido_marca_error(self):
        usuario = self.crear_viajero(email="sin-arroba")
        fila = SincronizacionContacto.objects.create(usuario=usuario)
        self.assertEqual(services.SincronizadorContactos(FakeHubSpot()).sincronizar(fila.pk), Sync.ERROR)

    def test_no_reprocesa_lo_ya_completado(self):
        fila = SincronizacionContacto.objects.create(
            usuario=self.crear_viajero(), estado_sincronizacion=Sync.COMPLETADO,
        )
        self.assertIsNone(services.SincronizadorContactos(FakeHubSpot()).sincronizar(fila.pk))

    def test_continua_cuando_un_contacto_falla(self):
        for email, intereses in [("uno@example.com", ["playa"]), ("malo", []), ("dos@example.com", [])]:
            usuario = self.crear_viajero(email=email, **({"intereses": intereses} if intereses else {}))
            SincronizacionContacto.objects.create(usuario=usuario)
        resumen = services.SincronizadorContactos(FakeHubSpot()).sincronizar_lote(tamano_lote=1)
        self.assertEqual(resumen, {
            "pendientes": 3, "procesados": 3, "completados": 2, "errores": 1, "omitidos": 0,
        })

    def test_ejecuciones_repetidas_no_duplican_el_contact(self):
        usuario = self.crear_viajero(intereses=["playa"])
        SincronizacionContacto.objects.create(usuario=usuario)
        hs = FakeHubSpot()
        services.SincronizadorContactos(hs).sincronizar_lote()
        SincronizacionContacto.objects.filter(usuario=usuario).update(
            estado_sincronizacion=Sync.PENDIENTE,
        )
        services.SincronizadorContactos(hs).sincronizar_lote()
        self.assertEqual(len(hs.contactos), 1)

    def test_comando_informa_las_dos_colas(self):
        self.crear_lead()
        SincronizacionContacto.objects.create(usuario=self.crear_viajero(email="otro@example.com"))
        out = StringIO()
        with mock.patch("integrations.hubspot.fachada.HubSpotClient",
                        return_value=FakeHubSpot()):
            call_command("sincronizar_hubspot", stdout=out)
        salida = out.getvalue()
        self.assertIn("Cotizaciones → Pendientes: 1 | Procesados: 1 | Completados: 1", salida)
        self.assertIn("Viajeros registrados → Pendientes: 1 | Procesados: 1 | Completados: 1", salida)

    def test_comando_puede_procesar_solo_una_cola(self):
        lead = self.crear_lead()
        fila = SincronizacionContacto.objects.create(usuario=self.crear_viajero(email="otro@example.com"))
        with mock.patch("integrations.hubspot.fachada.HubSpotClient",
                        return_value=FakeHubSpot()):
            call_command("sincronizar_hubspot", solo="contactos", stdout=StringIO())
        lead.refresh_from_db()
        fila.refresh_from_db()
        self.assertEqual(lead.estado_sincronizacion, Sync.PENDIENTE)
        self.assertEqual(fila.estado_sincronizacion, Sync.COMPLETADO)


@override_settings(HUBSPOT_ACCESS_TOKEN="")
class RegistroSinHubSpotTests(Base):
    def setUp(self):
        cache.clear()

    def test_registro_encola_sin_llamar_a_hubspot(self):
        csrf = self.client.get(reverse("api_csrf")).data["csrfToken"]
        with mock.patch("requests.Session.request") as red:
            resp = self.client.post(
                reverse("api_register"),
                {"full_name": "John Smith", "email": "john@example.com", "password": "Quinana-2026!",
                 "preferencias": {"intereses": ["playa"]}},
                content_type="application/json", HTTP_X_CSRFTOKEN=csrf,
            )
        self.assertEqual(resp.status_code, 201)
        red.assert_not_called()
        fila = SincronizacionContacto.objects.get(usuario__email="john@example.com")
        self.assertEqual(fila.estado_sincronizacion, Sync.PENDIENTE)
        self.assertEqual(fila.hubspot_id, "")

    def test_registro_sin_preferencias_tambien_encola(self):
        csrf = self.client.get(reverse("api_csrf")).data["csrfToken"]
        self.client.post(
            reverse("api_register"),
            {"full_name": "Sin Prefs", "email": "sinprefs@example.com", "password": "Quinana-2026!"},
            content_type="application/json", HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertTrue(SincronizacionContacto.objects.filter(
            usuario__email="sinprefs@example.com", estado_sincronizacion=Sync.PENDIENTE,
        ).exists())

    def test_cambiar_preferencias_vuelve_a_poner_pendiente(self):
        usuario = self.crear_viajero(email="vuelve@example.com")
        fila = SincronizacionContacto.objects.create(
            usuario=usuario, estado_sincronizacion=Sync.COMPLETADO, hubspot_id="900",
        )
        self.client.login(username="vuelve@example.com", password="Quinana-2026!")
        csrf = self.client.get(reverse("api_csrf")).data["csrfToken"]
        with mock.patch("requests.Session.request") as red:
            resp = self.client.patch(
                reverse("api_perfil"), {"frecuencia_viaje": "mensual"},
                content_type="application/json", HTTP_X_CSRFTOKEN=csrf,
            )
        self.assertEqual(resp.status_code, 200)
        red.assert_not_called()
        fila.refresh_from_db()
        self.assertEqual(fila.estado_sincronizacion, Sync.PENDIENTE)
        self.assertEqual(fila.hubspot_id, "900")


@override_settings(HUBSPOT_ACCESS_TOKEN="")
class FormularioPublicoSinHubSpotTests(Base):
    def setUp(self):
        cache.clear()  # el throttle de cotizaciones usa la caché

    def test_formulario_crea_lead_pendiente_sin_llamar_a_hubspot(self):
        with mock.patch("requests.Session.request") as red:
            resp = self.client.post(reverse("api_cotizaciones"), {
                "nombre": "John Smith", "email": "john@example.com", "tour": self.tour.pk,
                "pasajeros": 2, "fecha": (timezone.localdate() + timedelta(days=20)).isoformat(),
            })
        self.assertEqual(resp.status_code, 201)
        red.assert_not_called()
        lead = LeadCotizacion.objects.get()
        self.assertEqual(lead.estado_sincronizacion, Sync.PENDIENTE)
        self.assertEqual(lead.hubspot_id, "")


@override_settings(**HUBSPOT)
class EnvioInmediatoTests(Base):
    """El hilo se sustituye por una llamada directa para comprobar qué se envía."""

    def setUp(self):
        cache.clear()
        self.hs = FakeHubSpot()
        patcher = mock.patch(
            "integrations.hubspot.inmediato.en_segundo_plano",
            side_effect=lambda cola, pk: SincronizadorHubSpot(self.hs).enviar_ahora(cola, pk, intentos=1),
        )
        self.en_segundo_plano = patcher.start()
        self.addCleanup(patcher.stop)

    def test_el_formulario_publico_envia_la_cotizacion_al_confirmar(self):
        with self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(reverse("api_cotizaciones"), {
                "nombre": "John Smith", "email": "john@example.com", "tour": self.tour.pk,
                "pasajeros": 2, "fecha": (timezone.localdate() + timedelta(days=20)).isoformat(),
                "telefono": "+1 415 555 0134",
            })
        self.assertEqual(resp.status_code, 201)
        lead = LeadCotizacion.objects.get()
        self.assertEqual(lead.estado_sincronizacion, Sync.COMPLETADO)
        self.assertEqual(len(self.hs.deals), 1)
        self.assertEqual(list(self.hs.contactos.values())[0]["phone"], "+1 415 555 0134")

    def test_sin_commit_no_se_envia(self):
        self.crear_lead()
        self.en_segundo_plano.assert_not_called()

    def test_cambiar_la_etapa_en_el_panel_reenvia_el_deal(self):
        with self.captureOnCommitCallbacks(execute=True):
            lead = self.crear_lead()
        with self.captureOnCommitCallbacks(execute=True):
            crm_services.cambiar_estado(lead, LeadCotizacion.EstadoEmbudo.SEGUIMIENTO, None)
        self.assertEqual(len(self.hs.deals), 1)
        self.assertEqual(list(self.hs.deals.values())[0]["dealstage"], "qualifiedtobuy")

    def test_registrarse_envia_el_contacto(self):
        csrf = self.client.get(reverse("api_csrf")).data["csrfToken"]
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(
                reverse("api_register"),
                {"full_name": "John Smith", "email": "john@example.com", "password": "Quinana-2026!",
                 "preferencias": {"intereses": ["playa"]}},
                content_type="application/json", HTTP_X_CSRFTOKEN=csrf,
            )
        contacto = list(self.hs.contactos.values())[0]
        self.assertEqual(contacto["email"], "john@example.com")
        self.assertEqual(contacto["intereses_de_viaje"], "playa")
        self.assertEqual(SincronizacionContacto.objects.get().estado_sincronizacion, Sync.COMPLETADO)

    def test_las_cotizaciones_de_demo_no_se_envian(self):
        with self.captureOnCommitCallbacks(execute=True):
            lead = self.crear_lead(email="emily.carter@demo.quinana.test")
        self.en_segundo_plano.assert_not_called()
        self.assertIsNone(services.SincronizadorLeads(self.hs).sincronizar(lead.pk))
        self.assertEqual(self.hs.contactos, {})

    def _ejecutar_hilo(self, lead):
        from . import inmediato, reintentos
        with mock.patch("integrations.hubspot.fachada.HubSpotClient", return_value=self.hs),                 mock.patch.object(reintentos.time, "sleep"),                 mock.patch.object(inmediato, "connection"):
            inmediato._ejecutar(COTIZACIONES, lead.pk)
        lead.refresh_from_db()

    def test_un_fallo_pasajero_se_reintenta_una_vez(self):
        lead = self.crear_lead()
        self.hs.fallar_en["crear_deal"] = HubSpotTimeoutError("timeout")
        original = self.hs._quizas_fallar
        def fallar_solo_la_primera(metodo):
            original(metodo)
            self.hs.fallar_en.clear()
        self.hs._quizas_fallar = fallar_solo_la_primera
        self._ejecutar_hilo(lead)
        self.assertEqual(lead.estado_sincronizacion, Sync.COMPLETADO)
        self.assertEqual(len(self.hs.deals), 1)

    def test_si_falla_dos_veces_queda_en_error(self):
        lead = self.crear_lead()
        self.hs.fallar_en["crear_deal"] = HubSpotTimeoutError("timeout")
        self._ejecutar_hilo(lead)
        self.assertEqual(lead.estado_sincronizacion, Sync.ERROR)

    @override_settings(HUBSPOT_ENVIO_INMEDIATO=False)
    def test_se_puede_desactivar(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.crear_lead()
        self.en_segundo_plano.assert_not_called()

    @override_settings(HUBSPOT_ACCESS_TOKEN="")
    def test_sin_token_no_se_envia(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.crear_lead()
        self.en_segundo_plano.assert_not_called()


@override_settings(**HUBSPOT)
class InterfacesDelClienteTests(Base):
    """Cada sincronizador exige solo la interfaz que usa."""

    def test_los_contactos_funcionan_con_un_cliente_que_solo_sabe_de_personas(self):
        fila = SincronizacionContacto.objects.create(usuario=self.crear_viajero())
        cliente = FakeContactos()
        self.assertEqual(services.SincronizadorContactos(cliente).sincronizar(fila.pk), Sync.COMPLETADO)
        self.assertEqual(len(cliente.contactos), 1)

    def test_las_cotizaciones_rechazan_un_cliente_sin_deals(self):
        with self.assertRaisesMessage(TypeError, "ClienteDeals"):
            services.SincronizadorLeads(FakeContactos())

    def test_el_cliente_real_cumple_las_dos_interfaces(self):
        cliente = HubSpotClient(token="x")
        self.assertIsInstance(cliente, ClienteContactos)
        self.assertIsInstance(cliente, ClienteDeals)


class InversionDeDependenciasTests(TestCase):
    def test_hubspot_se_enchufa_al_crm_al_arrancar(self):
        self.assertIsInstance(notificadores.actual(), NotificadorHubSpot)


class SincronizadorDeMentira(services.Sincronizable):
    """Devuelve los resultados que se le indiquen, uno por llamada."""

    modelo = LeadCotizacion

    def __init__(self, *resultados):
        self.resultados = list(resultados)
        self.llamadas = 0

    def sincronizar(self, registro_id):
        self.llamadas += 1
        return self.resultados.pop(0)


# Patrón (Decorator): se prueba el envoltorio solo, sin HubSpot ni base de datos de por medio.
class ReintentosTests(TestCase):
    def setUp(self):
        patcher = mock.patch.object(reintentos.time, "sleep")
        self.dormir = patcher.start()
        self.addCleanup(patcher.stop)

    def test_si_sale_bien_no_reintenta(self):
        envuelto = SincronizadorDeMentira(Sync.COMPLETADO)
        self.assertEqual(SincronizadorConReintentos(envuelto).sincronizar(1), Sync.COMPLETADO)
        self.assertEqual(envuelto.llamadas, 1)
        self.dormir.assert_not_called()

    def test_un_error_se_reintenta_y_espera_entre_intentos(self):
        envuelto = SincronizadorDeMentira(Sync.ERROR, Sync.COMPLETADO)
        self.assertEqual(SincronizadorConReintentos(envuelto, espera_segundos=3).sincronizar(1), Sync.COMPLETADO)
        self.assertEqual(envuelto.llamadas, 2)
        self.dormir.assert_called_once_with(3)

    def test_no_pasa_del_maximo_de_intentos(self):
        envuelto = SincronizadorDeMentira(Sync.ERROR, Sync.ERROR, Sync.ERROR)
        self.assertEqual(SincronizadorConReintentos(envuelto, intentos=2).sincronizar(1), Sync.ERROR)
        self.assertEqual(envuelto.llamadas, 2)

    def test_se_ve_igual_que_lo_que_envuelve(self):
        decorado = SincronizadorConReintentos(SincronizadorDeMentira())
        self.assertIsInstance(decorado, services.Sincronizable)
        self.assertIs(decorado.modelo, LeadCotizacion)

    def test_solo_envuelve_sincronizables(self):
        with self.assertRaises(TypeError):
            SincronizadorConReintentos(object())
