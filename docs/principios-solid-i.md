# I: Principio de Segregación de Interfaces (Interface Segregation)

Este documento explica cómo se aplicó la **I** de SOLID en la integración con HubSpot. Igual que los anteriores ([S](principios-solid-s.md), [O](principios-solid-o.md), [L](principios-solid-l.md)), está escrito para que se entienda **sin saber programar**.

> Lo que ve el usuario no cambió: lo que se envía a HubSpot es exactamente igual. Los tests automáticos pasan (257: los 254 de antes más 3 nuevos que comprueban las interfaces).

---

## 1. ¿Qué dice el principio?

> **Nadie debería depender de métodos que no usa.**

Es mejor tener **varias interfaces pequeñas y específicas** que **una grande que lo abarque todo**.

### ¿Qué es una "interfaz"?

Una **interfaz** es una **lista de lo que algo sabe hacer**, sin decir cómo lo hace. Es como el **puesto de trabajo** en una oferta de empleo: "se busca alguien que sepa conducir, cobrar y atender clientes". No dice quién, solo qué debe saber hacer.

En Python se escribe como una clase abstracta (`ABC`) cuyos métodos son todos `@abstractmethod`: casillas obligatorias sin contenido.

### Analogía

Una tienda busca a alguien **solo para cobrar en caja**. Si la oferta de empleo pide "saber cobrar, conducir camiones, programar y hablar japonés" porque "así es el puesto completo de la empresa":

- Casi nadie la cumple, aunque **cobrar** sea lo único que necesitan.
- El cajero tendría que "saber" cosas que **jamás usará**.
- Si cambia lo de conducir camiones, se reescribe la oferta de cajero, que no tenía nada que ver.

Lo correcto es separar las ofertas: "Cajero" pide solo cobrar; "Conductor" pide solo conducir. Una persona que sepa las dos cosas puede ocupar los dos puestos.

### ¿Qué ganamos?

- **Cada pieza declara exactamente lo que necesita.** Leyendo una línea se sabe de qué depende.
- **Es más fácil sustituir o simular piezas:** un sustituto (por ejemplo, en los tests) solo tiene que cumplir la interfaz pequeña que se le pide.
- **Los cambios no se propagan:** si cambia algo de los Deals, no afecta a quien solo trabaja con personas.

---

## 2. Dónde se aplicó

| # | Zona | Archivos |
|---|---|---|
| I.1 | Cliente de HubSpot | `integrations/hubspot/interfaces.py` (nuevo), `client.py`, `services.py` y `tests.py` |

Además, la I ya estaba aplicada en los **mixins del CRM** (ver la sección 4).

---

## I.1: Las interfaces del cliente de HubSpot

**Archivos:** [`interfaces.py`](../src/Quinana.Api/apps/integrations/hubspot/interfaces.py) (nuevo), [`client.py`](../src/Quinana.Api/apps/integrations/hubspot/client.py), [`services.py`](../src/Quinana.Api/apps/integrations/hubspot/services.py) y [`tests.py`](../src/Quinana.Api/apps/integrations/hubspot/tests.py)

### Contexto: el "cartero" de HubSpot

