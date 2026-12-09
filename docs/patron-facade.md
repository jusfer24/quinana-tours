# Patrón Facade (Fachada)

Este documento explica cómo se aplicó el patrón **Facade** en la integración con HubSpot. Está escrito para que se entienda **sin saber programar**. El índice de todos los patrones está en [patrones-de-diseno.md](patrones-de-diseno.md).

> La primera versión la escribió Justin en `dev` (`facade_Hubspot.py`). Aquí se adaptó al código de HubSpot ya refactorizado con SOLID, se renombró a `fachada.py` y pasó a usarse en los **dos** lugares que hablan con HubSpot, no solo en el comando.
>
> Lo que ve el usuario no cambió: las cotizaciones y los viajeros llegan a HubSpot igual que antes, y el comando `sincronizar_hubspot` imprime el mismo informe. Pasan los 285 tests del backend.

---

## 1. ¿Qué es el patrón Facade?

> **Poner una puerta sencilla delante de un conjunto de piezas complicadas, para que quien lo usa hable solo con la puerta.**

"Fachada" es la cara de un edificio: desde la calle ves una puerta, no las tuberías ni los cables.

### Analogía: la recepción de un hotel

- Llamas a recepción y dices: "**mándenme una toalla y despiértenme a las 7**".
- Detrás hay lavandería, limpieza, el turno de noche y una central telefónica.
- Tú **no necesitas saber** quién hace qué ni en qué orden.
- Si el hotel cambia de lavandería, **tú sigues llamando al mismo número**.
- La recepción **no lava toallas**: solo sabe a quién pedírselo.

### Las piezas del patrón

| Pieza | Qué es | En nuestro código |
|---|---|---|
| **La fachada** | La única puerta, con pocas opciones y fáciles | `SincronizadorHubSpot` |
| **El subsistema** | Las piezas que hacen el trabajo de verdad | `HubSpotClient`, `SincronizadorLeads`, `SincronizadorContactos`, `SincronizadorConReintentos` |
| **Los clientes** | Quienes usan la fachada | El comando `sincronizar_hubspot` y el envío inmediato (`inmediato.py`) |

La clave: la fachada **no añade lógica nueva**. Solo junta las piezas en el orden correcto y delega.

---

## 2. Dónde se aplicó: la integración con HubSpot

### Contexto

Hay dos caminos que mandan datos a HubSpot:

1. **El envío inmediato** (`inmediato.py`): justo después de guardar una cotización o registrar un viajero, en segundo plano y con un reintento.
2. **El comando** `python manage.py sincronizar_hubspot`: recorre por lotes todo lo que quedó pendiente.

Para mandar algo, cada camino necesita varias piezas: crear el **cliente** con el token, elegir el **sincronizador** correcto (cotizaciones o viajeros) y, en el envío inmediato, envolverlo con los **reintentos**.

### Antes

```python
# inmediato.py
def _ejecutar(clase, pk):
    sincronizador = clase(HubSpotClient())
    SincronizadorConReintentos(sincronizador, INTENTOS, ESPERA_SEGUNDOS).sincronizar(pk)

def enviar_lead(lead):
    _al_confirmar(services.SincronizadorLeads, lead.pk)
```

```python
# management/commands/sincronizar_hubspot.py
COLAS = {
    "cotizaciones": ("Cotizaciones", SincronizadorLeads),
    "contactos": ("Viajeros registrados", SincronizadorContactos),
}

def handle(self, *args, **options):
    client = HubSpotClient()
    for clave, (titulo, clase) in COLAS.items():
        if solo in (None, clave):
            errores += self._informe(titulo, clase(client).sincronizar_lote(tamano_lote=lote))
```

Explicado:

- **Los dos** caminos sabían cómo se arma la integración: qué cliente crear, qué clase usar para cada cola y (el inmediato) cómo poner los reintentos.
- Si mañana cambia cómo se crea el cliente o se agrega una tercera cola, hay que tocar **los dos** archivos y acordarse de hacerlo igual.
- El comando, cuyo trabajo es **imprimir un informe**, también decidía qué clase procesa cada cola.

### Después

#### 1) La fachada ([integrations/hubspot/fachada.py](../src/Quinana.Api/apps/integrations/hubspot/fachada.py))

```python
COTIZACIONES = "cotizaciones"
CONTACTOS = "contactos"


class SincronizadorHubSpot:
    colas = {COTIZACIONES: SincronizadorLeads, CONTACTOS: SincronizadorContactos}

    def __init__(self, client=None):
        self._client = client or HubSpotClient()

    def sincronizar_cotizaciones(self, lote=100): ...
    def sincronizar_viajeros(self, lote=100): ...
    def sincronizar_todo(self, lote=100, solo=None): ...
    def enviar_ahora(self, cola, registro_id, intentos=2, espera_segundos=3): ...
```

- `colas` es la tabla "nombre de la cola → quién la procesa". Ahora vive **en un solo lugar**.
- `__init__`: crea el cliente real, o usa el que le pasen (los tests le pasan uno falso). Si falta el token, falla **aquí mismo**, antes de tocar ningún registro.
- Las opciones de la "recepción" son cuatro y se entienden por su nombre:
  - `sincronizar_cotizaciones` y `sincronizar_viajeros`: procesan una cola por lotes.
  - `sincronizar_todo`: las dos colas, o solo una con `solo=`.
  - `enviar_ahora`: un solo registro, ya, con reintentos (usa el [Decorator](patron-decorator.md) por dentro).
