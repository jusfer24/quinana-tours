# D: Principio de Inversión de Dependencias (Dependency Inversion)

Este documento explica cómo se aplicó la **D** de SOLID en el CRM y en la integración con HubSpot. Igual que los anteriores ([S](principios-solid-s.md), [O](principios-solid-o.md), [L](principios-solid-l.md), [I](principios-solid-i.md)), está escrito para que se entienda **sin saber programar**.

> Lo que ve el usuario no cambió: cuando el equipo cambia la etapa de una cotización, cierra o reabre, HubSpot se entera exactamente igual que antes. Los tests automáticos pasan (261: los 257 de antes más 4 nuevos que comprueban la inversión).

---

## 1. ¿Qué dice el principio?

> **Las partes importantes del sistema no deben depender de los detalles. Ambas deben depender de un acuerdo (una abstracción).**

Dicho de otra forma:

- Las **partes de alto nivel** son las que contienen **las reglas del negocio**. Aquí es el **CRM**: "una cotización se cierra", "se reabre", "cambia de etapa".
- Los **detalles** son **las herramientas concretas** que usamos hoy y podríamos cambiar mañana. Aquí es **HubSpot**: un servicio externo, con su forma de hablar por internet.

Lo normal sería que lo importante "llame" al detalle directamente. La D dice: **dale la vuelta**. Lo importante define **qué necesita** (un contrato) y el detalle **se adapta** a ese contrato.

### ¿Qué significa "depender"?

En código, A **depende** de B cuando A **escribe el nombre de B** para usarlo (un `import`). Si B cambia de nombre, desaparece o falla al cargar, A se rompe. La "flecha de dependencia" va de A hacia B.

### Analogía: el enchufe de la pared

Tu casa (lo importante) tiene **enchufes**. El enchufe es un **acuerdo**: "dos patitas, 110 voltios".

- La casa **no sabe** qué vas a conectar: una lámpara, un cargador, una licuadora.
- Cada aparato **se fabrica para cumplir** el acuerdo del enchufe.
- Si cambias la lámpara por otra marca, **no rompes la pared**.

Ahora imagina lo contrario: la lámpara **soldada** directo a los cables de la pared. Funciona, pero para cambiarla hay que romper la pared, y para probar si la instalación funciona necesitas **esa** lámpara exacta.

En nuestro código:

| Analogía | Código |
|---|---|
| La casa | El CRM (`crm/services.py`) |
| El enchufe (el acuerdo) | `NotificadorCotizaciones` (`crm/notificadores.py`) |
| La lámpara | `NotificadorHubSpot` (`integrations/hubspot/notificador.py`) |
| Enchufar la lámpara | `notificadores.registrar(NotificadorHubSpot())` en `apps.py` |
| Probar el enchufe con un tester | `NotificadorEspia` en los tests del CRM |

### ¿Por qué se llama "inversión"?

Porque **la flecha se invierte**:

```
Antes:   CRM ──importa──▶ HubSpot                  (lo importante depende del detalle)

Ahora:   CRM ──usa──▶ NotificadorCotizaciones ◀──cumple── HubSpot
                      (el acuerdo vive en el CRM)
```

Ahora es **HubSpot** quien escribe el nombre de algo del CRM (`from crm.notificadores import NotificadorCotizaciones`), y el CRM **ya no menciona HubSpot en ninguna parte**.

### ¿Qué ganamos?

- **El CRM se puede probar solo**, sin HubSpot, sin internet y sin hilos en segundo plano.
- **Cambiar o quitar la integración no toca el CRM.** Si mañana se usa otro CRM externo (Pipedrive, Zoho…), se escribe otra clase que cumpla el contrato y se registra. `crm/services.py` no cambia ni una línea.
- **Si la integración no está instalada, el CRM sigue funcionando** (usa `SinNotificador`, que no hace nada).

---

## 2. Dónde se aplicó

| # | Dónde | Qué se invirtió |
|---|---|---|
| D.1 | `crm/services.py` → `crm/notificadores.py` + `integrations/hubspot/notificador.py` | El CRM ya no importa HubSpot; HubSpot se enchufa al CRM |
| D.2 | `integrations/hubspot/services.py` (`Sincronizador`) + tests | El sincronizador recibe el cliente desde fuera, nunca lo fabrica por dentro |

