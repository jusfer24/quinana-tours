from abc import ABC, abstractmethod
from datetime import timedelta

DIAS_SIN_MOVIMIENTO = 5
DIAS_VIAJE_CERCANO = 30


# SOLID (O): un aviso nuevo es una subclase más; se registra sola y PanelMetricas no se modifica.
# Antes: las tres reglas iban escritas una tras otra dentro de PanelMetricas._avisos(); ver docs/principios-solid-o.md (O.2).
class ReglaAviso(ABC):
    orden = 0  # qué tan grave es: menor = más grave; una cotización solo muestra su aviso más grave
    _registradas = []  # la lista de asistencia de reglas

    def __init_subclass__(cls, **kwargs):  # se ejecuta solo, al crear cada regla hija…
        super().__init_subclass__(**kwargs)
        ReglaAviso._registradas.append(cls)  # …y la apunta en la lista

    @classmethod
    def todas(cls, ahora, hoy):  # todas las reglas, ordenadas de más a menos grave
        return [regla(ahora, hoy) for regla in sorted(cls._registradas, key=lambda r: r.orden)]

    def __init__(self, ahora, hoy):  # cada regla sabe qué hora es y qué día es hoy
        self.ahora = ahora
        self.hoy = hoy

    @abstractmethod
    def candidatos(self, abiertas):  # OBLIGATORIO: ¿qué cotizaciones cumplen la regla?
        """Las cotizaciones abiertas que cumplen la regla, en el orden en que se muestran."""

    @abstractmethod
    def describir(self, lead):  # OBLIGATORIO: ¿qué texto y qué tipo de aviso muestro?
        """Devuelve (motivo, tipo), donde tipo es «urgente» o «atencion»."""


class AvisoSinResponsable(ReglaAviso):
    orden = 1  # la más grave

    def candidatos(self, abiertas):
        limite = self.ahora - timedelta(hours=24)  # "hace 24 horas"
        # sin responsable y creada antes de ese momento; las que más esperan, primero
        return abiertas.filter(responsable__isnull=True, created_at__lt=limite).order_by("created_at")

    def describir(self, lead):
        horas = int((self.ahora - lead.created_at).total_seconds() // 3600)  # horas esperando
        texto = f"{horas // 24} días" if horas >= 48 else f"{horas} h"  # "3 días" o "30 h"
        return f"Sin responsable desde hace {texto}", "urgente"


class AvisoViajeCercano(ReglaAviso):
    orden = 2

    def candidatos(self, abiertas):
        limite = self.hoy + timedelta(days=DIAS_VIAJE_CERCANO)  # dentro de 30 días
        return abiertas.filter(fecha_estimada__lte=limite).order_by("fecha_estimada")

    def describir(self, lead):
        dias = (lead.fecha_estimada - self.hoy).days  # cuántos días faltan para el viaje
        texto = "ya pasó la fecha" if dias < 0 else f"viaja en {dias} días"
        return f"Sigue abierta y {texto}", "urgente" if dias <= 14 else "atencion"


class AvisoSinMovimiento(ReglaAviso):
    """Necesita que las cotizaciones traigan la anotación «ultima» (fecha de su última actividad)."""

    orden = 3

    def candidatos(self, abiertas):
        limite = self.ahora - timedelta(days=DIAS_SIN_MOVIMIENTO)  # hace 5 días
        return abiertas.filter(ultima__lt=limite).order_by("ultima")  # última actividad antes de eso

    def describir(self, lead):
        return f"Sin movimiento hace {(self.ahora - lead.ultima).days} días", "atencion"