- `max(1, lote)`: si alguien pide lotes de 0, se corrige a 1 en vez de no hacer nada.

#### 2) El envío inmediato solo pide "envía esto ya" ([inmediato.py](../src/Quinana.Api/apps/integrations/hubspot/inmediato.py))

```python
def _ejecutar(cola, pk):
    try:
        SincronizadorHubSpot().enviar_ahora(cola, pk, INTENTOS, ESPERA_SEGUNDOS)
    except Exception:
        logger.exception(...)
    finally:
        connection.close()

def enviar_lead(lead):
    _al_confirmar(COTIZACIONES, lead.pk)
```

- Ya no nombra el cliente, ni las clases de sincronizador, ni el decorador de reintentos. Solo dice **qué cola** y **qué registro**.

#### 3) El comando solo imprime ([sincronizar_hubspot.py](../src/Quinana.Api/apps/integrations/hubspot/management/commands/sincronizar_hubspot.py))

```python
TITULOS = {COTIZACIONES: "Cotizaciones", CONTACTOS: "Viajeros registrados"}

def handle(self, *args, **options):
    fachada = SincronizadorHubSpot()
    resumenes = fachada.sincronizar_todo(lote=options["lote"], solo=options["solo"])
    errores = sum(self._informe(TITULOS[cola], resumen) for cola, resumen in resumenes.items())
```

- El comando pide "sincroniza todo" y se dedica a lo suyo: **escribir el informe** en la consola.

### Resumen

| Antes | Después |
|---|---|
| Dos archivos sabían armar cliente + sincronizador (+ reintentos) | Solo la fachada lo sabe |
| La tabla "cola → clase" estaba en el comando | Está en `SincronizadorHubSpot.colas` |
| Agregar una cola nueva tocaba el comando y el envío inmediato | Se agrega una línea en `colas` (y su título en el comando) |
| El envío inmediato importaba `HubSpotClient`, `services` y `reintentos` | Importa solo la fachada |

---

## 3. Qué se corrigió de la primera versión

La versión original (`facade_Hubspot.py`, en `dev`) tenía la idea correcta, pero:

| Problema | Arreglo |
|---|---|
| Llamaba a `services.sincronizar_pendientes()` y `services.sincronizar_contactos_pendientes()`, que el refactor SOLID convirtió en las clases `SincronizadorLeads` y `SincronizadorContactos`: al fusionar, se rompía | Usa esas clases |
| Decía ser "el único punto de entrada", pero el envío inmediato seguía armando su propio cliente | El envío inmediato también la usa (`enviar_ahora`) |
| Sus tests `FachadaTests` no fijaban la configuración de HubSpot: pasaban con el `.env` de quien los corría y fallaban sin él | Llevan `@override_settings(**HUBSPOT)` como las demás clases de tests |
| Nombre de archivo `facade_Hubspot.py`, mezcla de inglés y mayúsculas | `fachada.py`, como el resto de archivos en español y minúsculas |
| Docstrings de varias líneas | Comentarios de una línea, según el CLAUDE.md |

> Al fusionar `dev` en esta rama hay que **borrar** `facade_Hubspot.py`: lo reemplaza `fachada.py`.

---

## 4. Facade frente a otros patrones del proyecto

- **`HubSpotClient` también es una fachada**, pero más pequeña: esconde URLs, cabeceras y códigos HTTP detrás de métodos como `crear_contacto(...)`. `SincronizadorHubSpot` está **un piso más arriba**: esconde el cliente, las colas y los reintentos.
- **Decorator** ([patron-decorator.md](patron-decorator.md)): la funda de reintentos **tiene la misma forma** que lo que envuelve. La fachada, en cambio, **ofrece una forma nueva y más simple**.
- **Strategy** ([patron-strategy.md](patron-strategy.md)): la tabla `colas` se parece a `AGRUPACION_POR_PERIODO`, pero aquí no se elige "una forma de hacer lo mismo", sino **qué cola** procesar.

---

## 5. Relación con SOLID

- **S (responsabilidad única):** el comando imprime, el hilo cuida el hilo, y solo la fachada sabe armar la integración.
- **D (inversión de dependencias):** la fachada recibe el cliente desde fuera (`client=None`); los tests le pasan uno falso.
- **L (sustitución):** la fachada usa `sincronizar_lote()` igual para las dos colas, sin preguntar cuál es.

---

## 6. Tests

En [integrations/hubspot/tests.py](../src/Quinana.Api/apps/integrations/hubspot/tests.py), clase `FachadaTests`:

- `sincronizar_todo()` procesa las dos colas, en orden: cotizaciones y luego viajeros.
- `solo=CONTACTOS` no toca las cotizaciones.
- Un lote de 0 se corrige a 1 y procesa todo igual.
- `enviar_ahora()` envía solo ese registro; los demás siguen pendientes.
- Sin token, falla al crearse.

Los tests del comando y del envío inmediato ahora simulan el cliente en `integrations.hubspot.fachada.HubSpotClient`, que es donde se crea.
