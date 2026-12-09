# Patrón Strategy (Estrategia)

Este documento explica cómo se aplicó el patrón **Strategy** en la gráfica del inicio del panel. Igual que los documentos de [SOLID](principios-solid-s.md), está escrito para que se entienda **sin saber programar**. El índice de todos los patrones está en [patrones-de-diseno.md](patrones-de-diseno.md).

> Lo que ve el usuario no cambió: la gráfica muestra las mismas columnas. Antes de borrar el código viejo se comparó el resultado del viejo y del nuevo en 801 combinaciones de fechas y períodos, y fueron idénticos.

---

## 1. ¿Qué es el patrón Strategy?

> **Cuando hay varias formas de hacer lo mismo, cada forma se pone en su propia clase, y quien la usa elige una sin saber cómo funciona por dentro.**

### Analogía: Google Maps

Le pides a Google Maps ir del hotel al Quilotoa. Te ofrece **a pie**, **en auto** o **en bus**.

- El **destino** es el mismo.
- Lo que cambia es **la estrategia** para llegar.
- Google Maps no tiene un único "superalgoritmo" lleno de `si es a pie… si es auto… si es bus…`. Tiene **un calculador por cada forma** y usa el que eliges.
- Si mañana agregan **bicicleta**, crean un calculador nuevo; los otros no se tocan.

### Las tres piezas del patrón

| Pieza | Qué es | En nuestro código |
|---|---|---|
| **Estrategia** (la forma común) | Lo que toda estrategia debe saber hacer | `Agrupacion` |
| **Estrategias concretas** | Cada forma distinta | `AgrupacionSemanal`, `AgrupacionMensual` |
| **Contexto** | Quien usa una estrategia sin saber cuál es | `PanelMetricas` |

---

## 2. Dónde se aplicó: la gráfica "Solicitudes" del inicio

En la página de inicio del panel hay una gráfica de columnas con las cotizaciones recibidas. Arriba se puede elegir el período: **30 días**, **90 días** o **12 meses**.

- Con 30 o 90 días, cada columna es **una semana** ("3 nov", "10 nov"…).
- Con 12 meses, cada columna es **un mes** ("nov", "dic"…).

A cada columna la llamamos **tramo**: un pedazo de tiempo con su inicio, su fin y su etiqueta.

### Antes

```python
# crm/metricas.py
def tramos(desde, hasta, dias):
    resultado = []
    if dias <= 90:
        # ... 7 líneas para armar semanas ...
    else:
        # ... 10 líneas para armar meses ...
    return resultado
```

Explicado:

- Una sola función hacía **dos trabajos distintos** separados por un `if`.
- La decisión "semanas o meses" estaba **escondida** en un número mágico: `dias <= 90`.
- Para agregar, por ejemplo, una vista **por día** o **por trimestre**, había que meter otro `elif` dentro de la misma función, y arriesgarse a romper las otras dos formas.
- No se podía probar "la forma semanal" por separado: siempre había que pasar por el `if`.

### Después

#### 1) La forma común: `Agrupacion` ([crm/agrupaciones.py](../src/Quinana.Api/apps/crm/agrupaciones.py))

```python
class Agrupacion(ABC):
    formato = ""

    def tramos(self, desde, hasta):
        return [
            (inicio, self.siguiente(inicio), dateformat.format(inicio, self.formato))
            for inicio in self.inicios(desde, hasta)
        ]

    @abstractmethod
    def inicios(self, desde, hasta): ...

    @abstractmethod
    def siguiente(self, inicio): ...
```

- `Agrupacion` es la **promesa** que cumple toda estrategia: "sé darte los `tramos` entre dos fechas".
- `tramos()` ya está escrito aquí y es **igual para todas**: para cada inicio, calcula dónde termina y le pone etiqueta.
- Las hijas solo tienen que responder dos preguntas (marcadas con `@abstractmethod`, es decir, **obligatorias**):
  - `inicios`: ¿dónde empieza cada columna?
  - `siguiente`: ¿dónde termina una columna (y empieza la siguiente)?
