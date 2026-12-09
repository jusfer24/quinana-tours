from abc import ABC, abstractmethod
from datetime import datetime, time, timedelta

from django.utils import dateformat, timezone


# Patrón (Strategy): cada forma de partir el tiempo es una clase intercambiable; el panel elige una y la usa igual.
# Antes: tramos(desde, hasta, dias) con un if dias <= 90 (semanas) / else (meses); ver docs/patron-strategy.md
class Agrupacion(ABC):
    formato = ""  # cómo se escribe la etiqueta bajo cada columna: "3 nov" o "nov"

    # Template Method: el armado de la lista es común; las hijas solo dicen dónde empieza cada tramo y cuánto dura.
    def tramos(self, desde, hasta):
        """[(inicio, fin, etiqueta), ...] para el eje de la gráfica del inicio."""
        return [
            (inicio, self.siguiente(inicio), dateformat.format(inicio, self.formato))
            for inicio in self.inicios(desde, hasta)
        ]

    @abstractmethod
    def inicios(self, desde, hasta):
        """El comienzo de cada tramo, del más antiguo al más reciente."""

    @abstractmethod
    def siguiente(self, inicio):
        """Dónde termina el tramo que empieza en inicio (y empieza el siguiente)."""


class AgrupacionSemanal(Agrupacion):
    formato = "j M"

    def inicios(self, desde, hasta):
        # Se arranca el lunes de la semana de «desde» para que todas las columnas sean semanas completas.
        local = timezone.localtime(desde).date()
        lunes = local - timedelta(days=local.weekday())
        inicio = timezone.make_aware(datetime.combine(lunes, time.min))
        while inicio < hasta:
            yield inicio
            inicio = self.siguiente(inicio)

    def siguiente(self, inicio):
        return inicio + timedelta(days=7)


class AgrupacionMensual(Agrupacion):
    formato = "M"
    MESES = 12

    def inicios(self, desde, hasta):
        # Siempre los últimos 12 meses calendario, contando el mes en curso.
        local = timezone.localtime(hasta)
        for atras in range(self.MESES - 1, -1, -1):
            anio, mes = local.year, local.month - atras
            while mes <= 0:
                anio, mes = anio - 1, mes + 12
            yield timezone.make_aware(datetime(anio, mes, 1))

    def siguiente(self, inicio):
        anio, mes = (inicio.year + 1, 1) if inicio.month == 12 else (inicio.year, inicio.month + 1)
        return timezone.make_aware(datetime(anio, mes, 1))
