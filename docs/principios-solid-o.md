# O: Principio Abierto/Cerrado (Open/Closed)

Este documento explica cómo se aplicó la **O** de SOLID en el CRM de Quinana Tours (Django). Igual que el de la [S](principios-solid-s.md), está escrito para que se entienda **sin saber programar**: primero la idea, después cada cambio con cómo estaba **antes**, cómo quedó **después** y **qué mejora** representa.

> Lo que ve el usuario no cambió: las acciones de la ficha de una cotización y los avisos del panel funcionan exactamente igual. Los tests automáticos pasan (254, uno más que en la fase S: se añadió el de "reabrir una cotización").

---

## 1. ¿Qué dice el principio?

> **El código debe estar abierto a extensión y cerrado a modificación.**

Dicho de otra forma: para **agregar** algo nuevo debería bastar con **escribir código nuevo** (por ejemplo, una clase nueva), **sin editar** el código que ya funciona.

### Analogía

Piensa en una **regleta de enchufes**. Si quieres conectar una lámpara nueva, la enchufas en un hueco libre: **no abres la regleta** ni cambias sus cables. La regleta está:

- **Abierta a extensión:** acepta aparatos nuevos.
- **Cerrada a modificación:** no hay que tocarla por dentro para usarla.

Lo que lo hace posible es que todos los aparatos respetan **el mismo enchufe** (la misma forma). En programación, ese "enchufe común" es una **clase base** que define qué métodos debe tener cada pieza.

### ¿Qué ganamos?

- **Menos riesgo:** el código que ya funciona y ya está probado no se vuelve a editar, así que no se puede romper sin querer.
- **Cambios pequeños y aislados:** una funcionalidad nueva es un bloque nuevo y separado, fácil de revisar.
- **Contrato claro:** la clase base dice exactamente qué tiene que tener cada pieza nueva.

---

## 2. Conceptos nuevos (además del [mini-diccionario de la S](principios-solid-s.md#2-mini-diccionario))

| Término | Qué significa |
|---|---|
| **Registro** | Una lista donde las piezas se anotan solas, como una lista de asistencia. Quien necesita las piezas lee la lista en vez de conocerlas una por una. |
| **`__init_subclass__`** | Un método especial de Python que se ejecuta **automáticamente cada vez que alguien crea una subclase**. Aquí se usa para que cada clase hija se apunte sola en el registro. |
| **`@classmethod`** | Un método que pertenece al **molde** y no a un objeto fabricado. Se puede usar sin fabricar nada: `AccionLead.buscar("nota")`. |
| **Atributo de clase** | Un dato fijo escrito en el molde, como `clave = "nota"` o `orden = 1`. Todas las piezas fabricadas con ese molde lo comparten. |
| **Polimorfismo** | Que piezas distintas se usen **de la misma forma**. Todas las acciones se ejecutan con `accion.ejecutar()`, sea una nota o un pago, y cada una hace lo suyo. |

---

## 3. Dónde se aplicó

| # | Zona | Archivos | Qué se puede extender sin modificar |
|---|---|---|---|
| O.1 | Acciones sobre una cotización | `crm/acciones.py` (nuevo) y `crm/views.py` | Agregar una acción nueva a la ficha de la cotización |
| O.2 | Avisos del panel de inicio | `crm/avisos.py` (nuevo) y `crm/metricas.py` | Agregar un tipo de aviso nuevo |

---

## O.1: Las acciones de la ficha de una cotización

**Archivos:** [`src/Quinana.Api/apps/crm/acciones.py`](../src/Quinana.Api/apps/crm/acciones.py) (nuevo) y [`src/Quinana.Api/apps/crm/views.py`](../src/Quinana.Api/apps/crm/views.py)

### Contexto: ¿qué son las acciones?

Cuando alguien del equipo abre una cotización en el CRM, ve la **ficha** del cliente con botones y pequeños formularios para trabajarla:

