# S: Principio de Responsabilidad Única (Single Responsibility)

Este documento explica cómo se aplicó la **S** de SOLID en el backend de Quinana Tours (Django). Está escrito para que se entienda **sin saber programar**: primero se explica la idea, después un mini-diccionario y luego cada archivo, línea por línea, con cómo estaba **antes**, cómo quedó **después** y **qué mejora** representa.

> Lo que ve el usuario no cambió: el sitio, el CRM y lo que se envía a HubSpot funcionan exactamente igual. Lo que cambió es **cómo está organizado el código por dentro**. Los 253 tests automáticos del proyecto pasan igual que antes.

---

## 1. ¿Qué dice el principio?

> **Una clase debe tener una sola razón para cambiar.**

No significa que una clase haga "una sola cosa". Significa que debe responder a **un solo motivo de cambio**. Ejemplos de motivos de cambio:

- "HubSpot renombró un campo".
- "Queremos las columnas de la gráfica más redondeadas".
- "Las fotos ya no se guardan en el servidor, sino en Cloudflare".

Si un mismo archivo se ve afectado por los tres motivos, tiene **tres responsabilidades mezcladas**. Cada vez que se toca por un motivo, se arriesga a romper lo de los otros dos.

### Analogía

En un restaurante, el cocinero cocina, el mesero atiende y el cajero cobra. Si el cocinero también cobrara, cada vez que cambie la forma de pago habría que "reentrenar" al cocinero, y mientras tanto se le podría quemar la comida. Separar los puestos hace que cada cambio afecte a **una sola persona**.

### ¿Qué ganamos?

- **Cada cambio se hace en un solo lugar**, sin riesgo de romper otra cosa.
- **El código se lee mejor**: el nombre de la clase ya dice qué hace.
- **Se puede probar y reutilizar por partes.**
- **Se eliminan copias**: la lógica común se escribe una vez en una clase base y las demás la heredan.

---

## 2. Mini-diccionario

| Término | Qué significa | Ejemplo |
|---|---|---|
| **Función** (`def ...`) | Una receta con nombre: recibe ingredientes (parámetros) y devuelve un resultado | `dividir_nombre("Ana Pérez")` → `("Ana", "Pérez")` |
| **Diccionario** (`{...}`) | Una ficha con casillas *etiqueta → valor* | `{"email": "ana@gmail.com"}` |
| **Clase** (`class ...`) | Un **molde** para fabricar objetos | El molde "Ficha de contacto" |
| **Objeto** | Algo fabricado con un molde | `MapperDeal(lead)` es una ficha de Deal para esa cotización |
| **Método** | Una función que vive dentro de una clase | `MapperDeal(lead).etapa(...)` |
| **`__init__`** | El "constructor": lo que pasa al **fabricar** el objeto (normalmente guardar los datos que recibe) | `self.lead = lead` |
| **`self`** | "Yo mismo". Dentro de una clase, `self.lead` es "la cotización que **yo** tengo guardada" | |
| **Herencia** (`class Hija(Madre)`) | Un molde hijo que **copia todo lo del padre** y solo cambia o añade lo suyo | `MapperContactoDeLead(MapperContacto)` |
| **Clase abstracta** (`ABC`) | Un molde **incompleto a propósito**: no se usa directamente, solo a través de sus hijos | `MapperContacto`, `Grafica` |
| **`@abstractmethod`** | Una **casilla obligatoria**: todo hijo debe rellenarla, o Python no le deja funcionar | `def email(self): ...` |
| **`@staticmethod`** | Un método que no necesita datos guardados del objeto; es una herramienta del molde | `Grafica.tope_redondo(17)` |
| **Constante** (`MAYÚSCULAS`) | Un valor fijo con nombre, escrito una sola vez | `PROP_INTERESES = "intereses_de_viaje"` |

---

## 3. Dónde se aplicó

| # | Zona | Archivos | Qué responsabilidades se separaron |
|---|---|---|---|
| S.1 | Envío de datos a HubSpot | `integrations/hubspot/mapper.py` | **Cómo** se arma una ficha de HubSpot frente a **de dónde** salen los datos |
| S.2 | Panel de inicio del CRM | `crm/graficas.py` (nuevo) y `crm/metricas.py` | **Dibujar** gráficas frente a **calcular** números del negocio |
| S.3 | Fotos de tours y destinos | `tours/almacen.py` (nuevo), `tours/views.py` y `cargar_catalogo.py` | **Borrar archivos** frente a **atender la página web** |

---

## S.1: El traductor de HubSpot (`mapper.py`)

