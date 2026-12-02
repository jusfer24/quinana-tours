import calendar
import math
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from statistics import median

from django.contrib.auth import get_user_model
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Max, Min, Q, Sum
from django.utils import dateformat, timezone

from tours.models import ActividadLead, LeadCotizacion


Estado = LeadCotizacion.EstadoEmbudo
Resultado = LeadCotizacion.ResultadoCierre

PERIODOS = {"30": ("30 días", 30), "90": ("90 días", 90), "365": ("12 meses", 365)}
PERIODO_INICIAL = "90"
META_RESPUESTA_HORAS = 24
DIAS_SIN_MOVIMIENTO = 5
DIAS_VIAJE_CERCANO = 30

VALOR = ExpressionWrapper(
    F("tour__price_usd") * F("numero_pasajeros"),
    output_field=DecimalField(max_digits=14, decimal_places=2),
)


def variacion(actual, anterior):
    if not anterior:
        return None
    return round((float(actual) - float(anterior)) / float(anterior) * 100)


def tope_redondo(valor, marcas=4):
    """Máximo "limpio" del eje Y (pasos de 1, 2 o 5 × 10^n: siempre enteros) y el paso."""
    if valor <= 0:
        return marcas, 1
    paso_crudo = valor / marcas
    potencia = 10 ** math.floor(math.log10(paso_crudo))
    for factor in (1, 2, 5, 10):
        paso = factor * potencia
        if paso * marcas >= valor:
            break
    if paso < 1:
        paso = 1
    return paso * marcas, paso


def usd(valor):
    """$12 450 (separador de miles con espacio fino, sin decimales)."""
    return "$" + f"{float(valor):,.0f}".replace(",", " ")


def columna_redondeada(x, y, ancho, alto, radio=4):
    if alto <= 0:
        return ""
    r = min(radio, alto, ancho / 2)
    return (
        f"M{x:.1f},{y + alto:.1f} V{y + r:.1f} Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f} "
        f"H{x + ancho - r:.1f} Q{x + ancho:.1f},{y:.1f} {x + ancho:.1f},{y + r:.1f} V{y + alto:.1f} Z"
    )


def columna_recta(x, y, ancho, alto):
    if alto <= 0:
        return ""
    return f"M{x:.1f},{y + alto:.1f} V{y:.1f} H{x + ancho:.1f} V{y + alto:.1f} Z"


def tramos(desde, hasta, dias):
    resultado = []
    if dias <= 90:
        local = timezone.localtime(desde).date()
        lunes = local - timedelta(days=local.weekday())
        inicio = timezone.make_aware(datetime.combine(lunes, time.min))
        while inicio < hasta:
            fin = inicio + timedelta(days=7)
            resultado.append((inicio, fin, dateformat.format(inicio, "j M")))
            inicio = fin
    else:
        local = timezone.localtime(hasta)
        anio, mes = local.year, local.month
        for i in range(11, -1, -1):
            a, m = anio, mes - i
            while m <= 0:
                a, m = a - 1, m + 12
            inicio = timezone.make_aware(datetime(a, m, 1))
            fin_a, fin_m = (a + 1, 1) if m == 12 else (a, m + 1)
            fin = timezone.make_aware(datetime(fin_a, fin_m, 1))
            resultado.append((inicio, fin, dateformat.format(inicio, "M")))
    return resultado


def grafica_solicitudes(leads, rangos):
    ancho, alto = 1040, 240
    izq, abajo, arriba = 34, 26, 12
    alto_plot = alto - abajo - arriba
    datos = []
    for inicio, fin, etiqueta in rangos:
        del_tramo = [lead for lead in leads if inicio <= lead["created_at"] < fin]
        ganadas = sum(1 for lead in del_tramo if lead["resultado_cierre"] == Resultado.GANADA)
        datos.append({"etiqueta": etiqueta, "total": len(del_tramo), "ganadas": ganadas,
                      "resto": len(del_tramo) - ganadas, "inicio": inicio})

    tope, paso = tope_redondo(max((d["total"] for d in datos), default=0))
    banda = (ancho - izq) / max(len(datos), 1)
    grosor = min(24, banda * 0.6)
    escala = alto_plot / tope
    base = arriba + alto_plot
    cada = max(1, math.ceil(len(datos) / 8))
    for i, d in enumerate(datos):
        x = izq + banda * i + (banda - grosor) / 2
        alto_g = d["ganadas"] * escala
        alto_r = d["resto"] * escala
        hueco = 2 if alto_g and alto_r else 0
        y_g = base - alto_g
        y_r = y_g - hueco - alto_r
        d["trazo_ganadas"] = (columna_recta if alto_r else columna_redondeada)(x, y_g, grosor, alto_g)
        d["trazo_resto"] = columna_redondeada(x, y_r, grosor, alto_r)
        d["x_etiqueta"] = x + grosor / 2
        d["mostrar_etiqueta"] = i % cada == 0 or i == len(datos) - 1
        d["hit_x"], d["hit_ancho"] = izq + banda * i, banda
        d["y_valor"] = (y_r if alto_r else y_g) - 6
    marcas = [{"valor": int(v) if float(v).is_integer() else v, "y": base - v * escala}
              for v in [paso * k for k in range(0, int(round(tope / paso)) + 1)]]
    pico = max(datos, key=lambda d: d["total"], default=None)
    return {
        "ancho": ancho, "alto": alto, "izq": izq, "base": base, "arriba": arriba, "alto_plot": alto_plot,
        "y_etiquetas": alto - 8, "datos": datos, "marcas": marcas,
        "pico": pico if pico and pico["total"] else None,
        "total": sum(d["total"] for d in datos), "ganadas": sum(d["ganadas"] for d in datos),
    }