---

## D.1: El CRM avisa "a quien esté enchufado"

### Contexto: ¿qué pasa cuando el equipo mueve una cotización?

En el panel interno, una operadora puede:

1. **Cambiar la etapa** de una cotización (por ejemplo, de "Nueva" a "Cotizada").
2. **Cerrarla** como ganada o perdida.
3. **Reabrirla**.

Cada una de esas acciones está en `crm/services.py` (`cambiar_estado`, `cerrar`, `reabrir`). Además de guardar el cambio, **HubSpot tiene que enterarse**, para que el Deal (la oportunidad de venta en HubSpot) muestre la misma etapa.

### Antes

```python
# crm/services.py
from integrations.hubspot import inmediato as hubspot      # ← el CRM nombra a HubSpot

def _reencolar_para_hubspot(lead):
    LeadCotizacion.objects.filter(pk=lead.pk).update(
        estado_sincronizacion=LeadCotizacion.EstadoSincronizacion.PENDIENTE
    )
    hubspot.enviar_lead(lead)

def cambiar_estado(lead, nuevo, autor):
    ...
    _reencolar_para_hubspot(lead)
```

Explicado línea por línea:

- `from integrations.hubspot import inmediato as hubspot`: el CRM **trae** el módulo de HubSpot que envía en segundo plano. Desde aquí el CRM **depende** de HubSpot.
- `_reencolar_para_hubspot(lead)`: una función auxiliar que hacía dos cosas propias de HubSpot:
  - Marcaba la cotización como **PENDIENTE** de sincronizar (un dato que solo le importa a la integración).
  - Llamaba a `hubspot.enviar_lead(lead)`, que programa el envío en un hilo aparte cuando la base de datos confirma el cambio.
- `cambiar_estado`, `cerrar` y `reabrir` llamaban a esa función al final.

**El problema:**

- El CRM (las reglas del negocio) sabía **cómo** funciona la sincronización con HubSpot: el campo `estado_sincronizacion`, el valor `PENDIENTE` y la función `enviar_lead`.
- Para probar "cerrar una cotización" había que cargar toda la integración de HubSpot.
- Si HubSpot se reemplazara, habría que **editar el CRM**.

### Después

#### 1) El contrato vive en el CRM: `crm/notificadores.py`

```python
class NotificadorCotizaciones(ABC):
    @abstractmethod
    def cotizacion_cambiada(self, lead):
        """Cada sistema externo decide qué hacer cuando el CRM cambia una cotización."""
```

- `NotificadorCotizaciones` es el **enchufe**: una clase abstracta (`ABC`) que dice "quien quiera enterarse de los cambios debe saber hacer `cotizacion_cambiada(lead)`".
- `@abstractmethod` lo convierte en una **casilla obligatoria**: cualquier clase hija **tiene** que escribirla, o Python no deja crearla.
- Está en la carpeta `crm/` a propósito: **el que necesita es el que define el acuerdo**.

```python
class SinNotificador(NotificadorCotizaciones):
    def cotizacion_cambiada(self, lead):
        pass
```

- Es un aparato "que no hace nada". Se usa cuando **no hay ninguna integración** enchufada, para que el CRM no tenga que preguntar "¿hay alguien?" antes de avisar.

```python
_actual = SinNotificador()

def registrar(notificador):
    if not isinstance(notificador, NotificadorCotizaciones):
        raise TypeError(...)
    _actual = notificador

def actual():
    return _actual
```

- `_actual` guarda **qué está enchufado ahora mismo**. Empieza con `SinNotificador`.
- `registrar(...)` es **enchufar**. Revisa con `isinstance` que el aparato cumpla el contrato; si alguien intenta registrar algo que no hereda de `NotificadorCotizaciones`, falla en ese momento con un mensaje claro.
- `actual()` devuelve lo que esté enchufado.

#### 2) El CRM usa solo el contrato: `crm/services.py`