| Acción | Qué hace | ¿Tiene formulario? | Permiso necesario |
|---|---|---|---|
| **estado** | Avanza la cotización en el embudo (Nueva → En seguimiento → Cotizada → Negociación) | Sí: elegir el estado | Modificar cotizaciones |
| **asignar** | Elige a la persona responsable | Sí: elegir la persona | Modificar cotizaciones |
| **cerrar** | La cierra como ganada, perdida o cancelada | Sí: resultado y motivo | Modificar cotizaciones |
| **reabrir** | Vuelve a abrir una cotización cerrada | No | Modificar cotizaciones |
| **nota** | Escribe una nota en el historial | Sí: el texto | Modificar cotizaciones |
| **pago** | Registra un pago o abono | Sí: monto, tipo, pasarela… | Registrar pagos |

Todos los formularios de la ficha se envían a la **misma dirección**, con un campo oculto `accion` que dice cuál es (`"nota"`, `"pago"`…). La vista `LeadDetailView` recibe el envío y decide qué hacer.

### Antes

Toda la información de las acciones estaba **dentro de la vista**, repartida en **cuatro sitios distintos**:

```python
class LeadDetailView(...):

    # SITIO 1: un diccionario con el formulario y el permiso de cada acción
    ACCIONES = {
        "estado": (EstadoForm, "tours.change_leadcotizacion"),
        "asignar": (AsignarForm, "tours.change_leadcotizacion"),
        "cerrar": (CerrarForm, "tours.change_leadcotizacion"),
        "reabrir": (None, "tours.change_leadcotizacion"),
        "nota": (NotaForm, "tours.change_leadcotizacion"),
        "pago": (PagoForm, "tours.add_pagohito"),
    }

    def get_context_data(self, **kwargs):
        ...
        # SITIO 2: el formulario vacío de cada acción, escrito a mano uno por uno
        context.setdefault("form_estado", EstadoForm(initial={"estado": lead.estado_embudo}))
        context.setdefault("form_asignar", AsignarForm(initial={"responsable": lead.responsable_id}))
        context.setdefault("form_cerrar", CerrarForm())
        context.setdefault("form_nota", NotaForm())
        context.setdefault("form_pago", PagoForm())
        return context

    def post(self, request, *args, **kwargs):
        accion = request.POST.get("accion")
        if accion not in self.ACCIONES:
            return HttpResponseBadRequest("Acción no válida.")
        form_class, permiso = self.ACCIONES[accion]
        ...
        # SITIO 3: busca el método armando su nombre como texto: "_" + "nota" = "_nota"
        mensaje = getattr(self, f"_{accion}")(lead, form, request.user)
        ...

    # SITIO 4: un método por acción, todos dentro de la vista
    def _estado(self, lead, form, user): ...
    def _asignar(self, lead, form, user): ...
    def _cerrar(self, lead, form, user): ...
    def _reabrir(self, lead, form, user): ...
    def _nota(self, lead, form, user): ...
    def _pago(self, lead, form, user): ...
```

**Problemas:**

- **Para agregar una acción** (por ejemplo, "enviar la cotización por email") había que **editar la vista en 3 o 4 sitios**: el diccionario, el formulario vacío y el método nuevo. Es la vista más importante del CRM, y cada edición podía romper las otras seis acciones.
- **Los datos de una misma acción estaban dispersos:** su formulario y su permiso arriba, su formulario vacío en medio y lo que hace abajo. Para entender "la acción pago" había que leer tres partes del archivo.
- **`getattr(self, f"_{accion}")`** arma el nombre del método **como texto**. Si alguien escribía el método como `_pagos` en vez de `_pago`, Python no lo detectaba hasta que un usuario pulsara el botón.
- Había un comentario `SOLID (O)` sobre el diccionario, pero un diccionario de constantes **no deja ver** el principio: no hay clases, ni herencia, ni un contrato.

**Analogía:** es como una recepción de hotel en la que **un solo recepcionista** tiene que saber hacer el check-in, el check-out, los cambios de habitación, los pagos, las quejas… Cada servicio nuevo del hotel obliga a reentrenarlo a él.

### Después

Cada acción es **una clase propia** que hereda de una base común, `AccionLead`. La vista ya **no sabe qué acciones existen**: las busca en un registro.