**Archivo:** [`src/Quinana.Api/apps/integrations/hubspot/mapper.py`](../src/Quinana.Api/apps/integrations/hubspot/mapper.py)

### Contexto: ¿qué es HubSpot y para qué existe este archivo?

**HubSpot** es el CRM externo donde el equipo de ventas ve a los clientes. Cada vez que un turista pide una cotización en la web, el sistema la guarda en **nuestra** base de datos (Django) y además **la copia a HubSpot**.

Django y HubSpot **no hablan el mismo idioma**:

| En Django lo llamamos… | En HubSpot se llama… |
|---|---|
| `nombre_cliente` = "Ana María Pérez" | `firstname` = "Ana" y `lastname` = "María Pérez" |
| `email_cliente` = "  ANA@Gmail.com " | `email` = "ana@gmail.com" |
| `estado_embudo` = "negociación" | `dealstage` = "contractsent" |

**`mapper.py` es el traductor.** Recibe los datos como los tiene Django y los devuelve como los espera HubSpot. No envía nada por internet ni guarda nada: **solo traduce**.

El envío a HubSpot funciona como una cadena de montaje con tres puestos:

```
services.py  →  decide QUÉ enviar y CUÁNDO              (el jefe de envíos)
mapper.py    →  TRADUCE los datos al idioma de HubSpot  (el traductor)
client.py    →  ENVÍA por internet a HubSpot            (el cartero)
```

Esa división **ya es la S**: cada puesto tiene un solo trabajo. Si HubSpot cambia el nombre de un campo, solo se toca el traductor.

### Recorrido por el archivo

#### a) Las etiquetas personalizadas (sin cambios)

```python
PROP_INTERESES = "intereses_de_viaje"
PROP_FRECUENCIA = "frecuencia_de_viaje"
PROP_CANAL = "canal_de_contacto_preferido"
PROP_DESTINO = "destino_preferido"
```

Son **nombres de casillas** que alguien creó a mano dentro de HubSpot. Están escritos una sola vez, así que si cambian en HubSpot se corrigen aquí y en ningún otro sitio.

#### b) Funciones de ayuda (sin cambios)

Son herramientas pequeñas que usan las clases nuevas.

- **`normalizar_email(email)`**: limpia un email.
  ```python
  email = (email or "").strip().lower()   # quita espacios y pasa a minúsculas
  validate_email(email)                   # comprueba que tiene forma de email
  ```
  - `"  ANA@Gmail.com "` → `"ana@gmail.com"`.
  - Si no es un email válido, lanza un error (`DatosInvalidosError`), así nunca se envía basura a HubSpot.

- **`dividir_nombre(nombre)`**: separa el nombre del apellido.
  - `"Ana María Pérez"` → `("Ana", "María Pérez")`.
  - La primera palabra es el nombre y el resto, el apellido.

- **`contacto_principal(lead)`**: de los contactos de una cotización, devuelve el primero que se registró, que es de donde sale el teléfono.

- **`propiedades_perfil(perfil)`**: traduce las preferencias del viajero: intereses, frecuencia de viaje, canal preferido y destino favorito.
  - **Solo envía lo que el viajero respondió.** Si una casilla está vacía, no la manda, porque enviar un texto vacío **borraría** en HubSpot un dato que el equipo pudo poner a mano.
  - Los intereses van juntos y separados por `;` (`"crucero;lujo"`), porque así lo pide HubSpot para las casillas de selección múltiple.

- **`perfil_por_email(email)`**: busca si existe una **cuenta del sitio** con ese email. Si alguien cotizó sin iniciar sesión pero tiene cuenta, así se encuentran sus preferencias.

#### c) El cambio principal: las clases de contacto

##### Antes

Había dos funciones que hacían **casi lo mismo**:

```python
def propiedades_contacto(lead):                 # para una COTIZACIÓN
    firstname, lastname = dividir_nombre(lead.nombre_cliente)
    email = normalizar_email(lead.email_cliente)
    props = {"email": email, "firstname": firstname}
    if lastname:
        props["lastname"] = lastname
    contacto = contacto_principal(lead)
    if contacto and contacto.telefono:
        props["phone"] = contacto.telefono
    props.update(propiedades_perfil(perfil_por_email(email)))
    return props


def propiedades_contacto_registrado(usuario):   # para una CUENTA del sitio
    firstname, lastname = dividir_nombre(usuario.first_name or usuario.get_username())
    props = {"email": normalizar_email(usuario.email), "firstname": firstname}
    if lastname:
        props["lastname"] = lastname
    props.update(propiedades_perfil(getattr(usuario, "perfil_viajero", None)))
    return props
```