def barras(filas, clave_valor="cantidad"):
    maximo = max((float(f[clave_valor]) for f in filas), default=0) or 1
    for fila in filas:
        fila["pct"] = round(float(fila[clave_valor]) / maximo * 100, 1)
    return filas


def sparkline(valores, ancho=120, alto=34):
    if len(valores) < 2:
        return None
    maximo = max(valores) or 1
    paso = ancho / (len(valores) - 1)
    puntos = [(i * paso, alto - 3 - (float(v) / float(maximo)) * (alto - 6)) for i, v in enumerate(valores)]
    return {
        "ancho": ancho, "alto": alto,
        "puntos": " ".join(f"{x:.1f},{y:.1f}" for x, y in puntos),
        "ultimo": {"x": puntos[-1][0], "y": puntos[-1][1]},
    }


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


def _ganado(queryset):
    return queryset.filter(resultado_cierre=Resultado.GANADA).aggregate(t=Sum("valor"))["t"] or Decimal(0)


def _conversion(cerradas):
    total = cerradas.count()
    return round(cerradas.filter(resultado_cierre=Resultado.GANADA).count() / total * 100) if total else None


def _kpi_recibidas(leads, desde, antes, solicitudes):
    recibidas = leads.filter(created_at__gte=desde).count()
    recibidas_antes = leads.filter(created_at__gte=antes, created_at__lt=desde).count()
    return {"valor": recibidas, "variacion": variacion(recibidas, recibidas_antes),
            "tendencia": sparkline([d["total"] for d in solicitudes["datos"]])}


def _kpi_ganado_y_conversion(leads, desde, antes, rangos):
    cerradas = leads.filter(estado_embudo=Estado.CERRADA, fecha_cierre__gte=desde)
    cerradas_antes = leads.filter(estado_embudo=Estado.CERRADA, fecha_cierre__gte=antes, fecha_cierre__lt=desde)
    ganado = _ganado(cerradas)
    n_ganadas = cerradas.filter(resultado_cierre=Resultado.GANADA).count()
    conversion, conversion_antes = _conversion(cerradas), _conversion(cerradas_antes)
    ganado_serie = [
        _ganado(leads.filter(fecha_cierre__gte=inicio, fecha_cierre__lt=fin)) for inicio, fin, _ in rangos
    ]
    return (
        {"valor": usd(ganado), "variacion": variacion(ganado, _ganado(cerradas_antes)),
         "ventas": n_ganadas, "tendencia": sparkline(ganado_serie)},
        {"valor": conversion, "ganadas": n_ganadas, "cerradas": cerradas.count(),
         "diferencia": None if conversion is None or conversion_antes is None else conversion - conversion_antes},
    )


