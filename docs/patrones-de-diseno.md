# Patrones de diseño en el backend

Un **patrón de diseño** es una **solución con nombre para un problema que se repite** en programación. Es como una receta de cocina conocida: si alguien dice "esto es un Decorator", cualquier programador entiende la idea sin leer todo el código. Los más conocidos son los 23 del libro *Design Patterns* (1994), de cuatro autores apodados la *Gang of Four*.

Este documento es el **índice**. Los patrones aplicados a propósito tienen su propio archivo; los que aparecieron al aplicar [SOLID](principios-solid-s.md) se explican aquí brevemente.

---

## 1. Aplicados a propósito

| Patrón | Dónde | Qué resuelve | Documento |
|---|---|---|---|
| **Strategy** | `crm/agrupaciones.py` | La gráfica del inicio agrupa por semanas o por meses sin un `if` en el panel | [patron-strategy.md](patron-strategy.md) |
| **Decorator** | `integrations/hubspot/reintentos.py` | Sumar reintentos a cualquier sincronizador sin tocarlo | [patron-decorator.md](patron-decorator.md) |
| **Template Method** | `BorradoSeguroMixin` en `tours/views.py` | Las tres pantallas de borrado comparten el orden de los pasos | [patron-template-method.md](patron-template-method.md) |
| **Command** | `crm/acciones_beneficio.py` | Retirar y reactivar un beneficio son comandos, igual que las acciones de una cotización | [patron-command.md](patron-command.md) |
| **Specification** | `crm/criterios.py` | Los filtros de cotizaciones, tours y clientes son criterios reutilizables en vez de filas de `if` | [patron-specification.md](patron-specification.md) |
| **Facade** | `integrations/hubspot/fachada.py` | Una sola puerta para sincronizar con HubSpot: el comando y el envío inmediato no arman cliente, colas ni reintentos | [patron-facade.md](patron-facade.md) |

---

## 2. Los que ya existían gracias a SOLID

| Patrón | Dónde | Idea en una línea | Vino de |
|---|---|---|---|
| **Template Method** | `MapperContacto.propiedades()`, `Sincronizador.sincronizar()`, `Autenticador.entrar()` | La madre fija los pasos y las hijas llenan los huecos | [S](principios-solid-s.md), [L](principios-solid-l.md) |
| **Command** | `AccionLead` y sus hijas (`crm/acciones.py`) | Cada acción del panel es un objeto con `ejecutar()` | [O](principios-solid-o.md), ahora en [patron-command.md](patron-command.md) |
| **Registry** (registro) | `RegistroPorClave` (`crm/registro.py`, compartido por las dos familias de comandos) y `ReglaAviso` | Cada clase nueva se apunta sola en la lista | [O](principios-solid-o.md), [patron-command.md](patron-command.md) |
| **Null Object** (objeto nulo) | `SinNotificador` (`crm/notificadores.py`) | Un objeto que "no hace nada" en vez de preguntar `if notificador is None` | [D](principios-solid-d.md) |
| **Observer** (observador) | Señales `post_save` y `NotificadorCotizaciones` | "Cuando pase algo, avisa a quien esté escuchando" | [D](principios-solid-d.md) |
| **Facade** (fachada) | `HubSpotClient` | Una puerta sencilla delante de la API complicada de HubSpot (la fachada de toda la integración está en [patron-facade.md](patron-facade.md)) | [I](principios-solid-i.md) |
| **Dependency Injection** (inyección de dependencias) | `Sincronizador(client)` | El objeto recibe sus herramientas desde fuera | [D](principios-solid-d.md) |

### Explicación corta de cada uno

- **Command:** en vez de una función con `if accion == "cerrar"… elif "reabrir"…`, cada acción es un objeto (`AccionCerrar`, `AccionReabrir`…) con el mismo botón `ejecutar()`. Es como los **botones de un control remoto**: el control no sabe qué hace cada botón, solo lo pulsa.
- **Registry:** cuando se escribe una clase hija nueva, se apunta sola en una lista (`_registradas`). Es como **firmar en el libro de visitas** al entrar: nadie tiene que ir anotándote.
- **Null Object:** si no hay integración, el CRM usa `SinNotificador`, que acepta el aviso y no hace nada. Es como un **enchufe con tapa**: puedes "enchufar" sin que pase nada, y no tienes que preguntar antes si hay aparato.
- **Observer:** el CRM avisa "esta cotización cambió" y quien esté suscrito reacciona (hoy, HubSpot). Es como **seguir a una cuenta**: te llegan sus publicaciones sin que tengas que preguntar.
- **Facade:** `HubSpotClient` esconde URLs, cabeceras, tokens y códigos de error detrás de métodos sencillos como `crear_contacto(...)`. Es como la **recepción de un hotel**: pides "una toalla" y no necesitas saber dónde está la lavandería.
- **Dependency Injection:** el sincronizador no fabrica su cliente; se lo dan. Es como un **taladro sin broca**: quien lo usa le pone la broca adecuada (la real o una de prueba).

---

## 3. Cómo se marcan en el código

Igual que SOLID, encima de cada clase aparece una línea con el prefijo `Patrón (Nombre):` y otra con `Antes:` que enlaza al documento:

```python
# Patrón (Strategy): cada forma de partir el tiempo es una clase intercambiable; el panel elige una y la usa igual.
# Antes: tramos(desde, hasta, dias) con un if dias <= 90 (semanas) / else (meses); ver docs/patron-strategy.md
class Agrupacion(ABC):
```