Si se leen en paralelo, **los pasos son idénticos**: dividir el nombre, limpiar el email, armar la ficha y añadir el perfil. Lo único distinto es **de dónde salen los datos**. La primera los saca de una cotización y la segunda, de una cuenta.

**Analogía:** es como tener **dos recetas de pastel** escritas por separado, "de chocolate" y "de vainilla", en las que cambia un solo ingrediente. Si mañana descubres que el horno va a 180° y no a 200°, tienes que corregir **las dos** recetas, y es fácil olvidarse de una.

##### Después

Ahora hay una **receta base** con los pasos comunes y dos **variantes** que solo dicen qué ingrediente usan.

**La receta base, `MapperContacto`:**

```python
class MapperContacto(ABC):              # ABC = molde incompleto a propósito
    def propiedades(self):              # LA RECETA, escrita una sola vez
        firstname, lastname = dividir_nombre(self.nombre_completo())
        props = {"email": normalizar_email(self.email()), "firstname": firstname}
        if lastname:
            props["lastname"] = lastname
        props.update(self.extras())
        props.update(propiedades_perfil(self.perfil()))
        return props

    @abstractmethod
    def nombre_completo(self): ...      # casilla obligatoria: el hijo DEBE decir de dónde sale el nombre

    @abstractmethod
    def email(self): ...                # ídem para el email

    @abstractmethod
    def perfil(self): ...               # ídem para el perfil

    def extras(self):                   # casilla OPCIONAL: por defecto no añade nada
        return {}
```

`propiedades()` hace esto, paso a paso:
1. Pide el nombre completo con `self.nombre_completo()`. **No sabe** de dónde sale; se lo pregunta al hijo.
2. Lo divide en nombre y apellido.
3. Pide el email con `self.email()`, lo limpia y empieza la ficha.
4. Si hay apellido, lo añade.
5. Añade los extras con `self.extras()`. Por defecto no hay ninguno.
6. Añade las preferencias del perfil con `self.perfil()`.
7. Devuelve la ficha completa.

`@abstractmethod` funciona como un formulario con **casillas obligatorias**. Si alguien crea un hijo y se olvida de rellenar `email()`, Python **no le deja usarlo** y da error de inmediato. Es una protección contra olvidos.

A esta forma de organizar el código se le llama **método plantilla** (*Template Method*): el padre fija los pasos y el orden, y los hijos rellenan los huecos.

**Variante 1, `MapperContactoDeLead`, cuando el contacto viene de una cotización:**

```python
class MapperContactoDeLead(MapperContacto):     # hereda la receta
    def __init__(self, lead):
        self.lead = lead                        # guarda la cotización que va a traducir

    def nombre_completo(self):
        return self.lead.nombre_cliente         # el nombre está en la cotización

    def email(self):
        return self.lead.email_cliente

    def perfil(self):
        return perfil_por_email(normalizar_email(self.email()))  # busca si tiene cuenta

    def extras(self):                           # solo las cotizaciones traen teléfono
        contacto = contacto_principal(self.lead)
        return {"phone": contacto.telefono} if contacto and contacto.telefono else {}
```

**No tiene** su propio `propiedades()`: lo **hereda** de la base. Solo responde a las preguntas de la receta.

**Variante 2, `MapperContactoRegistrado`, cuando el contacto viene de una cuenta del sitio:**

```python
class MapperContactoRegistrado(MapperContacto):
    def __init__(self, usuario):
        self.usuario = usuario

    def nombre_completo(self):
        return self.usuario.first_name or self.usuario.get_username()

    def email(self):
        return self.usuario.email

    def perfil(self):
        return getattr(self.usuario, "perfil_viajero", None)
    # no define extras(): usa el de la base, que no añade nada
```

**Cómo se usa** (en `services.py`):

```python
mapper.MapperContactoDeLead(lead).propiedades()
```

Se lee así: "fabrica un traductor **de cotización** con esta `lead` y pídele **la ficha**". El resultado es, por ejemplo:

```python
{"email": "ana@gmail.com", "firstname": "Ana", "lastname": "María Pérez",
 "phone": "+1 415 555 0134", "intereses_de_viaje": "playa"}
```

#### d) La clase `MapperDeal` (la "oportunidad de venta")

En HubSpot, además del **Contact** (la persona) existe el **Deal**: la oportunidad de venta, con su monto y su etapa.

##### Antes

Había tres funciones sueltas que recibían **siempre la misma cotización**: `etapa_para(lead, ...)`, `propiedades_deal(lead, ...)` y `propiedades_deal_actualizacion(lead, ...)`. Nada indicaba que iban juntas.

