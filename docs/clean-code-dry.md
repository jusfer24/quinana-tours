# Clean Code: DRY ("No te repitas")

Este documento explica la regla **DRY** de Clean Code y cómo se aplica en Quinana Tours. Igual que los documentos de SOLID ([S](principios-solid-s.md), [O](principios-solid-o.md)), está escrito para que se entienda **sin saber programar**.

DRY no es una de las letras de SOLID: es una regla de **Clean Code** ("código limpio"). Pero aparece todo el tiempo junto a SOLID, y a veces parece que chocan. Este documento explica cuándo algo **sí** es repetición y cuándo **solo se parece**.

---

## 1. ¿Qué dice la regla?

> **DRY = *Don't Repeat Yourself*, "No te repitas".**
> Cada **conocimiento** del sistema debe estar escrito en **un solo lugar**.

La palabra clave es **conocimiento**, no "líneas de código". Un *conocimiento* es una regla o un dato que, si cambia, hay que corregir. Por ejemplo:

- "El email se guarda en minúsculas y sin espacios".
- "Un aviso de viaje es urgente si faltan 14 días o menos".
- "Las fotos de un tour son su portada más su galería".

Si ese conocimiento está **copiado en dos sitios**, el día que cambie hay que acordarse de corregir los dos. Si se olvida uno, el sistema queda **incoherente**: una pantalla dice una cosa y otra dice otra.

### Analogía

Una empresa tiene el teléfono de atención al cliente escrito en la web, en las facturas y en los correos. Si cada departamento lo copió a mano, el día que cambie el número alguien se olvidará de actualizar uno de los tres. Lo correcto es que **los tres lo lean de un solo sitio**.

### La prueba para saber si algo se repite

Pregúntate:

> **"Si mañana cambia esta regla de negocio, ¿cuántos sitios del código tengo que tocar?"**

- **Uno:** está bien, aunque haya código que se *parezca*.
- **Más de uno:** hay repetición de conocimiento y conviene unificarla.

---

## 2. Repetición de verdad frente a "solo se parece"

Es el error más común al aplicar DRY: **unir cosas que se parecen por fuera pero que son distintas por dentro**.

| | Repetición de verdad | Solo se parece |
|---|---|---|
| **Qué se repite** | La **misma regla**, el mismo conocimiento | La **forma**: mismos nombres de métodos o estructura similar |
| **Si cambia una…** | …la otra **también** tiene que cambiar | …la otra **no** cambia, porque son reglas independientes |
| **Qué hacer** | Unificar en un solo lugar | Dejarlo así: es un contrato común, no una copia |

**Unir lo que solo se parece es peor que la repetición.** Si se juntan dos reglas distintas en una sola función llena de `if`, cada cambio en una arriesga romper la otra, y aparece justo el problema que SOLID intenta evitar.

---

## 3. Caso real: los avisos del panel ¿se repiten?

**Archivo:** [`src/Quinana.Api/apps/crm/avisos.py`](../src/Quinana.Api/apps/crm/avisos.py)

### La duda

