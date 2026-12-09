# Patrón Specification (Especificación)

Este documento explica el patrón **Specification**, aplicado a los filtros de las tres listas del panel: **cotizaciones**, **tours** y **clientes**. Está escrito para que se entienda **sin saber programar**. El índice de todos los patrones está en [patrones-de-diseno.md](patrones-de-diseno.md).

> Lo que ve el usuario no cambió: los filtros devuelven exactamente lo mismo. Antes de dar el cambio por bueno se comparó la consulta a la base de datos que genera el código viejo con la del nuevo en **934 combinaciones de filtros**, y fueron idénticas letra por letra.

---

## 1. ¿Qué es el patrón Specification?

> **Cada regla para elegir datos es un objeto independiente. Las reglas se combinan entre sí sin saber unas de otras.**

Specification no es uno de los 23 patrones del libro *Gang of Four*. Viene del libro *Domain-Driven Design* (Eric Evans y Martin Fowler, 2003) y es muy usado para búsquedas y filtros.

### Analogía: los filtros de una tienda online

Buscas zapatillas y marcas:

- ☑ Talla 42
- ☑ Color azul
- ☑ Menos de $80

Cada casilla es **una regla independiente**. La tienda no tiene un programa gigante que diga "si talla y color y precio…". Tiene **una regla por casilla**, y aplica las que marcaste, una tras otra. Si mañana agregan "☑ Envío gratis", es una regla más, y las demás no cambian.

### Las piezas del patrón

| Pieza | Qué es | En nuestro código |
|---|---|---|
| **Especificación** (la forma común) | Toda regla sabe decir qué condición pide | `Criterio` |
| **Especificaciones concretas** | Tipos de regla reutilizables | `Igual`, `Contiene`, `Opciones` |
| **Quien las combina** | Aplica las reglas una tras otra | `FiltroPorCriteriosMixin` |

---

## 2. Conceptos previos

- **queryset:** la "pregunta" que Django le va a hacer a la base de datos. `queryset.filter(...)` le agrega una condición: "y además, que cumplan esto".
- **Q:** una **condición** de Django guardada en una cajita, para usarla después. `Q(publicado=True)` es "que esté publicado". Se pueden combinar: `Q(a) | Q(b)` es "a **o** b", y `~Q(a)` es "**no** a".
- **cleaned_data:** lo que el usuario eligió en los filtros, ya revisado por el formulario.

---

## 3. Antes

Cada formulario de filtros tenía un método `filtrar()` con una fila de `if`. Así era el de cotizaciones:

```python
def filtrar(self, queryset, user):
    if not self.is_valid():
        return queryset
    data = self.cleaned_data
    if data["q"]:
        queryset = queryset.filter(Q(nombre_cliente__icontains=data["q"]) | Q(email_cliente__icontains=data["q"]))
    if data["estado"] == "abiertas":
        queryset = queryset.exclude(estado_embudo=Estado.CERRADA)
    elif data["estado"]:
        queryset = queryset.filter(estado_embudo=data["estado"])
    if data["responsable"] == "yo":
        queryset = queryset.filter(responsable=user)
    elif data["responsable"] == "sin":
        queryset = queryset.filter(responsable__isnull=True)
    elif data["responsable"]:
        queryset = queryset.filter(responsable_id=data["responsable"])
    if data["tour"]:
        queryset = queryset.filter(tour=data["tour"])
    if data["desde"]:
        queryset = queryset.filter(fecha_estimada__gte=data["desde"])
    if data["hasta"]:
        queryset = queryset.filter(fecha_estimada__lte=data["hasta"])
    return queryset
```

Los de tours y clientes tenían la misma forma. Entre los tres sumaban **22 condiciones `if`/`elif`**.

**El problema:**

- La misma idea se repetía una y otra vez: "si eligieron algo en este campo, filtra por él". Solo cambiaban los nombres.
- Para saber qué filtra una lista había que **leer todo el método** y seguir los `if`.
- Un filtro nuevo eran 2 o 3 líneas más de `if`, con el riesgo de escribir mal el nombre en una de ellas.