##### Después

Una clase guarda la cotización una vez y agrupa todo lo del Deal:

```python
class MapperDeal:
    def __init__(self, lead):
        self.lead = lead
```

- **`etapa(etapa_inicial)`**: traduce el estado de la cotización a la etapa de HubSpot.
  ```python
  ETAPAS_HUBSPOT = {
      Estado.SEGUIMIENTO: "qualifiedtobuy",          # En proceso
      Estado.COTIZADA:    "decisionmakerboughtin",   # Cotización enviada
      Estado.NEGOCIACION: "contractsent",            # En negociación
  }
  ```
  - Si la cotización está **cerrada**, mira si se ganó (`"closedwon"`) o se perdió (`"closedlost"`).
  - Si su estado no está en la tabla (por ejemplo "nueva"), usa la etapa inicial configurada.
  - La tabla se puede cambiar desde la configuración (`HUBSPOT_ETAPAS`) sin tocar el código.

- **`propiedades_nuevo(pipeline_id, stage_id)`**: arma la ficha para **crear** el Deal por primera vez:
  ```python
  {"dealname": "Cotización #42 · Galápagos 5 días",
   "quinana_lead_id": "42",          # para no crear nunca dos Deals de la misma cotización
   "pipeline": ..., "dealstage": ...,
   "amount": "2400.00"}              # precio del tour × pasajeros
  ```
  Si está configurada la casilla de "canal de origen" (Instagram, Google…), también la envía. Si no está configurada, no la envía, porque HubSpot rechazaría la petición entera.

- **`propiedades_actualizacion(stage_id)`**: cuando el Deal **ya existe**, solo envía la etapa y el monto. No reenvía el nombre del Deal, porque el equipo de ventas pudo cambiarlo a mano en HubSpot y no queremos pisárselo.

### Resumen de S.1

```
mapper.py
├── Herramientas (sin cambios): normalizar_email, dividir_nombre,
│   contacto_principal, propiedades_perfil, perfil_por_email
│
├── MapperContacto (receta base, molde incompleto)
│   ├── MapperContactoDeLead       → datos desde una cotización (+ teléfono)
│   └── MapperContactoRegistrado   → datos desde una cuenta del sitio
│
└── MapperDeal                     → etapa + ficha para crear + ficha para actualizar
```

| Clase | Su ÚNICA responsabilidad | Solo cambia si… |
|---|---|---|
| `MapperContacto` | Saber **cómo se arma** una ficha de Contact | HubSpot cambia el formato del Contact |
| `MapperContactoDeLead` | Saber **dónde están** los datos en una cotización | Cambia el modelo de cotización |
| `MapperContactoRegistrado` | Saber **dónde están** los datos en una cuenta | Cambia el modelo de usuario |
| `MapperDeal` | Traducir una cotización a un Deal | HubSpot cambia el formato del Deal o las etapas |

| Antes | Después |
|---|---|
| La receta del Contact estaba **copiada** en dos funciones | Está escrita **una vez**, en `MapperContacto` |
| Un tercer origen de contactos obligaba a copiar la función otra vez | Basta con una subclase de 3 métodos cortos |
| Las funciones del Deal estaban sueltas | Todo lo del Deal está en `MapperDeal` |

Otros archivos que cambiaron: `services.py`, que ahora usa las clases, y los tests de HubSpot, que se adaptaron a los nombres nuevos.

---

## S.2: Las gráficas y los números del panel del CRM

**Archivos:** [`src/Quinana.Api/apps/crm/graficas.py`](../src/Quinana.Api/apps/crm/graficas.py) (nuevo) y [`src/Quinana.Api/apps/crm/metricas.py`](../src/Quinana.Api/apps/crm/metricas.py)

### Contexto: ¿qué es el panel?

Cuando alguien del equipo entra al CRM, lo primero que ve es el **panel de inicio**. Tiene:

- **Tarjetas de KPI** ("indicadores clave"): solicitudes recibidas, dinero ganado, porcentaje de conversión y tiempo de respuesta. Cada tarjeta tiene una **línea pequeña de tendencia** (sparkline).
- **Una gráfica de columnas** con las solicitudes por semana o por mes. La parte de abajo de cada columna son las ganadas y la de arriba, el resto.
- **Barras horizontales** con las solicitudes por destino y por origen (Instagram, Google…).
- **Avisos**: cotizaciones sin responsable, viajes próximos que siguen abiertos, cotizaciones sin movimiento.
- **Un calendario** con las salidas de viajes ganados.
- **El rendimiento del equipo.**