Al aplicar la [O](principios-solid-o.md#o2-los-avisos-del-panel-de-inicio), los avisos del panel quedaron como tres clases que se ven muy parecidas:

```python
class AvisoSinResponsable(ReglaAviso):
    orden = 1
    def candidatos(self, abiertas): ...
    def describir(self, lead): ...

class AvisoViajeCercano(ReglaAviso):
    orden = 2
    def candidatos(self, abiertas): ...
    def describir(self, lead): ...

class AvisoSinMovimiento(ReglaAviso):
    orden = 3
    def candidatos(self, abiertas): ...
    def describir(self, lead): ...
```

La pregunta es razonable: *"¿No estamos escribiendo lo mismo tres veces para cambiar algo mínimo? ¿No rompe eso DRY?"*

### La respuesta: no se repiten; tienen el mismo "enchufe"

Las tres tienen **la misma forma** porque las tres deben responder a las mismas dos preguntas que exige la clase base `ReglaAviso`:

1. `candidatos()`: ¿qué cotizaciones cumplen mi regla?
2. `describir()`: ¿qué mensaje muestro y de qué tipo?

Esa forma común es el **contrato**, el "enchufe" de la [analogía de la regleta](principios-solid-o.md#analogía). Que tres aparatos tengan el mismo enchufe no significa que sean el mismo aparato.

Lo que importa es lo que va **dentro** de cada método, y eso es distinto en cada una:

| | `AvisoSinResponsable` | `AvisoViajeCercano` | `AvisoSinMovimiento` |
|---|---|---|---|
| **Qué busca** | Sin responsable y creada hace más de 24 h | Viaje en 30 días o menos | Sin actividad en 5 días |
| **Campo que mira** | `responsable` y `created_at` | `fecha_estimada` | `ultima` (última actividad) |
| **Hacia dónde mira el tiempo** | Al pasado (horas) | Al futuro (días) | Al pasado (días) |
| **Orden** | Las que más esperan primero | El viaje más próximo primero | La más quieta primero |
| **Texto** | "3 días" o "30 h", según cuánto lleve | "viaja en 12 días" o "ya pasó la fecha" | "hace 6 días" |
| **Tipo** | Siempre urgente | **Depende**: urgente si faltan 14 días o menos | Siempre de atención |

**Ninguna línea de lógica se repite.** Cada clase es un conocimiento distinto del negocio.

### Lo que sí era común está una sola vez

Lo que de verdad se repetiría entre las tres reglas está escrito **una única vez**:

| Conocimiento común | Dónde vive (una sola vez) |
|---|---|
| Cómo se apunta una regla en la lista | `ReglaAviso.__init_subclass__()` |
| Cómo se ordenan por gravedad | `ReglaAviso.todas()` |
| Que cada regla conozca la hora y el día de hoy | `ReglaAviso.__init__()` |
| Recorrer las reglas y que cada cotización salga una sola vez | `PanelMetricas._avisos()` |

### Aplicando la prueba

| Si mañana cambia… | ¿Cuántos sitios se tocan? |
|---|---|
| "Sin responsable" pasa a ser 48 h en vez de 24 h | **1**: `AvisoSinResponsable` |
| "Urgente" pasa a ser 7 días antes del viaje en vez de 14 | **1**: `AvisoViajeCercano` |
| "Sin movimiento" pasa a ser 3 días | **1**: la constante `DIAS_SIN_MOVIMIENTO` |
| Una cotización puede mostrar todos sus avisos, no solo el más grave | **1**: `PanelMetricas._avisos()` |
| Se agrega un cuarto aviso | **0** sitios existentes: se escribe una clase nueva |

Cada cambio va a **un solo lugar**, así que **DRY se cumple**.

### ¿Qué pasaría si las unificáramos?

Si se juntaran las tres reglas en una sola clase "para no repetir", quedaría algo así:

```python
class Aviso:
    def candidatos(self, abiertas, tipo_regla):
        if tipo_regla == "sin_responsable":
            ...
        elif tipo_regla == "viaje_cercano":
            ...
        elif tipo_regla == "sin_movimiento":
            ...
```

Con eso:

- **Se rompe la [O](principios-solid-o.md):** un aviso nuevo obliga a editar esta clase y añadir otro `elif`.
- **Se rompe la [S](principios-solid-s.md):** una clase con tres razones para cambiar.
- **Hay más riesgo:** tocar la rama de "viaje cercano" puede romper sin querer la de "sin responsable".

Por eso, **unir lo que solo se parece no es DRY: es acoplar**.

### El trozo que sí se parece, y por qué se deja

Hay **una línea** con la misma estructura en las tres reglas: `abiertas.filter(...).order_by(...)`. Se podría subir a la base para que cada regla solo dijera *qué filtra* y *por qué campo ordena*:

```python
class ReglaAviso(ABC):
    def candidatos(self, abiertas):                        # escrito una vez, en la base
        return abiertas.filter(self.condicion()).order_by(self.ordenar_por)

class AvisoViajeCercano(ReglaAviso):
    orden = 2
    ordenar_por = "fecha_estimada"
    def condicion(self):
        return Q(fecha_estimada__lte=self.hoy + timedelta(days=DIAS_VIAJE_CERCANO))
    def describir(self, lead): ...
```

**Decisión: no se hizo**, por tres motivos:

1. **El ahorro es mínimo:** una línea por regla.
2. **Se lee peor:** aparecen conceptos nuevos (`condicion()` devuelve un objeto `Q` de Django, y `ordenar_por` es un texto) y para entender una regla hay que leer también la base.
3. **Es menos flexible:** una regla futura que necesite algo más que "filtrar y ordenar" (por ejemplo, excluir o calcular un dato) quedaría encorsetada.

Clean Code también dice: **la claridad gana a la brevedad**. Repetir la *forma* de una línea para que cada regla se lea sola de arriba abajo es una decisión razonable.

---

## 4. Dónde se aplica DRY en el proyecto

En el código, cada aplicación de DRY está marcada con un comentario `# Clean Code (DRY): ...`.

### Backend (Django)

| Archivo | Qué se unificó |
|---|---|
| [`integrations/hubspot/services.py`](../src/Quinana.Api/apps/integrations/hubspot/services.py) (`_guardar_estado`) | Un solo guardado del estado de sincronización para cotizaciones y contactos, porque los dos modelos comparten esos campos |
| [`integrations/hubspot/services.py`](../src/Quinana.Api/apps/integrations/hubspot/services.py) (`Sincronizador`) | Cotizaciones y contactos comparten el bloqueo, el manejo de errores, el guardado y el bucle por lotes; solo cambia `enviar()` ([L.1](principios-solid-l.md#l1-los-sincronizadores-de-hubspot)) |
| [`accounts/autenticacion.py`](../src/Quinana.Api/apps/accounts/autenticacion.py) (`Autenticador`) | El login del sitio y el del CRM comparten la receta (validar, iniciar sesión, responder); solo cambian la verificación y la duración de la sesión ([L.2](principios-solid-l.md#l2-el-inicio-de-sesión)) |
| [`integrations/hubspot/mapper.py`](../src/Quinana.Api/apps/integrations/hubspot/mapper.py) (`MapperContacto`) | La receta para armar un Contact de HubSpot estaba copiada en dos funciones; ahora está una vez en la clase base ([S.1](principios-solid-s.md#s1-el-traductor-de-hubspot-mapperpy)) |
| [`tours/almacen.py`](../src/Quinana.Api/apps/tours/almacen.py) (`del_tour`) | "Las fotos de un tour son su portada más su galería" estaba copiado en una vista y en un comando ([S.3](principios-solid-s.md#s3-el-encargado-de-las-fotos-almacenpy)) |
| [`tours/views.py`](../src/Quinana.Api/apps/tours/views.py) (`TourFormularioMixin`) | Crear y editar un tour comparten toda la configuración; solo cambian el permiso y el mensaje |
| [`crm/forms.py`](../src/Quinana.Api/apps/crm/forms.py) | El estilo de los campos del panel se define una vez para todos los formularios |
| [`crm/views_clientes.py`](../src/Quinana.Api/apps/crm/views_clientes.py) | Reutiliza la validación del parámetro `next` (a dónde volver) en vez de repetirla |

### Frontend (Astro / TypeScript)

| Archivo | Qué se unificó |
|---|---|
| [`cloudflare/django-proxy.js`](../src/Quinana.Web/cloudflare/django-proxy.js) | Las cinco rutas de `functions/` reutilizan este proxy en vez de repetirlo |
| [`src/lib/api.ts`](../src/Quinana.Web/src/lib/api.ts) | POST y DELETE comparten el token CSRF, la lectura de la respuesta y el manejo de errores |
| [`src/lib/dom.ts`](../src/Quinana.Web/src/lib/dom.ts) | Funciones de ayuda que estaban copiadas en `TourDetalle`, `BotonesFlotantes` y `CotizarPagina` |
| [`src/lib/formato.ts`](../src/Quinana.Web/src/lib/formato.ts) | Un solo formato de precio, tanto al generar el sitio como en el filtro del catálogo |
| [`src/lib/tours.ts`](../src/Quinana.Web/src/lib/tours.ts) | Tours, destinos y categorías se piden y fallan igual; solo cambia la ruta |

---

## 5. Resumen

| Idea | En una frase |
|---|---|
| **Qué es DRY** | Cada conocimiento del sistema escrito en un solo lugar |
| **La prueba** | "Si cambia esta regla, ¿cuántos sitios toco?" Si es uno, está bien |
| **Repetición de verdad** | La misma regla copiada: se unifica |
| **Solo se parece** | Misma forma, reglas distintas: se deja, porque es un contrato común |
| **El error a evitar** | Unir lo que solo se parece en una función con `if`, porque rompe la S y la O |
| **Claridad frente a brevedad** | Si ahorrar una línea hace el código más difícil de entender, no compensa |
