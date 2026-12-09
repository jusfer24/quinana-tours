import math
from abc import ABC, abstractmethod


# SOLID (S): estas clases solo dibujan; no consultan la base ni saben qué es una cotización ganada.
# Antes: sparkline(), barras() y grafica_solicitudes() vivían en metricas.py junto a las consultas; ver docs/principios-solid-s.md (S.2).
class Grafica(ABC):
    @abstractmethod
    def dibujar(self):  # OBLIGATORIO: toda gráfica sabe dibujarse y todas se usan igual
        """Devuelve lo que la plantilla necesita para pintar la gráfica, o None si no hay datos suficientes."""

    @staticmethod
    def tope_redondo(valor, marcas=4):  # herramienta compartida: si el máximo es 17, el eje llega a 20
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


class GraficaColumnas(Grafica):
    """Columnas apiladas por tramo: «ganadas» abajo y «resto» encima."""

    ANCHO, ALTO = 1040, 240  # tamaño del dibujo en píxeles
    IZQ, ABAJO, ARRIBA = 34, 26, 12  # márgenes para los números del eje y las etiquetas

    def __init__(self, tramos):
        self.tramos = tramos  # ya contados: [{"etiqueta": "3 nov", "total": 8, "ganadas": 3, "resto": 5}, ...]

    @staticmethod
    def columna_redondeada(x, y, ancho, alto, radio=4):  # trazo SVG con las esquinas de arriba redondeadas
        if alto <= 0:
            return ""
        r = min(radio, alto, ancho / 2)
        return (
            f"M{x:.1f},{y + alto:.1f} V{y + r:.1f} Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f} "
            f"H{x + ancho - r:.1f} Q{x + ancho:.1f},{y:.1f} {x + ancho:.1f},{y + r:.1f} V{y + alto:.1f} Z"
        )

    @staticmethod
    def columna_recta(x, y, ancho, alto):  # trazo SVG rectangular (la parte de abajo cuando tiene algo encima)
        if alto <= 0:
            return ""
        return f"M{x:.1f},{y + alto:.1f} V{y:.1f} H{x + ancho:.1f} V{y + alto:.1f} Z"

    def dibujar(self):
        datos = self.tramos
        alto_plot = self.ALTO - self.ABAJO - self.ARRIBA
        tope, paso = self.tope_redondo(max((d["total"] for d in datos), default=0))
        banda = (self.ANCHO - self.IZQ) / max(len(datos), 1)
        grosor = min(24, banda * 0.6)
        escala = alto_plot / tope
        base = self.ARRIBA + alto_plot
        cada = max(1, math.ceil(len(datos) / 8))
        for i, d in enumerate(datos):
            x = self.IZQ + banda * i + (banda - grosor) / 2
            alto_g = d["ganadas"] * escala
            alto_r = d["resto"] * escala
            hueco = 2 if alto_g and alto_r else 0
            y_g = base - alto_g
            y_r = y_g - hueco - alto_r
            d["trazo_ganadas"] = (self.columna_recta if alto_r else self.columna_redondeada)(x, y_g, grosor, alto_g)
            d["trazo_resto"] = self.columna_redondeada(x, y_r, grosor, alto_r)
            d["x_etiqueta"] = x + grosor / 2
            d["mostrar_etiqueta"] = i % cada == 0 or i == len(datos) - 1
            d["hit_x"], d["hit_ancho"] = self.IZQ + banda * i, banda
            d["y_valor"] = (y_r if alto_r else y_g) - 6
        marcas = [{"valor": int(v) if float(v).is_integer() else v, "y": base - v * escala}
                  for v in [paso * k for k in range(0, int(round(tope / paso)) + 1)]]
        pico = max(datos, key=lambda d: d["total"], default=None)
        return {
            "ancho": self.ANCHO, "alto": self.ALTO, "izq": self.IZQ, "base": base, "arriba": self.ARRIBA,
            "alto_plot": alto_plot, "y_etiquetas": self.ALTO - 8, "datos": datos, "marcas": marcas,
            "pico": pico if pico and pico["total"] else None,
            "total": sum(d["total"] for d in datos), "ganadas": sum(d["ganadas"] for d in datos),
        }


class Sparkline(Grafica):  # la línea pequeña de tendencia de las tarjetas de KPI
    def __init__(self, valores, ancho=120, alto=34):
        self.valores, self.ancho, self.alto = valores, ancho, alto

    def dibujar(self):
        if len(self.valores) < 2:  # con un solo punto no se puede trazar una línea
            return None
        maximo = max(self.valores) or 1
        paso = self.ancho / (len(self.valores) - 1)
        puntos = [
            (i * paso, self.alto - 3 - (float(v) / float(maximo)) * (self.alto - 6))
            for i, v in enumerate(self.valores)
        ]
        return {
            "ancho": self.ancho, "alto": self.alto,
            "puntos": " ".join(f"{x:.1f},{y:.1f}" for x, y in puntos),
            "ultimo": {"x": puntos[-1][0], "y": puntos[-1][1]},
        }


class GraficaBarras(Grafica):
    """Barras horizontales: a cada fila le agrega su porcentaje respecto a la mayor."""

    def __init__(self, filas, clave_valor="cantidad"):
        self.filas, self.clave_valor = filas, clave_valor

    def dibujar(self):  # si Galápagos tiene 10 y Quito 5: Galápagos ocupa el 100 % y Quito el 50 %
        maximo = max((float(f[self.clave_valor]) for f in self.filas), default=0) or 1
        for fila in self.filas:
            fila["pct"] = round(float(fila[self.clave_valor]) / maximo * 100, 1)
        return self.filas
