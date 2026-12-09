from abc import ABC, abstractmethod
from functools import reduce
from operator import or_

from django.db.models import Q


# Patrón (Specification): cada filtro de una lista es un objeto que sabe qué condición pide; el formulario solo los enumera.
# Antes: filtrar() en cada formulario era una fila de «if data[...]: queryset = queryset.filter(...)»; ver docs/patron-specification.md
class Criterio(ABC):
    def __init__(self, campo):
        self.campo = campo  # el campo del formulario que se lee, p. ej. "estado"

    def activo(self, valor):  # gancho: por defecto, un campo vacío no filtra
        return bool(valor)

    @abstractmethod
    def condicion(self, valor, usuario):
        """OBLIGATORIO: la condición (un Q de Django) que deben cumplir las filas para pasar el filtro."""

    def aplicar(self, queryset, datos, usuario=None):
        valor = datos.get(self.campo)
        if not self.activo(valor):
            return queryset
        return queryset.filter(self.condicion(valor, usuario))


class Igual(Criterio):
    """«destino = Andes». lookup permite otro nombre o comparación: "fecha_estimada__gte"."""

    def __init__(self, campo, lookup=None):
        super().__init__(campo)
        self.lookup = lookup or campo

    def condicion(self, valor, usuario):
        return Q(**{self.lookup: valor})


class Contiene(Criterio):
    """El buscador: el texto aparece en cualquiera de las columnas (sin importar mayúsculas)."""

    def __init__(self, campo, *columnas):
        super().__init__(campo)
        self.columnas = columnas

    def condicion(self, valor, usuario):
        return reduce(or_, (Q(**{f"{columna}__icontains": valor}) for columna in self.columnas))


class Opciones(Criterio):
    """Un desplegable donde cada opción especial tiene su propia condición; el resto se compara con «resto»."""

    def __init__(self, campo, opciones, resto=None):
        super().__init__(campo)
        self.opciones = opciones  # valor → Q, o una función usuario → Q si depende de quién mira
        self.resto = resto  # lookup para los valores normales (p. ej. un id); None = solo valen las opciones

    def activo(self, valor):
        return valor in self.opciones or bool(self.resto and valor)

    def condicion(self, valor, usuario):
        opcion = self.opciones.get(valor)
        if opcion is None:
            return Q(**{self.resto: valor})
        return opcion(usuario) if callable(opcion) else opcion


class FiltroPorCriteriosMixin:
    """Para formularios de filtro: declaran criterios = [...] y este bucle los aplica en orden."""

    criterios = []

    def aplicar_criterios(self, queryset, usuario=None):
        for criterio in self.criterios:  # cada uno decide solo si le toca filtrar
            queryset = criterio.aplicar(queryset, self.cleaned_data, usuario)
        return queryset