Para mostrar todo eso hay que hacer **dos trabajos muy distintos**:

1. **Calcular**: preguntar a la base de datos cuántas solicitudes hubo, cuánto se ganó, quién respondió tarde… Esto es **negocio**.
2. **Dibujar**: convertir esos números en coordenadas, alturas de columnas y trazos SVG (el formato de dibujo de la web). Esto es **diseño**.

### Antes

Todo estaba en **un solo archivo**, `metricas.py`, de 389 líneas, con funciones sueltas mezcladas:

```python
def tope_redondo(valor, marcas=4): ...           # dibujo: calcula el máximo del eje
def columna_redondeada(x, y, ancho, alto): ...   # dibujo: trazo SVG de una columna
def columna_recta(x, y, ancho, alto): ...        # dibujo
def grafica_solicitudes(leads, rangos): ...      # ¡las dos cosas a la vez!
def barras(filas): ...                           # dibujo: porcentajes de cada barra
def sparkline(valores): ...                      # dibujo: puntos de la línea
def _kpi_recibidas(leads, desde, antes, solicitudes): ...   # negocio
def _kpi_ganado_y_conversion(leads, desde, antes, rangos): ...  # negocio
def _kpi_respuesta(leads, desde): ...            # negocio
def _avisos(leads, ahora, hoy): ...              # negocio
def _rendimiento_equipo(leads, desde, user): ... # negocio
def panel(user, clave_periodo, mes=None): ...    # junta todo
```

Problemas:

- **Dos razones para cambiar en un mismo archivo.** Para redondear más las columnas había que abrir el mismo archivo que calcula cuánto dinero se ganó.
- **`grafica_solicitudes()` hacía las dos cosas a la vez**: contaba cuántas cotizaciones se ganaron por semana (negocio) y, en la misma función, calculaba coordenadas y trazos (diseño).
- **Parámetros repetidos.** Casi todas las funciones de negocio recibían los mismos datos una y otra vez (`leads`, `desde`, `antes`, `rangos`), como si cada empleado tuviera que preguntar "¿de qué fechas estamos hablando?" en cada tarea.

### Después

El trabajo quedó separado en **dos archivos**, cada uno con un solo motivo de cambio:

```
graficas.py   → SOLO dibuja (no consulta la base de datos)
metricas.py   → SOLO calcula números del negocio
```

#### `graficas.py`: el dibujante

```
Grafica (molde base, incompleto)
├── GraficaColumnas   → columnas apiladas de solicitudes
├── Sparkline         → línea de tendencia de los KPI
└── GraficaBarras     → barras horizontales por destino y origen
```

**La base, `Grafica`:**

```python
class Grafica(ABC):
    @abstractmethod
    def dibujar(self):
        """Devuelve lo que la plantilla necesita para pintar la gráfica."""

    @staticmethod
    def tope_redondo(valor, marcas=4):
        ...
```

- **`dibujar()`** es la casilla obligatoria. Toda gráfica **debe** saber dibujarse, y todas se usan igual: `AlgunaGrafica(datos).dibujar()`.
- **`tope_redondo(valor)`** es una herramienta compartida que calcula un máximo "bonito" para el eje vertical. Si el valor más alto es 17, el eje no llega hasta 17 sino hasta 20, con marcas cada 5 (0, 5, 10, 15, 20). Así los números del eje siempre son redondos y enteros.

**`GraficaColumnas`**, la gráfica grande de solicitudes:

```python
class GraficaColumnas(Grafica):
    ANCHO, ALTO = 1040, 240           # tamaño del dibujo en píxeles
    IZQ, ABAJO, ARRIBA = 34, 26, 12   # márgenes para los números del eje y las etiquetas

    def __init__(self, tramos):
        self.tramos = tramos          # lista: [{"etiqueta": "3 nov", "total": 8, "ganadas": 3, "resto": 5}, ...]

    @staticmethod
    def columna_redondeada(x, y, ancho, alto, radio=4): ...   # trazo SVG con esquinas redondeadas arriba
    @staticmethod
    def columna_recta(x, y, ancho, alto): ...                  # trazo SVG rectangular

    def dibujar(self): ...
```

`dibujar()` recibe los tramos **ya contados** y, para cada semana o mes:
1. Calcula el ancho de cada columna según cuántos tramos hay.
2. Calcula la altura de la parte "ganadas" y de la parte "resto", con la escala del eje.
3. Genera los trazos SVG. La parte de abajo es recta si tiene algo encima, para que encajen, y la de arriba es redondeada.
4. Decide qué etiquetas mostrar debajo. Si hay muchas semanas, muestra solo algunas para que no se encimen.
5. Marca el **pico**, la semana con más solicitudes.

