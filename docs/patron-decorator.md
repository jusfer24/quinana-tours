# Patrón Decorator (Decorador)

Este documento explica cómo se aplicó el patrón **Decorator** en el envío a HubSpot. Está escrito para que se entienda **sin saber programar**. El índice de todos los patrones está en [patrones-de-diseno.md](patrones-de-diseno.md).

> Lo que ve el usuario no cambió: si HubSpot tarda en responder, el envío se reintenta una vez tras 3 segundos, igual que antes. Los tests que ya probaban el reintento siguen pasando, y se sumaron 5 que prueban el decorador solo.

---

## 1. ¿Qué es el patrón Decorator?

> **Envolver un objeto en otro que tiene la misma forma, para sumarle algo sin tocar el original.**

"Decorar" aquí no significa adornar, sino **añadir una capa**.

### Analogía: la funda del celular

- Al celular le pones una **funda antigolpes**.
- Lo sigues usando **exactamente igual**: llamas, escribes, haces fotos.
- Pero ahora, además, **aguanta caídas**.
- El celular **no cambió por dentro**: la protección está en la funda.
- Puedes **quitarle** la funda cuando quieras, o ponerle **otra encima** (un protector de pantalla).

### Las piezas del patrón

| Pieza | Qué es | En nuestro código |
|---|---|---|
| **La forma común** | Lo que el original y la funda saben hacer | `Sincronizable` |
| **El original** | El que hace el trabajo de verdad | `Sincronizador` (y sus hijas `SincronizadorLeads`, `SincronizadorContactos`) |
| **El decorador (la funda)** | Envuelve al original y le suma algo | `SincronizadorConReintentos` |

La clave es que **la funda tiene la misma forma que el celular**: quien recibe un `SincronizadorConReintentos` lo usa igual que un `Sincronizador`, llamando a `sincronizar(pk)`.

---

## 2. Dónde se aplicó: los reintentos del envío inmediato

### Contexto

Cuando un viajero pide una cotización, el sistema la manda a HubSpot **en segundo plano** (en otro hilo) para que la página no tenga que esperar. A veces HubSpot tarda más de lo normal y la petición se corta por tiempo. Casi siempre, **un segundo intento** funciona.

Hay dos caminos que envían a HubSpot:

1. **El envío inmediato** (`inmediato.py`): manda una sola cotización justo después de guardarla. Este **sí** reintenta.
2. **El comando** `sincronizar_hubspot`: recorre todas las pendientes por lotes. Este **no** reintenta en el momento, porque la siguiente ejecución del comando ya las vuelve a tomar.

### Antes

```python
# inmediato.py
def _ejecutar(clase, pk):
    try:
        for intento in range(INTENTOS):
            if clase(HubSpotClient()).sincronizar(pk) != Sync.ERROR or intento == INTENTOS - 1:
                return
            time.sleep(ESPERA_SEGUNDOS)
            clase.modelo.objects.filter(pk=pk, estado_sincronizacion=Sync.ERROR).update(
                estado_sincronizacion=Sync.PENDIENTE
            )
    except Exception:
        logger.exception(...)
    finally:
        connection.close()
```

Explicado:

- `_ejecutar` es lo que corre dentro del hilo en segundo plano.
- Hacía **tres cosas mezcladas**:
  1. Cuidar el hilo: atrapar cualquier error y cerrar la conexión a la base de datos (`finally`).
  2. Crear el cliente real de HubSpot.
  3. **La lógica de reintentos**: el `for`, comprobar si salió `ERROR`, esperar con `time.sleep`, y volver a dejar el registro como `PENDIENTE` para que el siguiente intento lo tome.
- La lógica de reintentos estaba **atrapada** ahí: si otro lugar quisiera reintentar, tendría que **copiar** el bucle.
- Para probar los reintentos había que simular el hilo, el cliente, la conexión y la espera, todo a la vez.

### Después

#### 1) La forma común: `Sincronizable` ([services.py](../src/Quinana.Api/apps/integrations/hubspot/services.py))

```python
class Sincronizable(ABC):
    modelo = None

    @abstractmethod
    def sincronizar(self, registro_id):
        """Devuelve COMPLETADO, ERROR o None."""


class Sincronizador(Sincronizable):
    ...  # el de siempre, ahora hereda de Sincronizable
```

- `Sincronizable` dice lo mínimo que hay que saber hacer: tener un `modelo` (qué tabla es) y `sincronizar(registro_id)`.
- `Sincronizador`, que ya existía, ahora **hereda** de ella. No cambió nada más.

#### 2) La funda: `SincronizadorConReintentos` ([reintentos.py](../src/Quinana.Api/apps/integrations/hubspot/reintentos.py))