def _kpi_respuesta(leads, desde):
    """De la solicitud a la primera acción de una persona del equipo."""
    primeras = (
        leads.filter(created_at__gte=desde)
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


def _por_destino(del_periodo):
    destinos = barras([
        {"etiqueta": f["tour__destination__name"], "cantidad": f["cantidad"], "total": f["total"] or 0}
        for f in del_periodo.values("tour__destination__name")
        .annotate(cantidad=Count("id"), total=Sum("valor")).order_by("-cantidad", "tour__destination__name")
    ])
    for fila in destinos:
        fila["total_txt"] = usd(fila["total"])
    return destinos


def _por_origen(del_periodo):
    return barras([
        {"etiqueta": f["origen_lead"] or "Sin dato", "cantidad": f["cantidad"]}
        for f in del_periodo.values("origen_lead").annotate(cantidad=Count("id")).order_by("-cantidad")
    ][:6])


def _avisos(leads, ahora, hoy):
    """Una cotización aparece una sola vez, con el aviso más grave."""
    abiertas = leads.exclude(estado_embudo=Estado.CERRADA).select_related("tour", "responsable").annotate(
        ultima=Max("actividades__fecha")
    )
    avisos, vistos = [], set()

    def avisar(lead, motivo, tipo):
        if lead.pk not in vistos:
            vistos.add(lead.pk)
            avisos.append({"lead": lead, "motivo": motivo, "tipo": tipo})

    sin_asignar = abiertas.filter(responsable__isnull=True, created_at__lt=ahora - timedelta(hours=24))
    for lead in sin_asignar.order_by("created_at"):
        horas_espera = int((ahora - lead.created_at).total_seconds() // 3600)
        texto = f"{horas_espera // 24} días" if horas_espera >= 48 else f"{horas_espera} h"
        avisar(lead, f"Sin responsable desde hace {texto}", "urgente")
    proximas = abiertas.filter(fecha_estimada__lte=hoy + timedelta(days=DIAS_VIAJE_CERCANO))
    for lead in proximas.order_by("fecha_estimada"):
        dias_viaje = (lead.fecha_estimada - hoy).days
        texto = "ya pasó la fecha" if dias_viaje < 0 else f"viaja en {dias_viaje} días"
        avisar(lead, f"Sigue abierta y {texto}", "urgente" if dias_viaje <= 14 else "atencion")
    quietas = abiertas.filter(ultima__lt=ahora - timedelta(days=DIAS_SIN_MOVIMIENTO))
    for lead in quietas.order_by("ultima"):
        avisar(lead, f"Sin movimiento hace {(ahora - lead.ultima).days} días", "atencion")
    return avisos


def _rendimiento_equipo(leads, desde, user):
    equipo = []
    for persona in get_user_model().objects.filter(is_staff=True, is_active=True):
        propias = leads.filter(responsable=persona)
        ganadas = propias.filter(resultado_cierre=Resultado.GANADA, fecha_cierre__gte=desde)
        fila = {
            "nombre": persona.get_full_name() or persona.get_username(),
            "es_yo": persona == user,
            "abiertas": propias.exclude(estado_embudo=Estado.CERRADA).count(),
            "ganadas": ganadas.count(),
            "ganado": _ganado(ganadas),
        }
        fila["ganado_txt"] = usd(fila["ganado"])
        if fila["abiertas"] or fila["ganadas"]:
            equipo.append(fila)
    equipo.sort(key=lambda f: (-float(f["ganado"]), -f["abiertas"]))
    return equipo


# Clean Code: antes era una sola función de 130 líneas; ahora cada bloque del tablero tiene su función con nombre propio.
def panel(user, clave_periodo, mes=None):
    clave_periodo = clave_periodo if clave_periodo in PERIODOS else PERIODO_INICIAL
    etiqueta_periodo, dias = PERIODOS[clave_periodo]
    ahora = timezone.now()
    hoy = timezone.localdate()
    desde = ahora - timedelta(days=dias)
    antes = desde - timedelta(days=dias)
    leads = LeadCotizacion.objects.annotate(valor=VALOR)
    del_periodo = leads.filter(created_at__gte=desde)

    rangos = tramos(desde, ahora, dias)
    solicitudes = grafica_solicitudes(
        list(leads.filter(created_at__gte=rangos[0][0]).values("created_at", "resultado_cierre")), rangos
    )
    ganado, conversion = _kpi_ganado_y_conversion(leads, desde, antes, rangos)
    avisos = _avisos(leads, ahora, hoy)

    return {
        "periodo": {"clave": clave_periodo, "etiqueta": etiqueta_periodo, "opciones": PERIODOS},
        "kpi": {
            "recibidas": _kpi_recibidas(leads, desde, antes, solicitudes),
            "ganado": ganado,
            "conversion": conversion,
            "respuesta": _kpi_respuesta(leads, desde),
        },
        "solicitudes": solicitudes,
        "destinos": _por_destino(del_periodo),
        "origenes": _por_origen(del_periodo),
        "avisos": avisos[:7],
        "avisos_total": len(avisos),
        "viajes": calendario_viajes(mes, hoy),
        "equipo": _rendimiento_equipo(leads, desde, user),
    }