```python
from . import notificadores, origenes          # ← ya no aparece "hubspot"

def _avisar_cambio(lead):
    notificadores.actual().cotizacion_cambiada(lead)

def cambiar_estado(lead, nuevo, autor):
    ...
    _avisar_cambio(lead)
```

- El CRM dice: "a quien esté enchufado, avísale que esta cotización cambió". **No sabe ni le importa** si es HubSpot, otro sistema o nada.
- `cambiar_estado`, `cerrar` y `reabrir` siguen igual por fuera; solo cambió la función auxiliar que llaman al final.

#### 3) HubSpot cumple el contrato: `integrations/hubspot/notificador.py`

```python
from crm.notificadores import NotificadorCotizaciones   # ← ahora es HubSpot quien nombra al CRM

class NotificadorHubSpot(NotificadorCotizaciones):
    def cotizacion_cambiada(self, lead):
        LeadCotizacion.objects.filter(pk=lead.pk).update(
            estado_sincronizacion=LeadCotizacion.EstadoSincronizacion.PENDIENTE
        )
        inmediato.enviar_lead(lead)
```

- Es **la lámpara**: se fabrica para encajar en el enchufe (`hereda de NotificadorCotizaciones`).
- Su contenido es **exactamente** lo que antes hacía `_reencolar_para_hubspot`: marcar PENDIENTE y programar el envío. No cambió el comportamiento, solo **de casa**: ahora vive dentro de la carpeta de HubSpot, que es donde pertenece.
- Se usa `update()` en vez de `save()` para no pisar otros campos ni interferir con una sincronización que esté en curso.

#### 4) Se enchufa al arrancar: `integrations/hubspot/apps.py`

```python
class HubspotConfig(AppConfig):
    def ready(self):
        from crm import notificadores
        from . import signals
        from .notificador import NotificadorHubSpot

        notificadores.registrar(NotificadorHubSpot())
```

- `ready()` es un método que **Django llama una vez al arrancar**, cuando todas las apps están cargadas.
- Ahí la app de HubSpot **se enchufa sola** al CRM. Si un día se quita `integrations.hubspot` de `INSTALLED_APPS`, esta línea no se ejecuta, el CRM se queda con `SinNotificador` y sigue funcionando.

### Resumen de D.1

| Antes | Después |
|---|---|
| `crm/services.py` importaba `integrations.hubspot.inmediato` | `crm/services.py` no menciona HubSpot |
| El CRM sabía de `estado_sincronizacion` y `enviar_lead` | Eso lo sabe solo `NotificadorHubSpot` |
| La flecha: CRM → HubSpot | La flecha: HubSpot → contrato del CRM |
| Quitar HubSpot rompía el CRM | Sin HubSpot, el CRM usa `SinNotificador` |
| Probar el CRM cargaba la integración | Se prueba con un `NotificadorEspia` |

---

## D.2: El sincronizador recibe su cliente, no lo fabrica

### Contexto

`Sincronizador` (creado en la [L](principios-solid-l.md)) es la clase que decide **qué** enviar a HubSpot. Para enviarlo usa un **cliente**: el objeto que habla por internet con HubSpot (`HubSpotClient`).

### Antes

```python
def sincronizar_pendientes(client=None, tamano_lote=100):
    return _sincronizar_lote(client or HubSpotClient(), ...)
```

- `client=None` significa "si no me das un cliente, no pasa nada".
- `client or HubSpotClient()` significa "**si no me diste uno, fabrico yo el real**".

Es una dependencia **escondida**: si un test olvidaba pasar el cliente falso, el código fabricaba en silencio el cliente real e intentaba conectarse a HubSpot de verdad.

### Después

```python
class Sincronizador(ABC):
    clientes_requeridos = ()

    def __init__(self, client):
        faltan = [i.__name__ for i in self.clientes_requeridos if not isinstance(client, i)]
        if faltan:
            raise TypeError(...)
        self.client = client
```

- `__init__(self, client)`: el cliente es **obligatorio**. No hay `None`, no hay "fabrico uno por si acaso".
- Además, el sincronizador comprueba que el cliente cumpla las **interfaces** que necesita (`ClienteContactos`, `ClienteDeals`, de la [I](principios-solid-i.md)). Depende de **abstracciones**, no de `HubSpotClient`.