```python
class SincronizadorConReintentos(Sincronizable):
    def __init__(self, envuelto, intentos=2, espera_segundos=3):
        if not isinstance(envuelto, Sincronizable):
            raise TypeError("Solo se puede envolver algo que sea Sincronizable.")
        self.envuelto = envuelto
        self.intentos = intentos
        self.espera_segundos = espera_segundos

    @property
    def modelo(self):
        return self.envuelto.modelo

    def sincronizar(self, registro_id):
        for intento in range(1, self.intentos + 1):
            resultado = self.envuelto.sincronizar(registro_id)
            if resultado != Sync.ERROR or intento == self.intentos:
                return resultado
            time.sleep(self.espera_segundos)
            self.modelo.objects.filter(pk=registro_id, estado_sincronizacion=Sync.ERROR).update(
                estado_sincronizacion=Sync.PENDIENTE
            )
```

Línea por línea:

- `class SincronizadorConReintentos(Sincronizable)`: la funda **también es** `Sincronizable`. Por eso se usa igual que el original.
- `__init__(self, envuelto, ...)`: recibe **lo que va a envolver** (el celular), cuántas veces intentar y cuánto esperar entre intentos.
- `isinstance(envuelto, Sincronizable)`: solo acepta cosas con la forma correcta. Incluso puede envolver **otro decorador** (funda sobre funda).
- `modelo` con `@property`: si alguien le pregunta "¿qué tabla eres?", responde lo mismo que el envuelto. Por fuera se ve idéntico.
- `sincronizar(...)`:
  - Le pide al **envuelto** que haga el trabajo real.
  - Si salió bien (o ya no quedan intentos), devuelve el resultado.
  - Si salió `ERROR`, espera, devuelve el registro a `PENDIENTE` (el sincronizador real solo toma registros pendientes) y vuelve a intentar.

#### 3) El hilo queda limpio ([inmediato.py](../src/Quinana.Api/apps/integrations/hubspot/inmediato.py))

```python
def _ejecutar(clase, pk):
    try:
        sincronizador = clase(HubSpotClient())
        SincronizadorConReintentos(sincronizador, INTENTOS, ESPERA_SEGUNDOS).sincronizar(pk)
    except Exception:
        logger.exception(...)
    finally:
        connection.close()
```

- Ahora `_ejecutar` solo hace lo suyo: crear el sincronizador, **ponerle la funda** y cuidar el hilo.
- El comando `sincronizar_hubspot` sigue usando el sincronizador **sin funda**, porque no necesita reintentar en el momento.

> Después: poner la funda pasó a la fachada (`SincronizadorHubSpot.enviar_ahora`), y `_ejecutar` solo la llama. El decorador no cambió; ver [patron-facade.md](patron-facade.md).

### Resumen

| Antes | Después |
|---|---|
| El bucle de reintentos vivía dentro de `_ejecutar` | Vive en su propia clase, `SincronizadorConReintentos` |
| `_ejecutar` mezclaba hilo, cliente y reintentos | `_ejecutar` solo cuida el hilo |
| Para reintentar en otro lugar había que copiar el bucle | Se envuelve cualquier `Sincronizable` |
| Probar los reintentos exigía simular el hilo entero | `ReintentosTests` prueba la funda sola, con un sincronizador de mentira |

---

## 3. ¿Por qué no simplemente heredar?

Se podría haber creado `SincronizadorLeadsConReintentos(SincronizadorLeads)` y `SincronizadorContactosConReintentos(SincronizadorContactos)`. Pero eso:

- **Duplica** clases: una versión con reintentos por cada sincronizador.
- **Fija** la decisión al escribir el código: no se puede elegir "con o sin reintentos" en el momento de usarlo.

Con el decorador hay **una sola** clase de reintentos que sirve para todos, y quien lo usa decide si poner la funda o no.

---

## 4. Relación con SOLID

- **S:** reintentar es una responsabilidad aparte del sincronizar.
- **O:** se suma comportamiento sin modificar `Sincronizador`.
- **L:** el decorado se usa en cualquier lugar donde se espera un `Sincronizable`.
- **D:** el decorador depende de la abstracción `Sincronizable`, no de una clase concreta.

---

## 5. Tests

En [integrations/hubspot/tests.py](../src/Quinana.Api/apps/integrations/hubspot/tests.py), clase `ReintentosTests`. Usan un `SincronizadorDeMentira` que devuelve los resultados que se le indiquen:

- Si sale bien a la primera, **no reintenta** ni espera.
- Un `ERROR` seguido de `COMPLETADO`: reintenta **una vez** y espera 3 segundos entre medio.
- Nunca pasa del máximo de intentos.
- Por fuera **se ve igual** que lo que envuelve (es `Sincronizable` y tiene el mismo `modelo`).
- Rechaza envolver algo que no sea `Sincronizable`.

Los tests anteriores `test_un_fallo_pasajero_se_reintenta_una_vez` y `test_si_falla_dos_veces_queda_en_error` siguen pasando sin cambios en lo que comprueban.