---

## 4. Después

### 4.1) La forma común: `Criterio` ([crm/criterios.py](../src/Quinana.Api/apps/crm/criterios.py))

```python
class Criterio(ABC):
    def __init__(self, campo):
        self.campo = campo

    def activo(self, valor):
        return bool(valor)

    @abstractmethod
    def condicion(self, valor, usuario):
        """La condición (un Q) que deben cumplir las filas."""

    def aplicar(self, queryset, datos, usuario=None):
        valor = datos.get(self.campo)
        if not self.activo(valor):
            return queryset
        return queryset.filter(self.condicion(valor, usuario))
```

- `campo`: qué casilla del formulario lee este criterio, por ejemplo `"estado"`.
- `activo(valor)`: "¿me toca filtrar?". Por defecto, **sí si el usuario eligió algo**; si dejó el campo vacío, no se filtra.
- `condicion(...)`: **obligatoria**. Cada tipo de criterio dice qué condición pide.
- `aplicar(...)`: los pasos son siempre los mismos (un pequeño [Template Method](patron-template-method.md)): leer el valor, ver si toca filtrar y agregar la condición.

### 4.2) Tres tipos de criterio que sirven para todo

**`Igual`: "que el campo sea igual a lo elegido"**

```python
Igual("tour")                          # tour = el elegido
Igual("destino", "destination")        # el campo del formulario y el de la base se llaman distinto
Igual("hasta", "fecha_estimada__lte")  # "__lte" = menor o igual: viajes hasta esa fecha
```

**`Contiene`: el buscador**

```python
Contiene("q", "nombre_cliente", "email_cliente")
```

- El texto escrito puede aparecer en **cualquiera** de las columnas indicadas, sin importar mayúsculas.
- Por dentro une las condiciones con "o": `nombre contiene "ana"` **o** `email contiene "ana"`.

**`Opciones`: un desplegable con opciones especiales**

```python
Opciones("estado", {"abiertas": ~Q(estado_embudo=Estado.CERRADA)}, resto="estado_embudo")
```

- `"abiertas"` es una opción especial con su propia condición: "que **no** esté cerrada".
- Cualquier otro valor ("nueva", "cotizada"…) se compara de forma normal con `resto`, aquí `estado_embudo`.
- Si una opción depende de **quién está mirando**, se escribe como una función que recibe al usuario:

```python
Opciones(
    "responsable",
    {"yo": lambda usuario: Q(responsable=usuario), "sin": Q(responsable__isnull=True)},
    resto="responsable_id",
)
```

`lambda usuario: ...` es una función de una línea: "dame el usuario y te devuelvo la condición". Así "Asignadas a mí" funciona para cada persona del equipo.

### 4.3) Quien las combina: `FiltroPorCriteriosMixin`

```python
class FiltroPorCriteriosMixin:
    criterios = []

    def aplicar_criterios(self, queryset, usuario=None):
        for criterio in self.criterios:
            queryset = criterio.aplicar(queryset, self.cleaned_data, usuario)
        return queryset
```

- Recorre la lista de criterios **en orden** y deja que cada uno decida si le toca filtrar.
- No sabe qué hace cada criterio: solo los aplica.

### 4.4) Cada formulario solo **enumera** sus criterios

**Cotizaciones** ([crm/forms.py](../src/Quinana.Api/apps/crm/forms.py)):

```python
class LeadFiltroForm(EstiloPanelMixin, FiltroPorCriteriosMixin, forms.Form):
    criterios = [
        Contiene("q", "nombre_cliente", "email_cliente"),
        Opciones("estado", {"abiertas": ~Q(estado_embudo=Estado.CERRADA)}, resto="estado_embudo"),
        Opciones("responsable", {...}, resto="responsable_id"),
        Igual("tour"),
        Igual("desde", "fecha_estimada__gte"),
        Igual("hasta", "fecha_estimada__lte"),
    ]

    def filtrar(self, queryset, user):
        if not self.is_valid():
            return queryset
        return self.aplicar_criterios(queryset, user)
```