¿Quién fabrica entonces el cliente real? Solo **los bordes** del sistema, los puntos donde el programa empieza a trabajar:

```python
# inmediato.py: el hilo en segundo plano
clase(HubSpotClient()).sincronizar(pk)

# management/commands/sincronizar_hubspot.py: el comando de consola
client = HubSpotClient()
clase(client).sincronizar_lote(tamano_lote=lote)
```

> Después: los dos bordes delegan en la fachada `SincronizadorHubSpot`, que es ahora el único lugar que fabrica el cliente real (y acepta uno de prueba). Ver [patron-facade.md](patron-facade.md).

Y los tests fabrican el suyo:

```python
services.SincronizadorLeads(FakeHubSpot()).sincronizar(lead.pk)
```

En la analogía: el sincronizador es un **aparato con cable y enchufe**, no uno con su propia planta eléctrica escondida dentro. Quien lo usa decide a qué corriente conectarlo.

### Los dobles de prueba

Gracias a D.1 y D.2, ambos lados se prueban **sin HubSpot real**:

| Qué se prueba | Doble usado | Archivo |
|---|---|---|
| Que el CRM avise al cambiar, cerrar y reabrir | `NotificadorEspia`: anota cada aviso en una lista | `crm/tests.py` |
| Que el CRM funcione sin integración | `SinNotificador` | `crm/tests.py` |
| Que solo se acepte quien cumple el contrato | `object()`, que no cumple nada | `crm/tests.py` |
| Que HubSpot se enchufe al arrancar | El registro real | `integrations/hubspot/tests.py` |
| Que los sincronizadores envíen bien | `FakeHubSpot`, `FakeContactos` | `integrations/hubspot/tests.py` |

```python
class NotificadorEspia(notificadores.NotificadorCotizaciones):
    def __init__(self):
        self.avisados = []

    def cotizacion_cambiada(self, lead):
        self.avisados.append(lead.pk)
```

El espía cumple el contrato igual que `NotificadorHubSpot`, pero en vez de enviar a internet **apunta** a quién le avisaron. El test cambia la etapa, cierra y reabre una cotización, y comprueba que se apuntaron 3 avisos.

---

## 3. Cómo se relaciona con las otras letras

- **Con la S:** la S ya había sacado la lógica del CRM a `crm/services.py`; la D termina el trabajo sacando de ahí lo que era de HubSpot.
- **Con la O:** para agregar otro sistema externo se **añade** una clase nueva que cumpla `NotificadorCotizaciones`; el CRM no se modifica.
- **Con la L:** `NotificadorHubSpot`, `SinNotificador` y `NotificadorEspia` son intercambiables: el CRM los usa igual y funciona con cualquiera.
- **Con la I:** las interfaces `ClienteContactos` y `ClienteDeals` son justamente las abstracciones de las que depende `Sincronizador` en D.2.

---

## 4. Resumen general de la D

| Zona | Clases nuevas | Qué se invirtió |
|---|---|---|
| CRM ↔ HubSpot | `NotificadorCotizaciones`, `SinNotificador`, `NotificadorHubSpot` | El CRM define el contrato; HubSpot lo cumple y se registra |
| Sincronización | (ya existía `Sincronizador`) | El cliente se inyecta desde los bordes, sin fabricarlo por dentro |

En el código, cada pieza lleva encima las dos líneas de siempre:

```python
# SOLID (D): el CRM define qué necesita (avisar que una cotización cambió) y el detalle (HubSpot) se adapta a este contrato.
# Antes: crm/services.py importaba integrations.hubspot.inmediato y lo llamaba directo; ver docs/principios-solid-d.md (D.1)
class NotificadorCotizaciones(ABC):
```

**Verificación:**
- Los 261 tests automáticos del backend pasan contra una base de datos local (SQLite), incluidos los 4 nuevos de la D.
- Pylint no da avisos nuevos en los archivos modificados (solo queda el aviso previo del `import signals` en `apps.py`, que se importa por su efecto al cargar).
- `grep hubspot crm/services.py` ya no encuentra ningún import de la integración.