**`Sparkline`**, la línea pequeña de las tarjetas:

```python
class Sparkline(Grafica):
    def __init__(self, valores, ancho=120, alto=34): ...
    def dibujar(self): ...
```

- Recibe una lista de números (por ejemplo `[3, 5, 2, 8]`) y calcula un punto (x, y) para cada uno, de forma que el más alto toque arriba.
- Si hay menos de 2 valores, devuelve `None`, porque con un solo punto no se puede trazar una línea.

**`GraficaBarras`**, las barras de destino y origen:

```python
class GraficaBarras(Grafica):
    def __init__(self, filas, clave_valor="cantidad"): ...
    def dibujar(self): ...
```

- A cada fila le agrega su porcentaje respecto a la mayor. Si Galápagos tiene 10 solicitudes y Quito 5, Galápagos ocupa el 100 % del ancho y Quito el 50 %.

**Lo importante:** ninguna de estas clases sabe qué es una cotización, un cliente o una base de datos. Solo reciben números y devuelven dibujos.

#### `metricas.py`: el contador

Las funciones de fechas y formato **no cambiaron**:

- `variacion(actual, anterior)`: cuánto subió o bajó en porcentaje (de 10 a 12 → +20 %).
- `usd(valor)`: da formato de dinero (`12450` → `"$12 450"`).
- `tramos(desde, hasta, dias)`: parte el período en semanas, si son 90 días o menos, o en meses, si es un año.
- `calendario_viajes(mes, hoy)`: arma el calendario de salidas.

Lo nuevo es la clase **`PanelMetricas`**, que reemplaza a la función `panel()` y a las funciones `_kpi_...` sueltas:

```python
class PanelMetricas:
    def __init__(self, user, clave_periodo, mes=None):
        self.user = user
        self.clave_periodo = ...            # "30", "90" o "365" días
        self.ahora = timezone.now()
        self.hoy = timezone.localdate()
        self.desde = ...                    # inicio del período
        self.antes = ...                    # inicio del período anterior (para comparar)
        self.leads = LeadCotizacion.objects.annotate(valor=VALOR)   # todas las cotizaciones con su valor
        self.del_periodo = ...              # solo las del período elegido
        self.rangos = tramos(...)           # las semanas o meses del eje
```

En `__init__` se calcula **una sola vez** todo lo que los métodos necesitan: el período, las fechas y la consulta de cotizaciones. Es como una reunión que empieza diciendo "hablamos de los últimos 90 días": nadie tiene que volver a preguntarlo en cada tema.

Sus métodos, cada uno con una tarea con nombre propio:

| Método | Qué calcula |
|---|---|
| `contexto()` | Junta todo en una ficha que la página del panel usa para mostrarse |
| `_solicitudes_por_tramo()` | Cuántas solicitudes hubo en cada semana o mes, y cuántas de ellas se ganaron |
| `_ganado(queryset)` | La suma de dinero de las cotizaciones ganadas |
| `_conversion(cerradas)` | El porcentaje de las cerradas que se ganaron |
| `_kpi_recibidas(solicitudes)` | Las solicitudes del período, su variación frente al período anterior y su línea de tendencia |
| `_kpi_ganado_y_conversion()` | El dinero ganado y el porcentaje de conversión, con sus variaciones |
| `_kpi_respuesta()` | Cuántas horas tarda el equipo en responder (la mediana) y qué porcentaje responde en menos de 24 h |
| `_por_destino()` | Las solicitudes y el dinero por destino |
| `_por_origen()` | Las solicitudes por canal (Instagram, Google…) |
| `_avisos()` | Las cotizaciones que necesitan atención, cada una una sola vez y con su aviso más grave |
| `_rendimiento_equipo()` | Por cada persona del equipo: cuántas tiene abiertas, cuántas ganó y cuánto dinero |

**Cómo trabajan juntos el contador y el dibujante**, dentro de `contexto()`:

```python
solicitudes = GraficaColumnas(self._solicitudes_por_tramo()).dibujar()
#             ^ dibujante       ^ contador
```

Primero el **contador** cuenta las solicitudes por semana y después el **dibujante** convierte esos números en columnas. La antigua `grafica_solicitudes()`, que hacía las dos cosas, quedó dividida en estas dos piezas.

La vista del CRM pasó de llamar a `metricas.panel(...)` a llamar a `metricas.PanelMetricas(...).contexto()`.