**Tours** ([tours/forms.py](../src/Quinana.Api/apps/tours/forms.py)):

```python
criterios = [
    Contiene("q", "title", "description", "subtitulo"),
    Igual("destino", "destination"),
    Igual("categoria", "categorias"),
    Opciones("estado", {
        "publicados": Q(publicado=True),
        "borradores": Q(publicado=False),
        "sin-precio": Q(price_usd__isnull=True),
        "oferta": Q(precio_anterior__isnull=False),
    }),
    Opciones("duracion", {clave: Q(duration_days__gte=minimo, duration_days__lte=maximo)
                          for clave, (minimo, maximo) in DURACIONES.items()}),
]
```

**Clientes** ([crm/forms_clientes.py](../src/Quinana.Api/apps/crm/forms_clientes.py)):

```python
CON_PREFERENCIAS = (
    Q(perfil_viajero__intereses__isnull=False)
    | Q(perfil_viajero__destino_preferido__isnull=False)
    | ~Q(perfil_viajero__frecuencia_viaje="")
) & Q(perfil_viajero__isnull=False)

criterios = [
    Contiene("q", "first_name", "last_name", "email"),
    Igual("interes", "perfil_viajero__intereses"),
    Igual("destino", "perfil_viajero__destino_preferido"),
    Opciones("preferencias", {"con": CON_PREFERENCIAS, "sin": ~CON_PREFERENCIAS}),
]
```

- "Con preferencias" y "sin preferencias" son **la misma especificación**, una afirmada y otra negada con `~`. Esto es lo que más caracteriza al patrón: **las reglas se combinan y se invierten como piezas**.
- **Ordenar** (por nombre, por precio…) no es filtrar, así que se quedó en `filtrar()` y no se convirtió en criterio.

---

## 5. Resumen

| Antes | Después |
|---|---|
| 22 condiciones `if`/`elif` repartidas en tres formularios | 3 tipos de criterio reutilizables |
| Para saber qué filtra una lista había que seguir los `if` | Se lee la lista `criterios = [...]` |
| Un filtro nuevo eran 2 o 3 líneas de `if` | Un filtro nuevo es **una línea** en la lista |
| Cada criterio solo se podía probar a través del formulario | `CriteriosTests` prueba cada tipo de criterio por separado |

### Ejemplo: agregar un filtro nuevo

Si el equipo pide filtrar cotizaciones por **número mínimo de pasajeros**, se agrega un campo al formulario y esta línea:

```python
Igual("pasajeros_min", "numero_pasajeros__gte"),
```

Nada más cambia.

---

## 6. Relación con SOLID y Clean Code

- **S:** cada criterio sabe **una** cosa: qué condición pide.
- **O:** un filtro nuevo se **agrega** a la lista sin modificar el código que la aplica.
- **L:** `FiltroPorCriteriosMixin` trata igual a cualquier `Criterio`.
- **DRY ([clean-code-dry.md](clean-code-dry.md)):** la idea "si eligieron algo, filtra por eso" vive en **un** lugar (`Criterio.aplicar`) en vez de 22.

---

## 7. Tests

- **Comparación de consultas (antes de dar el cambio por bueno):** se ejecutaron el código viejo y el nuevo con 934 combinaciones de filtros en las tres listas, y la consulta SQL generada fue idéntica en todas.
- En [crm/tests.py](../src/Quinana.Api/apps/crm/tests.py), clase `CriteriosTests`, contra cotizaciones reales:
  - Un campo vacío no filtra.
  - `Contiene` encuentra el texto en cualquiera de las columnas, sin importar mayúsculas.
  - `Igual` admite comparaciones ("hasta tal fecha").
  - `Opciones` maneja opciones especiales, valores normales y opciones que dependen del usuario, e ignora valores que no conoce.
- Los tests de las listas que ya existían siguen pasando.
