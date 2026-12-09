"""Casos de uso del pago en línea. Solo conocen PasarelaPago (base.py), nunca a un proveedor.

1. iniciar_pago: con la cotización ya creada, guarda un PagoHito PENDIENTE por el total
   calculado aquí (nunca el que mande el navegador) y crea la orden en la pasarela.
2. confirmar_pago: cuando el comprador aprueba, captura la orden con la fila del pago
   bloqueada, compara monto y moneda y deja el resultado en el PagoHito y en el historial.

La cotización sigue en «Nueva»: el equipo confirma la disponibilidad para esa fecha.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from crm import services as crm_services
from tours.models import EventoComportamiento, LeadCotizacion, PagoHito

from .base import EstadoCaptura

logger = logging.getLogger(__name__)
Estado = PagoHito.EstadoTransaccion

MONEDA = "USD"
CENTAVO = Decimal("0.01")
ESTADOS = {
    EstadoCaptura.APROBADA: Estado.APROBADA,
    EstadoCaptura.PENDIENTE: Estado.PENDIENTE,
    EstadoCaptura.RECHAZADA: Estado.FALLIDA,
}


# PayPal da por vencida una orden sin aprobar a las 3 h: pasado eso no se retoma.
VIGENCIA_ORDEN = timedelta(hours=3)


class PagoNoEncontrado(Exception):
    pass


class OrdenReemplazada(Exception):
    pass


@dataclass(frozen=True)
class Resumen:
    subtotal: Decimal
    descuentos: list  # [(tipo, %)] en el orden en que se aplican
    total: Decimal


def resumen(tour, pasajeros, bienvenida=None, regalo=None):
    """Precio × pasajeros con los descuentos aplicados en cascada (10 % y 15 % = 23,5 %)."""
    subtotal = tour.price_usd * pasajeros
    descuentos = [(tipo, pct) for tipo, pct in (
        ("bienvenida", bienvenida),
        ("beneficio", regalo.descuento_pct if regalo else None),
    ) if pct]
    total = subtotal
    for _, pct in descuentos:
        total = total * (100 - pct) / 100
    return Resumen(subtotal.quantize(CENTAVO), descuentos, total.quantize(CENTAVO, ROUND_HALF_UP))


def resumen_de(lead):
    return resumen(lead.tour, lead.numero_pasajeros, lead.descuento_bienvenida, lead.regalo)


def _tiene_cobro(lead):
    # Una captura en revisión ya movió dinero: su referencia pasa a ser la de la captura.
    en_revision = Q(estado_transaccion=Estado.PENDIENTE) & ~Q(token_referencia=F("orden_externa"))
    return lead.pagos.filter(Q(estado_transaccion__in=[Estado.APROBADA, Estado.REEMBOLSADA]) | en_revision).exists()


def pago_retomable(orden_id, tour_id):
    """Último pago en línea de la cotización de esa orden, si el viajero puede retomarlo (cerró la
    ventana de la pasarela o la tarjeta fue rechazada) en vez de crear otra cotización."""
    if not orden_id:
        return None
    pago = (
        PagoHito.objects.select_related("lead")
        .filter(
            orden_externa=orden_id,
            lead__tour_id=tour_id,
            lead__estado_embudo=LeadCotizacion.EstadoEmbudo.NUEVA,
            lead__created_at__gte=timezone.now() - VIGENCIA_ORDEN,
        )
        .first()
    )
    if pago is None or _tiene_cobro(pago.lead):
        return None
    return pago.lead.pagos.exclude(orden_externa="").select_related("lead__tour", "lead__regalo").first()


def _anular(previo, total):
    previo.estado_transaccion = Estado.FALLIDA
    previo.save(update_fields=["estado_transaccion"])
    crm_services.anotar_pago_en_linea(
        previo.lead, f"Orden {previo.orden_externa} anulada: el viajero cambió los datos (nuevo total ${total} {MONEDA})."
    )


def iniciar_pago(lead, pasarela, previo=None):
    """Debe llamarse dentro de la transacción que creó (o retomó) la cotización: si la pasarela
    falla, no queda ni la cotización ni el pago (ni se gasta el beneficio)."""
    total = resumen_de(lead).total
    if previo is not None:
        if (previo.pasarela, previo.estado_transaccion, previo.monto) == (pasarela.nombre, Estado.PENDIENTE, total):
            return previo, pasarela.retomar_orden(previo.orden_externa)
        if previo.estado_transaccion == Estado.PENDIENTE:
            _anular(previo, total)
    pago = PagoHito.objects.create(
        lead=lead,
        monto=total,
        moneda=MONEDA,
        tipo_pago=PagoHito.TipoPago.TOTALIDAD,
        pasarela=pasarela.nombre,
    )
    orden = pasarela.crear_orden(
        monto=total,
        moneda=MONEDA,
        # El sufijo evita que dos entornos con las mismas credenciales sandbox compartan referencia.
        referencia=f"pago-{pago.pk}-{uuid.uuid4().hex[:8]}",
        descripcion=f"{lead.tour.title} · {lead.numero_pasajeros} pax · {lead.fecha_estimada:%Y-%m-%d}",
    )
    pago.orden_externa = pago.token_referencia = orden.id
    pago.save(update_fields=["orden_externa", "token_referencia"])
    crm_services.anotar_pago_en_linea(
        lead, f"Pago en línea iniciado con {pasarela.nombre}: ${total} {MONEDA}, orden {orden.id}."
    )
    return pago, orden


def confirmar_pago(pasarela, orden_id):
    """Captura la orden y guarda el resultado. Idempotente: si ya estaba aprobado, no vuelve a cobrar."""
    with transaction.atomic():
        pago = (
            PagoHito.objects.select_for_update(of=("self",))
            .select_related("lead__tour")
            .filter(pasarela=pasarela.nombre, orden_externa=orden_id)
            .first()
        )
        if pago is None:
            raise PagoNoEncontrado(orden_id)
        if pago.estado_transaccion == Estado.APROBADA:
            return pago
        # Sin esto, aprobar una orden anulada en otra pestaña cobraría dos veces la misma cotización.
        if pago.lead.pagos.filter(pk__gt=pago.pk).exclude(orden_externa="").exists():
            raise OrdenReemplazada(orden_id)

        resultado = pasarela.capturar_orden(orden_id)
        if resultado.referencia:
            pago.token_referencia = resultado.referencia
        lead = pago.lead

        if resultado.estado == EstadoCaptura.APROBADA and (resultado.monto, resultado.moneda) != (pago.monto, pago.moneda):
            # No debería pasar (el monto lo fija la orden), pero si pasa, lo revisa una persona.
            logger.error("Pagos: el pago %s se cobró por %s %s y se esperaba %s %s.",
                         pago.pk, resultado.monto, resultado.moneda, pago.monto, pago.moneda)
            pago.save(update_fields=["token_referencia"])
            crm_services.anotar_pago_en_linea(
                lead, f"Revisar en {pasarela.nombre}: se cobró {resultado.monto} {resultado.moneda} "
                      f"y se esperaba ${pago.monto} {pago.moneda} (ref. {pago.token_referencia}).",
            )
            return pago

        pago.estado_transaccion = ESTADOS[resultado.estado]
        if pago.estado_transaccion == Estado.APROBADA:
            pago.fecha_pago = timezone.now()
        pago.save(update_fields=["estado_transaccion", "token_referencia", "fecha_pago"])

        if pago.estado_transaccion == Estado.APROBADA:
            texto = f"Pago aprobado: ${pago.monto} {pago.moneda} con {pasarela.nombre}, ref. {pago.token_referencia}."
        elif pago.estado_transaccion == Estado.PENDIENTE:
            texto = f"Pago en revisión en {pasarela.nombre}: ${pago.monto} {pago.moneda}, ref. {pago.token_referencia}."
        else:
            texto = f"Pago rechazado por {pasarela.nombre} (orden {orden_id}). El viajero puede intentar con otro medio."
            EventoComportamiento.objects.create(
                tipo_evento=EventoComportamiento.TipoEvento.PAGO_FALLIDO,
                lead=lead, tour=lead.tour, metadata={"pasarela": pasarela.nombre},
            )
        crm_services.anotar_pago_en_linea(lead, texto)
        return pago