> **Actualización (patrones de diseño):** el registro (`_registradas`, `__init_subclass__`, `buscar`, `todas`) se movió después a `RegistroPorClave` ([crm/registro.py](../src/Quinana.Api/apps/crm/registro.py)), porque también lo usan los comandos de beneficios. `AccionLead` lo hereda y funciona igual que se explica aquí. Ver [patron-command.md](patron-command.md#4-lo-que-se-compartió-registroporclave-registry--dry).

```
AccionLead (molde base, incompleto)   → clave, form_class, permiso, form_inicial(), es_valida(), ejecutar()
├── AccionEstado     clave = "estado"
├── AccionAsignar    clave = "asignar"
├── AccionCerrar     clave = "cerrar"
├── AccionReabrir    clave = "reabrir"     (sin formulario)
├── AccionNota       clave = "nota"
└── AccionPago       clave = "pago"        (permiso distinto: registrar pagos)
```

#### La base: `AccionLead`

```python
class AccionLead(ABC):
    clave = ""                                   # el nombre que llega en el campo oculto "accion"
    form_class = None                            # el formulario que usa (None = no tiene)
    permiso = "tours.change_leadcotizacion"      # el permiso por defecto
    _registradas = {}                            # la "lista de asistencia": clave → clase

    def __init_subclass__(cls, **kwargs):        # se ejecuta SOLO al crear cada subclase
        super().__init_subclass__(**kwargs)
        AccionLead._registradas[cls.clave] = cls  # …y la apunta en la lista

    @classmethod
    def buscar(cls, clave):                      # "¿hay alguna acción que se llame 'nota'?"
        return cls._registradas.get(clave)

    @classmethod
    def todas(cls):                              # todas las acciones apuntadas
        return list(cls._registradas.values())

    @classmethod
    def form_inicial(cls, lead):                 # el formulario vacío que se muestra en la ficha
        return cls.form_class() if cls.form_class else None

    def __init__(self, lead, user, datos=None):  # al fabricar la acción para una cotización concreta
        self.lead = lead
        self.user = user
        self.form = self.form_class(datos) if self.form_class else None

    def es_valida(self):                         # ¿los datos del formulario están bien?
        return self.form is None or self.form.is_valid()

    @abstractmethod
    def ejecutar(self):                          # CASILLA OBLIGATORIA: qué hace la acción
        """Aplica la acción y devuelve el mensaje de éxito; lanza ValueError si no se puede."""
```

Qué hace cada pieza:

| Pieza | Qué hace | Analogía |
|---|---|---|
| `clave`, `form_class`, `permiso` | Los datos de la acción, escritos **en la propia clase** | La ficha técnica de un aparato |
| `_registradas` | La lista donde se apuntan todas las acciones | La lista de asistencia |
| `__init_subclass__` | Apunta cada subclase en la lista **automáticamente**, en cuanto Python la lee | El aparato que se registra solo al enchufarlo |
| `buscar(clave)` | Encuentra la acción por su nombre | Buscar en la lista |
| `todas()` | Devuelve todas las acciones | Leer la lista entera |
| `form_inicial(lead)` | El formulario vacío para mostrar en la ficha. Por defecto, vacío; una subclase puede rellenarlo de otra forma | |
| `__init__` | Prepara la acción para **esta** cotización, **este** usuario y **estos** datos enviados | |
| `es_valida()` | Comprueba el formulario. Si la acción no tiene formulario, siempre es válida | |
| `ejecutar()` | **Obligatorio en cada hija:** hace el trabajo y devuelve el mensaje que ve el usuario | El "enchufe común" |

#### Las hijas: una clase por acción

Ejemplo sencillo, **`AccionNota`**:

```python
class AccionNota(AccionLead):
    clave = "nota"
    form_class = NotaForm

    def ejecutar(self):
        services.agregar_nota(self.lead, self.form.cleaned_data["texto"], self.user)
        return "Nota agregada al historial."
```

Se lee de arriba abajo: "se llama `nota`, usa `NotaForm` y, al ejecutarse, agrega la nota con el texto escrito y responde 'Nota agregada al historial.'". **Todo lo de la nota está junto.**

Una acción que **personaliza su formulario inicial**, **`AccionEstado`**:

```python
class AccionEstado(AccionLead):
    clave = "estado"
    form_class = EstadoForm

    @classmethod
    def form_inicial(cls, lead):                 # el selector aparece ya marcado con el estado actual
        return EstadoForm(initial={"estado": lead.estado_embudo})

    def ejecutar(self):
        services.cambiar_estado(self.lead, self.form.cleaned_data["estado"], self.user)
        return f"{self.lead.nombre_cliente}: ahora «{self.lead.get_estado_embudo_display()}»."
```

Una acción **sin formulario**, **`AccionReabrir`**:

```python
class AccionReabrir(AccionLead):
    clave = "reabrir"                            # no define form_class: hereda None

    def ejecutar(self):
        services.reabrir(self.lead, self.user)
        return "Cotización reabierta: vuelve a «En seguimiento»."
```

Una acción con **permiso distinto**, **`AccionPago`**:

```python
class AccionPago(AccionLead):
    clave = "pago"
    form_class = PagoForm
    permiso = "tours.add_pagohito"               # cambia el permiso heredado

    def ejecutar(self):
        services.registrar_pago(self.lead, self.form.save(commit=False), self.user)
        return "Pago registrado."
```

`AccionAsignar` y `AccionCerrar` siguen el mismo patrón.

**Detalle importante:** las acciones **no hacen el trabajo de fondo**; se lo piden a `services.py` (`cambiar_estado`, `agregar_nota`…). Eso es la **S** de la fase anterior: la acción traduce "lo que se envió en la pantalla" a "qué servicio llamar", y el servicio aplica la regla de negocio.

#### La vista: ya no conoce las acciones

```python
class LeadDetailView(...):

    def get_context_data(self, **kwargs):
        ...
        for clase in AccionLead.todas():                     # recorre la lista, sea cual sea
            form = clase.form_inicial(lead)
            if form is not None:
                context.setdefault(f"form_{clase.clave}", form)
        return context

    def post(self, request, *args, **kwargs):
        self.object = lead = self.get_object()
        clase = AccionLead.buscar(request.POST.get("accion"))   # 1. ¿existe esa acción?
        if clase is None:
            return HttpResponseBadRequest("Acción no válida.")
        if not request.user.has_perm(clase.permiso):            # 2. ¿tiene permiso?
            raise PermissionDenied

        accion = clase(lead, request.user, request.POST)        # 3. prepara la acción
        if not accion.es_valida():                              # 4. ¿los datos están bien?
            messages.error(request, "Revisa los datos del formulario.")
            ...
            return self.render_to_response(context, status=400)

        try:
            mensaje = accion.ejecutar()                         # 5. ¡hazlo! (cada una a su manera)
        except ValueError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, mensaje)
        ...
```

Paso a paso, cuando alguien pulsa "Registrar pago":

1. Llega `accion = "pago"`. La vista **busca** en el registro y encuentra `AccionPago`.
2. Comprueba que la persona tenga el permiso **que dice la propia acción** (`tours.add_pagohito`).
3. **Fabrica** la acción con la cotización, el usuario y los datos enviados.
4. Si el formulario tiene errores, vuelve a mostrar la ficha con los errores.
5. Si todo está bien, llama a `ejecutar()` y muestra el mensaje que devuelve.

La vista hace exactamente lo mismo con las seis acciones. **No hay ningún `if accion == "pago"`**: eso es el **polimorfismo**.

### Cómo se agrega una acción nueva ahora

Supongamos que el equipo pide "marcar como cliente VIP". Antes había que editar la vista en 3 o 4 sitios. Ahora basta con **escribir una clase nueva** en `acciones.py`:

```python
class AccionMarcarVip(AccionLead):
    clave = "vip"

    def ejecutar(self):
        services.marcar_vip(self.lead, self.user)
        return "Cliente marcado como VIP."
```

Y en la plantilla HTML, un botón que envíe `accion = "vip"`. **`LeadDetailView` no se toca:** la nueva clase se apunta sola en el registro en cuanto Python la lee.

### Resumen de O.1

| Antes | Después |
|---|---|
| Una acción nueva = editar `LeadDetailView` en 3 o 4 sitios | Una acción nueva = **una clase nueva**; la vista no se toca |
| Los datos de una acción estaban dispersos en el diccionario, el contexto y su método | Todo lo de una acción está **junto**, en su clase |
| El método se buscaba armando su nombre como texto (`"_" + accion`) | Se busca en un **registro** en el que cada clase se apunta sola |
| Un diccionario de constantes que no mostraba el principio | Una **jerarquía de clases** con un contrato claro (`ejecutar()` obligatorio) |
| La vista tenía 6 métodos que no eran de "atender la página" | La vista solo coordina: buscar, comprobar el permiso, validar, ejecutar y responder |

---

## O.2: Los avisos del panel de inicio

**Archivos:** [`src/Quinana.Api/apps/crm/avisos.py`](../src/Quinana.Api/apps/crm/avisos.py) (nuevo) y [`src/Quinana.Api/apps/crm/metricas.py`](../src/Quinana.Api/apps/crm/metricas.py)

### Contexto: ¿qué son los avisos?

En el panel de inicio del CRM hay una caja de **avisos**: las cotizaciones que necesitan atención. Hoy hay tres reglas, en este orden de gravedad:

| # | Regla | Cuándo salta | Tipo |
|---|---|---|---|
| 1 | **Sin responsable** | Lleva más de 24 h sin nadie asignado | Urgente |
| 2 | **Viaje cercano** | Sigue abierta y el viaje es dentro de 30 días o menos (o ya pasó la fecha) | Urgente si faltan 14 días o menos; si no, atención |
| 3 | **Sin movimiento** | Nadie ha hecho nada con ella en 5 días | Atención |

Una cotización **aparece una sola vez**, con su aviso **más grave**. Si no tiene responsable y además no se ha movido en 5 días, solo se muestra "Sin responsable".

### Antes

Las tres reglas estaban escritas **una tras otra** dentro de un solo método de `PanelMetricas`:

```python
DIAS_SIN_MOVIMIENTO = 5          # en metricas.py, junto a las constantes de KPIs
DIAS_VIAJE_CERCANO = 30

def _avisos(self):
    ahora, hoy = self.ahora, self.hoy
    abiertas = ...                                    # las cotizaciones no cerradas
    avisos, vistos = [], set()

    def avisar(lead, motivo, tipo):                   # añade el aviso si la cotización no salió antes
        ...

    # REGLA 1, escrita aquí
    sin_asignar = abiertas.filter(responsable__isnull=True, created_at__lt=ahora - timedelta(hours=24))
    for lead in sin_asignar.order_by("created_at"):
        horas_espera = int((ahora - lead.created_at).total_seconds() // 3600)
        texto = f"{horas_espera // 24} días" if horas_espera >= 48 else f"{horas_espera} h"
        avisar(lead, f"Sin responsable desde hace {texto}", "urgente")

    # REGLA 2, escrita aquí
    proximas = abiertas.filter(fecha_estimada__lte=hoy + timedelta(days=DIAS_VIAJE_CERCANO))
    for lead in proximas.order_by("fecha_estimada"):
        ...
        avisar(lead, f"Sigue abierta y {texto}", "urgente" if dias_viaje <= 14 else "atencion")

    # REGLA 3, escrita aquí
    quietas = abiertas.filter(ultima__lt=ahora - timedelta(days=DIAS_SIN_MOVIMIENTO))
    for lead in quietas.order_by("ultima"):
        avisar(lead, f"Sin movimiento hace {(ahora - lead.ultima).days} días", "atencion")

    return avisos
```

**Problemas:**

- **Para agregar un cuarto aviso** (por ejemplo, "cotizada hace 7 días sin respuesta del cliente") había que **editar este método**, metiendo un bloque más entre los que ya funcionaban.
- Las tres reglas **no tenían nombre propio**: eran trozos de un método largo, y para saber qué hace la regla 2 había que leer el método entero.
- **Cada regla repetía la misma estructura** (filtrar, ordenar, recorrer, armar el texto, avisar) escrita a mano.

### Después

Cada regla es **una clase propia** que hereda de `ReglaAviso`. El panel solo **recorre las reglas registradas** en orden de gravedad.

```
ReglaAviso (molde base, incompleto)   → orden, candidatos(), describir()
├── AvisoSinResponsable    orden = 1   (la más grave)
├── AvisoViajeCercano      orden = 2
└── AvisoSinMovimiento     orden = 3
```

#### La base: `ReglaAviso`

```python
class ReglaAviso(ABC):
    orden = 0                                    # menor número = más grave
    _registradas = []                            # la lista de asistencia de reglas

    def __init_subclass__(cls, **kwargs):        # cada regla nueva se apunta sola
        super().__init_subclass__(**kwargs)
        ReglaAviso._registradas.append(cls)

    @classmethod
    def todas(cls, ahora, hoy):                  # todas las reglas, ordenadas de más a menos grave
        return [regla(ahora, hoy) for regla in sorted(cls._registradas, key=lambda r: r.orden)]

    def __init__(self, ahora, hoy):              # cada regla sabe "qué hora es" y "qué día es hoy"
        self.ahora = ahora
        self.hoy = hoy

    @abstractmethod
    def candidatos(self, abiertas):              # OBLIGATORIO: ¿qué cotizaciones cumplen la regla?
        ...

    @abstractmethod
    def describir(self, lead):                   # OBLIGATORIO: ¿qué texto y qué tipo de aviso?
        ...
```

Cada regla tiene que responder **dos preguntas**:

1. **`candidatos(abiertas)`**: de todas las cotizaciones abiertas, ¿cuáles cumplen mi regla y en qué orden se muestran?
2. **`describir(lead)`**: para una de ellas, ¿qué digo? Devuelve el **motivo** (texto) y el **tipo** (`"urgente"` o `"atencion"`).

#### Las hijas: una clase por regla

**`AvisoSinResponsable`**:

```python
class AvisoSinResponsable(ReglaAviso):
    orden = 1

    def candidatos(self, abiertas):
        limite = self.ahora - timedelta(hours=24)                       # hace 24 horas
        return abiertas.filter(responsable__isnull=True, created_at__lt=limite).order_by("created_at")
        #                      ^ sin responsable        ^ creada antes de ese límite  ^ las más antiguas primero

    def describir(self, lead):
        horas = int((self.ahora - lead.created_at).total_seconds() // 3600)   # horas de espera
        texto = f"{horas // 24} días" if horas >= 48 else f"{horas} h"         # "3 días" o "30 h"
        return f"Sin responsable desde hace {texto}", "urgente"
```

**`AvisoViajeCercano`**:

```python
class AvisoViajeCercano(ReglaAviso):
    orden = 2

    def candidatos(self, abiertas):
        limite = self.hoy + timedelta(days=DIAS_VIAJE_CERCANO)          # dentro de 30 días
        return abiertas.filter(fecha_estimada__lte=limite).order_by("fecha_estimada")

    def describir(self, lead):
        dias = (lead.fecha_estimada - self.hoy).days                    # cuántos días faltan
        texto = "ya pasó la fecha" if dias < 0 else f"viaja en {dias} días"
        return f"Sigue abierta y {texto}", "urgente" if dias <= 14 else "atencion"
```

**`AvisoSinMovimiento`**:

```python
class AvisoSinMovimiento(ReglaAviso):
    orden = 3

    def candidatos(self, abiertas):
        limite = self.ahora - timedelta(days=DIAS_SIN_MOVIMIENTO)       # hace 5 días
        return abiertas.filter(ultima__lt=limite).order_by("ultima")    # última actividad antes de eso

    def describir(self, lead):
        return f"Sin movimiento hace {(self.ahora - lead.ultima).days} días", "atencion"
```

Las constantes `DIAS_SIN_MOVIMIENTO` y `DIAS_VIAJE_CERCANO` se mudaron a `avisos.py`, porque solo las usan los avisos.

#### El panel: ya no conoce las reglas

```python
def _avisos(self):
    abiertas = ...                                             # las cotizaciones no cerradas
    avisos, vistos = [], set()
    for regla in ReglaAviso.todas(self.ahora, self.hoy):       # 1. cada regla, de la más grave a la menos
        for lead in regla.candidatos(abiertas):                # 2. cada cotización que la cumple
            if lead.pk not in vistos:                          # 3. si no salió ya con un aviso más grave…
                vistos.add(lead.pk)
                motivo, tipo = regla.describir(lead)           # 4. …la regla dice qué mostrar
                avisos.append({"lead": lead, "motivo": motivo, "tipo": tipo})
    return avisos
```

Como las reglas se recorren de la más grave a la menos grave, y una cotización ya vista no se repite, **se conserva el comportamiento de antes**: cada cotización aparece una vez, con su aviso más grave.

### Cómo se agrega un aviso nuevo ahora

Supongamos que el equipo pide: "avísame de las cotizaciones que mandamos hace 7 días y el cliente no ha respondido". Basta con **una clase nueva** en `avisos.py`:

```python
class AvisoCotizadaSinRespuesta(ReglaAviso):
    orden = 4                                     # la menos grave de todas

    def candidatos(self, abiertas):
        limite = self.ahora - timedelta(days=7)
        return abiertas.filter(estado_embudo="COTIZADA", ultima__lt=limite).order_by("ultima")

    def describir(self, lead):
        return "Cotización enviada sin respuesta hace más de 7 días", "atencion"
```

**`PanelMetricas` no se toca.** La regla se apunta sola y aparece en la caja de avisos. Si se quisiera que fuera la más grave, bastaría con darle `orden = 0`.

### Resumen de O.2

| Antes | Después |
|---|---|
| Un aviso nuevo = editar `PanelMetricas._avisos()` | Un aviso nuevo = **una clase nueva**; el panel no se toca |
| Las reglas eran trozos de un método largo, sin nombre | Cada regla tiene **nombre propio** (`AvisoSinMovimiento`…) y se lee sola |
| El orden de gravedad dependía de en qué línea estaba escrito cada bloque | El orden es un dato explícito: `orden = 1, 2, 3…` |
| Las constantes de los avisos estaban mezcladas con las de los KPIs | Viven en `avisos.py`, junto a las reglas que las usan |

---

## 4. Resumen general de la O

| Zona | Clases nuevas | Qué se puede extender sin modificar |
|---|---|---|
| Ficha de una cotización | `AccionLead`, `AccionEstado`, `AccionAsignar`, `AccionCerrar`, `AccionReabrir`, `AccionNota`, `AccionPago` | Acciones nuevas sin tocar `LeadDetailView` |
| Panel de inicio | `ReglaAviso`, `AvisoSinResponsable`, `AvisoViajeCercano`, `AvisoSinMovimiento` | Avisos nuevos sin tocar `PanelMetricas` |

**El patrón común a los dos:**

1. Una **clase base abstracta** define el contrato: lo que toda pieza debe tener (`ejecutar()`, o `candidatos()` y `describir()`).
2. Cada pieza es una **subclase** con su propia lógica.
3. Las subclases se **apuntan solas** en un registro (`__init_subclass__`).
4. Quien las usa **recorre el registro** sin conocerlas una por una (polimorfismo).

Por eso el código queda **abierto** (se pueden añadir piezas) y **cerrado** (lo que las usa no se modifica).

En el código, cada clase base lleva encima dos líneas de comentario:

```python
# SOLID (O): una acción nueva es una subclase más; se registra sola y LeadDetailView no se modifica.
# Antes: diccionario ACCIONES + un método _accion por cada una dentro de LeadDetailView; ver docs/principios-solid-o.md (O.1).
class AccionLead(ABC):
```

**Verificación:**
- Los 254 tests automáticos del backend pasan contra una base de datos local (SQLite). Se añadió `test_reabrir_una_cerrada`, porque "reabrir" era la única acción que no se probaba pasando por la pantalla.
- Pylint no marca errores nuevos en los archivos modificados.