### Resumen de S.2

| Clase | Su ÚNICA responsabilidad | Solo cambia si… |
|---|---|---|
| `Grafica` y sus hijas | Convertir números en dibujos | Cambia el diseño de las gráficas |
| `PanelMetricas` | Calcular los números del negocio | Cambia una regla de negocio (cómo se mide la conversión, qué es un aviso…) |

| Antes | Después |
|---|---|
| El diseño y el negocio estaban en el mismo archivo | Cambiar el diseño solo toca `graficas.py` |
| `grafica_solicitudes()` contaba y dibujaba a la vez | Contar está en `PanelMetricas` y dibujar, en `GraficaColumnas` |
| Funciones con 3 o 4 parámetros repetidos | Métodos que comparten los datos guardados en `__init__` |
| Gráficas sueltas sin relación entre sí | Una familia clara: todas son `Grafica` y se usan igual con `dibujar()` |
| Para probar una gráfica hacía falta la base de datos | Las gráficas se pueden probar con listas de números |

---

## S.3: El encargado de las fotos (`almacen.py`)

**Archivo:** [`src/Quinana.Api/apps/tours/almacen.py`](../src/Quinana.Api/apps/tours/almacen.py) (nuevo)

### Contexto: ¿por qué hay que borrar fotos a mano?

Los tours y los destinos tienen fotos. Hay dos lugares distintos donde vive la información:

- **La base de datos** guarda solo el **nombre** del archivo (por ejemplo `tours/galapagos.webp`).
- **El almacenamiento** (*storage*, la carpeta de archivos del servidor) guarda la **foto de verdad**.

Django, por diseño, **no borra el archivo** cuando se borra un registro o se cambia la foto. Si no lo hacemos nosotros, el servidor se llena de **fotos huérfanas**: archivos que nadie usa pero que ocupan espacio.

### Antes

El borrado de archivos estaba **repartido** en varios lugares:

```python
# tours/views.py: una función suelta
def borrar_archivos(*archivos):
    for archivo in archivos:
        if archivo:
            archivo.storage.delete(archivo.name)


# tours/views.py: un "mixin" (pieza reutilizable de vista) que sabía reemplazar la foto
class FotoMixin:
    def form_valid(self, form):
        anterior = ""
        if form.instance.pk:
            anterior = type(form.instance).objects.filter(pk=form.instance.pk) \
                .values_list("foto", flat=True).first() or ""
        response = super().form_valid(form)
        if anterior and anterior != self.object.foto.name:
            self.object.foto.storage.delete(anterior)
        return response


# tours/views.py: la vista de borrar un tour armaba ella misma la lista de fotos
class TourDeleteView(...):
    def form_valid(self, form):
        foto = self.object.foto
        galeria = [f.foto for f in self.object.galeria.all()]
        ...
        borrar_archivos(foto, *galeria)


# tours/management/commands/cargar_catalogo.py: ¡la misma lógica copiada!
for archivo in [tour.foto, *[f.foto for f in tour.galeria.all()]]:
    if archivo:
        archivo.storage.delete(archivo.name)
```

Problemas:

- **Las vistas tenían dos trabajos.** Una vista debería ocuparse de la página web: recibir el formulario, mostrar mensajes y redirigir. Pero además sabía **cómo** se borra un archivo del disco y **cómo** se consulta la foto anterior.
- **La regla "las fotos de un tour son su portada más su galería" estaba copiada** en la vista y en el comando de carga del catálogo.
- `storage.delete()`, la orden que borra de verdad, aparecía en **4 lugares**.

**Analogía:** es como si en una oficina cualquiera pudiera ir al archivo y tirar papeles a la trituradora. Funciona, pero si un día cambian las reglas de destrucción de documentos, hay que avisar a todos y revisar que todos lo hagan bien.

### Después

Ahora hay **un solo encargado del archivo**, la clase `AlmacenFotos`, y es la **única** del proyecto que borra fotos:

```python
class AlmacenFotos:
    def __init__(self, campo="foto"):
        self.campo = campo        # el nombre de la casilla donde está la foto (normalmente "foto")

    def guardada(self, instancia):
        """Nombre de la foto que hay hoy en la base, antes de guardar el formulario."""
        if not instancia.pk:      # si el registro es nuevo, todavía no tiene foto anterior
            return ""
        return type(instancia).objects.filter(pk=instancia.pk).values_list(self.campo, flat=True).first() or ""

    def reemplazar(self, anterior, instancia):
        actual = getattr(instancia, self.campo)
        if anterior and anterior != actual.name:   # si había una foto y ahora es otra…
            actual.storage.delete(anterior)        # …borra la vieja

    def del_tour(self, tour):
        return [getattr(tour, self.campo), *[getattr(f, self.campo) for f in tour.galeria.all()]]

    @staticmethod
    def borrar(*archivos):
        for archivo in archivos:
            if archivo:                            # se salta las casillas vacías
                archivo.storage.delete(archivo.name)
```

