import calendar
from datetime import date, timedelta
from decimal import Decimal
from statistics import median

from django.contrib.auth import get_user_model
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Max, Min, Q, Sum
from django.utils import timezone

from tours.models import ActividadLead, LeadCotizacion

from .agrupaciones import AgrupacionMensual, AgrupacionSemanal
from .avisos import ReglaAviso
from .graficas import GraficaBarras, GraficaColumnas, Sparkline


Estado = LeadCotizacion.EstadoEmbudo
Resultado = LeadCotizacion.ResultadoCierre

PERIODOS = {"30": ("30 días", 30), "90": ("90 días", 90), "365": ("12 meses", 365)}
PERIODO_INICIAL = "90"
# Patrón (Strategy): cada período elige su estrategia; un período nuevo se agrega aquí sin tocar el panel.
AGRUPACION_POR_PERIODO = {"30": AgrupacionSemanal(), "90": AgrupacionSemanal(), "365": AgrupacionMensual()}
META_RESPUESTA_HORAS = 24

VALOR = ExpressionWrapper(
    F("tour__price_usd") * F("numero_pasajeros"),
    output_field=DecimalField(max_digits=14, decimal_places=2),
)


def variacion(actual, anterior):
    if not anterior:
        return None
    return round((float(actual) - float(anterior)) / float(anterior) * 100)


def usd(valor):
    """$12 450 (separador de miles con espacio fino, sin decimales)."""
    return "$" + f"{float(valor):,.0f}".replace(",", " ")


DIAS_SEMANA = ["L", "M", "M", "J", "V", "S", "D"]


def mes_de(texto, hoy):
    try:
        anio, mes = (int(x) for x in (texto or "").split("-"))
        return date(anio, mes, 1)
    except ValueError:
        return hoy.replace(day=1)


def calendario_viajes(mes_texto, hoy):
    """Un viaje ocupa de la salida a salida + duración - 1."""
    inicio = mes_de(mes_texto, hoy)
    ultimo = date(inicio.year, inicio.month, calendar.monthrange(inicio.year, inicio.month)[1])
    semanas = calendar.Calendar(firstweekday=0).monthdatescalendar(inicio.year, inicio.month)
    primero_vista, ultimo_vista = semanas[0][0], semanas[-1][-1]

    # Incluye los que salieron antes y siguen en ruta.
    ganadas = (
        LeadCotizacion.objects.filter(
            resultado_cierre=Resultado.GANADA,
            fecha_estimada__lte=ultimo_vista,
            fecha_estimada__gte=primero_vista - timedelta(days=60),
        )
        .select_related("tour")
        .order_by("fecha_estimada", "nombre_cliente")
    )
    salidas, en_ruta = {}, {}
    for lead in ganadas:
        dias = max(lead.tour.duration_days, 1)
        fin = lead.fecha_estimada + timedelta(days=dias - 1)
        if fin < primero_vista:
            continue
        salidas.setdefault(lead.fecha_estimada, []).append(lead)
        for n in range(dias):
            en_ruta.setdefault(lead.fecha_estimada + timedelta(days=n), set()).add(lead.pk)

    def limpio(texto):  # el tooltip separa filas con ";" y columnas con "|"
        return str(texto).replace(";", ",").replace("|", "/")

    filas = []
    for semana in semanas:
        fila = []
        for dia in semana:
            del_dia = salidas.get(dia, [])
            fila.append({
                "fecha": dia,
                "del_mes": dia.month == inicio.month,
                "hoy": dia == hoy,
                "pasado": dia < hoy,
                "salidas": len(del_dia),
                "en_ruta": len(en_ruta.get(dia, ())),
                "chips": [
                    {"pk": lead.pk, "texto": f"{lead.nombre_cliente.split()[0]} · {lead.numero_pasajeros} pax"}
                    for lead in del_dia[:2]
                ],
                "mas": max(len(del_dia) - 2, 0),
                "tip": ";".join(
                    f"{lead.numero_pasajeros} pax|{limpio(lead.nombre_cliente)} · {limpio(lead.tour)}"
                    for lead in del_dia
                ),
            })
        filas.append(fila)

    anterior = (inicio - timedelta(days=1)).replace(day=1)
    siguiente = ultimo + timedelta(days=1)
    del_mes = [lead for dia, leads in sorted(salidas.items()) if dia.month == inicio.month
               and dia.year == inicio.year for lead in leads]
    return {
        "mes": inicio,
        "semanas": filas,
        "dias_semana": DIAS_SEMANA,
        "anterior": anterior.strftime("%Y-%m"),
        "siguiente": siguiente.strftime("%Y-%m"),
        "es_mes_actual": inicio == hoy.replace(day=1),
        "salidas_mes": del_mes,
        "pasajeros_mes": sum(lead.numero_pasajeros for lead in del_mes),
    }