`HubSpotClient` es la clase que **habla por internet con HubSpot** (el "cartero" de la [S.1](principios-solid-s.md#s1-el-traductor-de-hubspot-mapperpy)). Sabe hacer 7 cosas, que en realidad son de **dos temas distintos**:

| Tema | Métodos |
|---|---|
| **Personas** (Contacts) | `buscar_contacto_por_email`, `crear_contacto`, `actualizar_contacto` |
| **Oportunidades de venta** (Deals) | `buscar_deal_por_lead_id`, `crear_deal`, `actualizar_deal`, `asociar_deal_con_contacto` |

Y hay **dos usuarios** del cartero (los sincronizadores de la [L.1](principios-solid-l.md#l1-los-sincronizadores-de-hubspot)):

| Usuario | Qué envía | Qué métodos usa de verdad |
|---|---|---|
| `SincronizadorLeads` (cotizaciones) | Persona **y** oportunidad de venta | Los 7 |
| `SincronizadorContactos` (viajeros registrados) | **Solo** la persona | Solo los 3 de personas |

### Antes

No había interfaces. Todo el código recibía "**un cliente**", sin decir qué necesitaba de él:

```python
class Sincronizador(ABC):
    def __init__(self, client):        # ¿qué tiene que saber hacer este client? No lo dice.
        self.client = client
```

```python
# tests.py: el HubSpot falso tenía que implementar los 7 métodos, siempre
class FakeHubSpot:
    def buscar_contacto_por_email(self, email): ...
    def crear_contacto(self, props): ...
    def actualizar_contacto(self, cid, props): ...
    def buscar_deal_por_lead_id(self, lead_id): ...
    def crear_deal(self, props): ...
    def actualizar_deal(self, did, props): ...
    def asociar_deal_con_contacto(self, did, cid): ...
```

**Problemas:**

- **Dependencia invisible y excesiva:** `SincronizadorContactos` solo envía personas, pero en la práctica "dependía" de un cliente con los 7 métodos. Nada en el código decía que solo necesitaba 3.
- **Sustitutos más caros:** para probar el envío de personas había que fabricar un falso con los 7 métodos, incluidos los de Deals, que nunca se llaman.
- **Errores tardíos:** si alguien pasaba un cliente incompleto, el fallo aparecía **a mitad de un envío** ("no existe el método `crear_deal`"), con el registro ya bloqueado.

### Después

#### Dos interfaces pequeñas: `interfaces.py`

```python
class ClienteContactos(ABC):
    """Lo mínimo para enviar una PERSONA (Contact) a HubSpot."""

    @abstractmethod
    def buscar_contacto_por_email(self, email): ...      # devuelve {"id": ..., "properties": {...}} o None
    @abstractmethod
    def crear_contacto(self, propiedades): ...           # crea el Contact y devuelve {"id": ...}
    @abstractmethod
    def actualizar_contacto(self, contact_id, propiedades): ...


class ClienteDeals(ABC):
    """Lo mínimo para enviar una OPORTUNIDAD DE VENTA (Deal) a HubSpot."""

    @abstractmethod
    def buscar_deal_por_lead_id(self, lead_id): ...
    @abstractmethod
    def crear_deal(self, propiedades): ...
    @abstractmethod
    def actualizar_deal(self, deal_id, propiedades): ...
    @abstractmethod
    def asociar_deal_con_contacto(self, deal_id, contact_id): ...
```

Son las dos "ofertas de empleo" separadas: una para quien sabe de **personas** y otra para quien sabe de **Deals**. No tienen código: solo dicen **qué** hay que saber hacer.

#### El cliente real cumple las dos: `client.py`

```python
class HubSpotClient(ClienteContactos, ClienteDeals):   # "ocupa los dos puestos"
    ...
```

Su código no cambió; ahora **declara** qué interfaces cumple. Como hereda de dos clases abstractas, Python comprueba que implemente los 7 métodos: si faltara uno, no se podría crear.

#### Cada sincronizador declara lo que necesita: `services.py`

```python
class Sincronizador(ABC):
    clientes_requeridos = ()            # qué interfaces del cliente usa de verdad cada hija

    def __init__(self, client):
        faltan = [i.__name__ for i in self.clientes_requeridos if not isinstance(client, i)]
        if faltan:                      # avisa al crearlo, no a mitad de un envío
            raise TypeError(f"{type(self).__name__} necesita un cliente que implemente {', '.join(faltan)}.")
        self.client = client


class SincronizadorLeads(Sincronizador):
    clientes_requeridos = (ClienteContactos, ClienteDeals)   # envía persona Y oportunidad de venta


class SincronizadorContactos(Sincronizador):
    clientes_requeridos = (ClienteContactos,)                # solo envía personas: no le hace falta saber de Deals
```

Paso a paso, cuando se crea un sincronizador:

1. Mira su lista `clientes_requeridos`.
2. Comprueba, con `isinstance`, si el cliente recibido cumple cada interfaz de la lista.
3. Si falta alguna, **avisa en ese mismo momento** con un mensaje claro. Por ejemplo: *"SincronizadorLeads necesita un cliente que implemente ClienteDeals."*

#### Los sustitutos de los tests: `tests.py`

El HubSpot falso de los tests se dividió **igual que las interfaces**:

```python
class FakeContactos(ClienteContactos):
    """Solo sabe de personas."""
    def buscar_contacto_por_email(self, email): ...
    def crear_contacto(self, props): ...
    def actualizar_contacto(self, cid, props): ...


class FakeHubSpot(FakeContactos, ClienteDeals):
    """HubSpot completo en memoria: personas (heredado) + oportunidades de venta."""
    def buscar_deal_por_lead_id(self, lead_id): ...
    def crear_deal(self, props): ...
    def actualizar_deal(self, did, props): ...
    def asociar_deal_con_contacto(self, did, cid): ...
```

Y hay 3 tests nuevos que **demuestran el principio**:

| Test | Qué comprueba |
|---|---|
| `test_los_contactos_funcionan_con_un_cliente_que_solo_sabe_de_personas` | `SincronizadorContactos` funciona con `FakeContactos`, que **no sabe nada de Deals** |
| `test_las_cotizaciones_rechazan_un_cliente_sin_deals` | `SincronizadorLeads` rechaza ese mismo cliente **al crearse**, con un mensaje que menciona `ClienteDeals` |
| `test_el_cliente_real_cumple_las_dos_interfaces` | `HubSpotClient` es a la vez `ClienteContactos` y `ClienteDeals` |

### Resumen de I.1

```
interfaces.py
├── ClienteContactos   (3 métodos: personas)
└── ClienteDeals       (4 métodos: oportunidades de venta)

HubSpotClient(ClienteContactos, ClienteDeals)     ← el real cumple las dos
FakeContactos(ClienteContactos)                   ← falso de tests: solo personas
FakeHubSpot(FakeContactos, ClienteDeals)          ← falso de tests: las dos

SincronizadorContactos  → exige ClienteContactos
SincronizadorLeads      → exige ClienteContactos + ClienteDeals
```

| Antes | Después |
|---|---|
| "Un cliente" sin decir qué necesitaba de él | Cada sincronizador **declara** las interfaces que usa |
| Quien solo envía personas dependía también de los métodos de Deals | `SincronizadorContactos` solo exige `ClienteContactos` |
| Un falso de tests siempre necesitaba los 7 métodos | Para probar personas basta un falso de 3 métodos |
| Un cliente incompleto fallaba a mitad del envío | Falla **al crear** el sincronizador, con un mensaje claro |

---

## 3. Cómo se relaciona con las otras letras

- **Con la S:** la S separa **clases** por responsabilidad; la I separa **listas de capacidades** (interfaces) por quién las usa.
- **Con la L:** cualquier cliente que cumpla `ClienteContactos` puede **sustituir** a otro en `SincronizadorContactos`, sea el real, el falso de los tests o uno futuro.
- **Con la D (la siguiente):** las interfaces son las "abstracciones" de las que dependerá el código en vez de depender de `HubSpotClient` directamente.

---

## 4. La I ya estaba en los mixins del CRM

**Archivo:** [`src/Quinana.Api/apps/crm/mixins.py`](../src/Quinana.Api/apps/crm/mixins.py)

Un **mixin** es una pieza pequeña de comportamiento que una vista puede "sumar" heredándola. El CRM tiene tres, cada uno con un solo propósito:

| Mixin | Qué aporta |
|---|---|
| `StaffRequiredMixin` | Solo deja entrar al personal y marca la sección activa del menú |
| `FiltroMixin` | Filtros de búsqueda en las listas |
| `FichaFlotanteMixin` | Mostrar la ficha en una ventana flotante |

Cada vista hereda **solo los que usa**. Por ejemplo, la lista de tours usa `StaffRequiredMixin` + `FiltroMixin`, pero no `FichaFlotanteMixin`. Si existiera un único "MixinDelCRM" con todo, cada vista cargaría con filtros y fichas flotantes aunque no los necesitara. Es la misma idea que las interfaces, aplicada a vistas.

---

## 5. Resumen general de la I

| Zona | Clases nuevas | Qué se separó |
|---|---|---|
| HubSpot | `ClienteContactos`, `ClienteDeals` (y en tests, `FakeContactos`) | Las capacidades de **personas** frente a las de **oportunidades de venta** |

En el código, cada interfaz lleva encima las dos líneas de siempre:

```python
# SOLID (I): dos interfaces pequeñas en vez de una grande; cada quien depende solo de los métodos que usa.
# Antes: todo el código recibía «un cliente» con los 7 métodos de HubSpot, aunque solo usara 3; ver docs/principios-solid-i.md (I.1).
class ClienteContactos(ABC):
```

**Verificación:**
- Los 257 tests automáticos del backend pasan contra una base de datos local (SQLite), incluidos los 3 nuevos de interfaces.
- Pylint da 10/10 en los archivos modificados.