Qué hace cada método:

| Método | Qué hace | Ejemplo |
|---|---|---|
| `guardada(instancia)` | Mira en la base de datos qué foto tenía el registro **antes** de guardarlo | `"destinos/quito-viejo.webp"` |
| `reemplazar(anterior, instancia)` | Si la foto cambió, borra la vieja del disco | Se subió `quito-nuevo.webp` → se borra `quito-viejo.webp` |
| `del_tour(tour)` | Devuelve **todas** las fotos de un tour: la portada y las de la galería | `[portada, foto1, foto2, …]` |
| `borrar(*archivos)` | Borra del disco los archivos que se le pasen, saltándose los vacíos | |

Las vistas y el comando ahora **solo deciden cuándo**; el **cómo** lo hace el encargado:

```python
almacen = AlmacenFotos()


class FotoMixin:
    def form_valid(self, form):
        anterior = almacen.guardada(form.instance)   # 1. ¿qué foto había?
        response = super().form_valid(form)          # 2. guarda el formulario (lo normal de Django)
        almacen.reemplazar(anterior, self.object)    # 3. si cambió, que el encargado borre la vieja
        return response


class TourDeleteView(...):
    def form_valid(self, form):
        fotos = almacen.del_tour(self.object)        # pide la lista de fotos ANTES de borrar el tour
        ...
        response = super().form_valid(form)          # borra el tour de la base
        almacen.borrar(*fotos)                       # y después sus archivos
        return response
```

```python
# cargar_catalogo.py: ya no copia la lógica
almacen = AlmacenFotos()
almacen.borrar(*almacen.del_tour(tour))
```

**¿Por qué se pide la lista de fotos antes de borrar el tour?** Porque una vez borrado el tour de la base, ya no se puede preguntar cuál era su galería.

### Resumen de S.3

| Pieza | Su ÚNICA responsabilidad | Solo cambia si… |
|---|---|---|
| `AlmacenFotos` | Manejar los archivos de fotos en el almacenamiento | Cambia dónde o cómo se guardan las fotos (por ejemplo, Cloudflare R2 o Amazon S3) |
| Vistas (`FotoMixin`, `TourDeleteView`, `DestinationDeleteView`) | Atender la página web: formularios, mensajes y redirecciones | Cambia el comportamiento de la pantalla |
| `cargar_catalogo` | Cargar o limpiar el catálogo de ejemplo | Cambian los datos de ejemplo |

| Antes | Después |
|---|---|
| `storage.delete()` estaba en 4 lugares | Está en **una sola** clase |
| La regla "fotos de un tour" estaba copiada en la vista y en el comando | Está en un solo método: `del_tour()` |
| Las vistas mezclaban la página web con el manejo de archivos | Las vistas solo coordinan |
| Pasar las fotos a otro servicio obligaba a revisar vistas y comandos | Solo cambia `AlmacenFotos` |

---

## 4. Resumen general de la S

| Zona | Clases nuevas | Responsabilidad que se separó |
|---|---|---|
| HubSpot | `MapperContacto`, `MapperContactoDeLead`, `MapperContactoRegistrado`, `MapperDeal` | **Cómo** se arma una ficha de HubSpot frente a **de dónde** salen sus datos |
| Panel del CRM | `Grafica`, `GraficaColumnas`, `Sparkline`, `GraficaBarras`, `PanelMetricas` | **Dibujar** frente a **calcular** |
| Fotos | `AlmacenFotos` | **Manejar archivos** frente a **atender la página web** |

En el código, cada una de estas clases lleva encima dos líneas de comentario:

```python
# SOLID (S): la base sabe armar un Contact; cada subclase solo dice de dónde salen el nombre, el email y el perfil.
# Antes: propiedades_contacto() y propiedades_contacto_registrado() repetían la misma receta; ver docs/principios-solid-s.md (S.1).
class MapperContacto(ABC):
```

- `SOLID (S):` dice **cómo** se aplicó el principio.
- `Antes:` dice **qué había antes** y en qué sección de este documento está el código original completo.

**Verificación:**
- Los 253 tests automáticos del backend pasan contra una base de datos local (SQLite).
- El analizador de código Pylint da 10/10 en los archivos modificados.