# SOLID (S): calcula los números del tablero; cómo se dibujan es cosa de graficas.py.
# Antes: panel() y funciones _kpi_* sueltas que recibían los mismos parámetros; ver docs/principios-solid-s.md (S.2).
class PanelMetricas:
    # Lo que los métodos necesitan se calcula UNA vez aquí; antes cada función lo recibía por parámetro.
    def __init__(self, user, clave_periodo, mes=None):
        self.user = user
        self.mes = mes
        self.clave_periodo = clave_periodo if clave_periodo in PERIODOS else PERIODO_INICIAL  # "30", "90" o "365"
        self.etiqueta_periodo, dias = PERIODOS[self.clave_periodo]
        self.ahora = timezone.now()
        self.hoy = timezone.localdate()
        self.desde = self.ahora - timedelta(days=dias)  # inicio del período
        self.antes = self.desde - timedelta(days=dias)  # inicio del período anterior, para comparar
        self.leads = LeadCotizacion.objects.annotate(valor=VALOR)  # todas las cotizaciones con su valor
        self.del_periodo = self.leads.filter(created_at__gte=self.desde)  # solo las del período elegido
        # El panel no pregunta si son semanas o meses: le pide los tramos a la estrategia del período.
        self.agrupacion = AGRUPACION_POR_PERIODO[self.clave_periodo]
        self.rangos = self.agrupacion.tramos(self.desde, self.ahora)  # las semanas o meses del eje de la gráfica

    def contexto(self):  # junta todo en la ficha que usa la página del panel
        # el contador (_solicitudes_por_tramo) cuenta y el dibujante (GraficaColumnas) dibuja
        solicitudes = GraficaColumnas(self._solicitudes_por_tramo()).dibujar()
        ganado, conversion = self._kpi_ganado_y_conversion()
        avisos = self._avisos()
        return {
            "periodo": {"clave": self.clave_periodo, "etiqueta": self.etiqueta_periodo, "opciones": PERIODOS},
            "kpi": {
                "recibidas": self._kpi_recibidas(solicitudes),
                "ganado": ganado,
                "conversion": conversion,
                "respuesta": self._kpi_respuesta(),
            },
            "solicitudes": solicitudes,
            "destinos": self._por_destino(),
            "origenes": self._por_origen(),
            "avisos": avisos[:7],
            "avisos_total": len(avisos),
            "viajes": calendario_viajes(self.mes, self.hoy),
            "equipo": self._rendimiento_equipo(),
        }

    def _solicitudes_por_tramo(self):
        leads = list(
            self.leads.filter(created_at__gte=self.rangos[0][0]).values("created_at", "resultado_cierre")
        )
        datos = []
        for inicio, fin, etiqueta in self.rangos:
            del_tramo = [lead for lead in leads if inicio <= lead["created_at"] < fin]
            ganadas = sum(1 for lead in del_tramo if lead["resultado_cierre"] == Resultado.GANADA)
            datos.append({"etiqueta": etiqueta, "total": len(del_tramo), "ganadas": ganadas,
                          "resto": len(del_tramo) - ganadas, "inicio": inicio})
        return datos

    @staticmethod
    def _ganado(queryset):
        return queryset.filter(resultado_cierre=Resultado.GANADA).aggregate(t=Sum("valor"))["t"] or Decimal(0)

    @staticmethod
    def _conversion(cerradas):
        total = cerradas.count()
        return round(cerradas.filter(resultado_cierre=Resultado.GANADA).count() / total * 100) if total else None

    def _kpi_recibidas(self, solicitudes):
        recibidas = self.leads.filter(created_at__gte=self.desde).count()
        recibidas_antes = self.leads.filter(created_at__gte=self.antes, created_at__lt=self.desde).count()
        return {"valor": recibidas, "variacion": variacion(recibidas, recibidas_antes),
                "tendencia": Sparkline([d["total"] for d in solicitudes["datos"]]).dibujar()}

    def _kpi_ganado_y_conversion(self):
        leads, desde, antes = self.leads, self.desde, self.antes
        cerradas = leads.filter(estado_embudo=Estado.CERRADA, fecha_cierre__gte=desde)
        cerradas_antes = leads.filter(estado_embudo=Estado.CERRADA, fecha_cierre__gte=antes, fecha_cierre__lt=desde)
        ganado = self._ganado(cerradas)
        n_ganadas = cerradas.filter(resultado_cierre=Resultado.GANADA).count()
        conversion, conversion_antes = self._conversion(cerradas), self._conversion(cerradas_antes)
        ganado_serie = [
            self._ganado(leads.filter(fecha_cierre__gte=inicio, fecha_cierre__lt=fin)) for inicio, fin, _ in self.rangos
        ]
        return (
            {"valor": usd(ganado), "variacion": variacion(ganado, self._ganado(cerradas_antes)),
             "ventas": n_ganadas, "tendencia": Sparkline(ganado_serie).dibujar()},
            {"valor": conversion, "ganadas": n_ganadas, "cerradas": cerradas.count(),
             "diferencia": None if conversion is None or conversion_antes is None else conversion - conversion_antes},
        )

    def _kpi_respuesta(self):
        """De la solicitud a la primera acción de una persona del equipo."""
        primeras = (
            self.leads.filter(created_at__gte=self.desde)
            .annotate(primera=Min("actividades__fecha", filter=Q(actividades__autor__isnull=False)
                                  & ~Q(actividades__tipo=ActividadLead.Tipo.CREACION)))
            .values_list("created_at", "primera")
        )
        horas = [(p - c).total_seconds() / 3600 for c, p in primeras if p]
        mediana = median(horas) if horas else None
        a_tiempo = sum(1 for h in horas if h <= META_RESPUESTA_HORAS)
        return {
            "horas": None if mediana is None else (round(mediana) if mediana >= 1 else "<1"),
            "meta": META_RESPUESTA_HORAS,
            "pct_a_tiempo": round(a_tiempo / len(primeras) * 100) if primeras else None,
            "sin_respuesta": sum(1 for _, p in primeras if not p),
            "cumple": mediana is not None and mediana <= META_RESPUESTA_HORAS,
            "medidor": None if mediana is None else min(round(mediana / (META_RESPUESTA_HORAS * 2) * 100), 100),
        }

    def _por_destino(self):
        destinos = GraficaBarras([
            {"etiqueta": f["tour__destination__name"], "cantidad": f["cantidad"], "total": f["total"] or 0}
            for f in self.del_periodo.values("tour__destination__name")
            .annotate(cantidad=Count("id"), total=Sum("valor")).order_by("-cantidad", "tour__destination__name")
        ]).dibujar()
        for fila in destinos:
            fila["total_txt"] = usd(fila["total"])
        return destinos

    def _por_origen(self):
        return GraficaBarras([
            {"etiqueta": f["origen_lead"] or "Sin dato", "cantidad": f["cantidad"]}
            for f in self.del_periodo.values("origen_lead").annotate(cantidad=Count("id")).order_by("-cantidad")
        ][:6]).dibujar()

    def _avisos(self):
        """Una cotización aparece una sola vez, con el aviso más grave."""
        abiertas = self.leads.exclude(estado_embudo=Estado.CERRADA).select_related("tour", "responsable").annotate(
            ultima=Max("actividades__fecha")
        )
        avisos, vistos = [], set()
        for regla in ReglaAviso.todas(self.ahora, self.hoy):  # 1. cada regla, de la más grave a la menos
            for lead in regla.candidatos(abiertas):  # 2. cada cotización que la cumple
                if lead.pk not in vistos:  # 3. si no salió ya con un aviso más grave…
                    vistos.add(lead.pk)
                    motivo, tipo = regla.describir(lead)  # 4. …la regla dice qué mostrar
                    avisos.append({"lead": lead, "motivo": motivo, "tipo": tipo})
        return avisos

    def _rendimiento_equipo(self):
        equipo = []
        for persona in get_user_model().objects.filter(is_staff=True, is_active=True):
            propias = self.leads.filter(responsable=persona)
            ganadas = propias.filter(resultado_cierre=Resultado.GANADA, fecha_cierre__gte=self.desde)
            fila = {
                "nombre": persona.get_full_name() or persona.get_username(),
                "es_yo": persona == self.user,
                "abiertas": propias.exclude(estado_embudo=Estado.CERRADA).count(),
                "ganadas": ganadas.count(),
                "ganado": self._ganado(ganadas),
            }
            fila["ganado_txt"] = usd(fila["ganado"])
            if fila["abiertas"] or fila["ganadas"]:
                equipo.append(fila)
        equipo.sort(key=lambda f: (-float(f["ganado"]), -f["abiertas"]))
        return equipo
