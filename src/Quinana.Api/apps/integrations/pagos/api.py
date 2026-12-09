"""API del pago en línea para el sitio Astro («Pagar ahora» de los tours con pago_en_linea).

- GET  /api/pagos/config/                 Pasarela activa y su configuración pública (para el botón).
- POST /api/pagos/resumen/                Valida los datos y devuelve el total. No guarda nada.
- POST /api/pagos/ordenes/                Crea la cotización, el PagoHito PENDIENTE y la orden.
- POST /api/pagos/ordenes/<id>/captura/   Cobra la orden aprobada por el comprador.

Los datos son los mismos del formulario de cotización (SolicitudCotizacionSerializer) y se
protegen igual: CSRF, límite por IP y campo trampa. El total siempre se calcula aquí.
Ninguna vista sabe qué pasarela hay detrás: piden la de registro.obtener_pasarela().
"""

import logging

from django.db import transaction
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from crm.api import SolicitudCotizacionSerializer
from tours.models import bienvenida_pendiente

from . import services
from .exceptions import PagoConfigError, PagoError
from .registro import obtener_pasarela

logger = logging.getLogger(__name__)

NO_DISPONIBLE = "El pago en línea no está disponible en este momento. Solicita una cotización y te ayudamos."
ERROR_PASARELA = "No pudimos comunicarnos con la pasarela de pago. Inténtalo de nuevo en unos minutos."


class SolicitudPagoSerializer(SolicitudCotizacionSerializer):
    def validate_tour(self, tour):
        if not tour.se_puede_pagar_en_linea:
            raise serializers.ValidationError("Este tour no se puede pagar en línea: solicita una cotización.")
        return tour

    def validate(self, data):
        data = super().validate(data)
        entrega = data.get("regalo")
        if entrega and entrega.regalo.tour_id not in (None, data["tour"].pk):
            raise serializers.ValidationError({"regalo": "Ese beneficio es para otro tour."})
        usuario = self.context.get("usuario")
        data["resumen"] = services.resumen(
            data["tour"], data["pasajeros"],
            bienvenida=bienvenida_pendiente(usuario) if usuario else None,
            regalo=entrega.regalo if entrega else None,
        )
        if data["resumen"].total < services.CENTAVO:
            raise serializers.ValidationError("Con tus beneficios este tour queda sin costo: solicita una cotización.")
        return data


def _resumen_json(resumen):
    return {
        "subtotal": str(resumen.subtotal),
        "descuentos": [{"tipo": tipo, "porcentaje": pct} for tipo, pct in resumen.descuentos],
        "total": str(resumen.total),
        "moneda": services.MONEDA,
    }


def _no_disponible(exc):
    logger.warning("Pagos: pasarela no disponible (%s): %s", type(exc).__name__, exc)
    return Response({"detail": NO_DISPONIBLE}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class ConfigPagoView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        try:
            pasarela = obtener_pasarela()
        except PagoConfigError:
            return Response({"activa": False})
        return Response({
            "activa": True,
            "pasarela": pasarela.nombre,
            "moneda": services.MONEDA,
            "config": pasarela.config_publica(),
        })


@method_decorator(csrf_protect, name="dispatch")
class ResumenPagoView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = SolicitudPagoSerializer(data=request.data, context={"usuario": request.user})
        serializer.is_valid(raise_exception=True)
        return Response(_resumen_json(serializer.validated_data["resumen"]))


@method_decorator(csrf_protect, name="dispatch")
class OrdenPagoView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "pagos"

    def post(self, request):
        if request.data.get("website"):
            return Response({"detail": NO_DISPONIBLE}, status=status.HTTP_400_BAD_REQUEST)  # bot
        serializer = SolicitudPagoSerializer(data=request.data, context={"usuario": request.user})
        serializer.is_valid(raise_exception=True)
        try:
            pasarela = obtener_pasarela()
        except PagoConfigError as exc:
            return _no_disponible(exc)
        try:
            with transaction.atomic():
                lead = serializer.save()
                pago, orden = services.iniciar_pago(lead, pasarela)
        except PagoError as exc:
            logger.warning("Pagos: no se pudo crear la orden (%s): %s", type(exc).__name__, exc)
            return Response({"detail": ERROR_PASARELA}, status=status.HTTP_502_BAD_GATEWAY)
        return Response(
            {"orden": orden.id, "datos": orden.datos_cliente, **_resumen_json(serializer.validated_data["resumen"])},
            status=status.HTTP_201_CREATED,
        )


@method_decorator(csrf_protect, name="dispatch")
class CapturaPagoView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "pagos_captura"

    def post(self, request, orden_id):
        try:
            pasarela = obtener_pasarela()
        except PagoConfigError as exc:
            return _no_disponible(exc)
        try:
            pago = services.confirmar_pago(pasarela, orden_id)
        except services.PagoNoEncontrado:
            return Response({"detail": "No encontramos ese pago."}, status=status.HTTP_404_NOT_FOUND)
        except PagoError as exc:
            logger.warning("Pagos: no se pudo capturar la orden %s (%s): %s", orden_id, type(exc).__name__, exc)
            return Response({"detail": ERROR_PASARELA}, status=status.HTTP_502_BAD_GATEWAY)
        return Response({"estado": pago.estado_transaccion, "total": str(pago.monto), "moneda": pago.moneda})