- `formato` es cómo se escribe la etiqueta: `"j M"` da "3 nov" y `"M"` da "nov".

> Detalle: dentro de la estrategia hay además un pequeño **Template Method** (ver [patron-template-method.md](patron-template-method.md)): la madre fija los pasos de `tramos()` y las hijas llenan los huecos.

#### 2) Las estrategias concretas

```python
class AgrupacionSemanal(Agrupacion):
    formato = "j M"

    def inicios(self, desde, hasta):
        # arranca el lunes de la semana de «desde»
        ...
        while inicio < hasta:
            yield inicio
            inicio = self.siguiente(inicio)

    def siguiente(self, inicio):
        return inicio + timedelta(days=7)
```

- Empieza el **lunes** para que todas las columnas sean semanas completas.
- `yield` entrega los inicios uno por uno, como quien va dictando una lista.
- `siguiente` suma 7 días.

```python
class AgrupacionMensual(Agrupacion):
    formato = "M"
    MESES = 12

    def inicios(self, desde, hasta):
        # el día 1 de cada uno de los últimos 12 meses, contando el actual
        ...

    def siguiente(self, inicio):
        # el día 1 del mes siguiente (si es diciembre, enero del año que viene)
        ...
```

#### 3) Cada período elige su estrategia ([crm/metricas.py](../src/Quinana.Api/apps/crm/metricas.py))

```python
AGRUPACION_POR_PERIODO = {
    "30": AgrupacionSemanal(),
    "90": AgrupacionSemanal(),
    "365": AgrupacionMensual(),
}
```

- Una tabla simple: "para 30 días, semanas; para 12 meses, meses". La regla que antes estaba escondida en `dias <= 90` ahora **se lee** a simple vista.

#### 4) El contexto la usa sin preguntar cuál es

```python
class PanelMetricas:
    def __init__(self, user, clave_periodo, mes=None):
        ...
        self.agrupacion = AGRUPACION_POR_PERIODO[self.clave_periodo]
        self.rangos = self.agrupacion.tramos(self.desde, self.ahora)
```

- El panel no tiene ningún `if`: le pide los tramos **a la estrategia que le tocó**. No sabe si son semanas o meses, y no le importa.

### Resumen

| Antes | Después |
|---|---|
| Una función con `if dias <= 90 / else` | Una clase por forma de agrupar |
| La regla escondida en un número | La tabla `AGRUPACION_POR_PERIODO` |
| Para agregar "por trimestre" se editaba la función | Se crea `AgrupacionTrimestral` y se agrega a la tabla |
| No se podía probar cada forma por separado | `AgrupacionTests` prueba cada estrategia sola |

---

## 3. Cómo agregar una estrategia nueva (ejemplo)

Si el equipo pide un período de **7 días con columnas por día**:

```python
class AgrupacionDiaria(Agrupacion):
    formato = "D j"   # "lun 3"

    def inicios(self, desde, hasta):
        ...

    def siguiente(self, inicio):
        return inicio + timedelta(days=1)
```

Y en `metricas.py` se agregan el período a `PERIODOS` y `"7": AgrupacionDiaria()` a `AGRUPACION_POR_PERIODO`. `PanelMetricas` **no se toca**.

---

## 4. Relación con SOLID

- **O (abierto/cerrado):** se agregan estrategias nuevas sin modificar el panel.
- **S (responsabilidad única):** cada clase sabe una sola forma de partir el tiempo.
- **L (sustitución):** cualquier `Agrupacion` sirve donde el panel espera una.

---

## 5. Tests

En [crm/tests.py](../src/Quinana.Api/apps/crm/tests.py), clase `AgrupacionTests`:

- La semanal empieza en lunes y cada tramo dura exactamente 7 días.
- La mensual devuelve 12 tramos y el último es el mes actual.
- El panel usa la semanal para 90 días y la mensual para 12 meses.
