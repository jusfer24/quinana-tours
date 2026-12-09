# L: Principio de Sustitución de Liskov (Liskov Substitution)

Este documento explica cómo se aplicó la **L** de SOLID en el backend de Quinana Tours. Igual que los de la [S](principios-solid-s.md) y la [O](principios-solid-o.md), está escrito para que se entienda **sin saber programar**.

> Lo que ve el usuario no cambió: el login del sitio, el login del CRM y el envío a HubSpot funcionan exactamente igual. Los 254 tests automáticos pasan.

---

## 1. ¿Qué dice el principio?

> **Si una pieza es "hija" de otra, debe poder usarse en su lugar sin que nada se rompa.**

Lo formuló la informática Barbara Liskov en 1987. Dicho de forma sencilla: si un código está preparado para trabajar con "un Sincronizador", tiene que funcionar **igual de bien** con *cualquier* hija de Sincronizador, sin tener que preguntar "¿cuál de ellas eres?".

### Analogía

Una empresa de alquiler de coches te promete "un coche compacto". Te pueden dar un Toyota, un Kia o un Hyundai, y **tú conduces igual**: volante, pedales, marchas en el mismo sitio. Eso es Liskov.

Si un día te dieran un "coche compacto" con los pedales al revés, o que solo arranca con una llave especial, **la promesa se rompería**: tendrías que preguntar qué coche es antes de conducirlo. Eso es justo lo que el principio prohíbe.

### El contrato

Para que las hijas sean intercambiables, la base define un **contrato**: lo que promete a quien la usa.

- **Qué recibe** (las entradas).
- **Qué devuelve** (las salidas posibles).
- **Qué errores puede lanzar.**

Una hija cumple Liskov si:

| Regla | En palabras simples | Ejemplo de violación |
|---|---|---|
| **No pide más** de lo que pide la base | Acepta las mismas entradas | La base acepta cualquier ID y la hija solo acepta IDs pares |
| **No entrega menos** de lo que promete la base | Devuelve lo que la base dice que devuelve | La base promete "COMPLETADO, ERROR o nada" y la hija devuelve un texto inventado |
| **No sorprende con errores nuevos** | Solo lanza los errores que la base anuncia | La base promete que nunca lanza errores de HubSpot y la hija sí los lanza |

### ¿Qué ganamos?

- **Quien usa la base no necesita `if`** del tipo "si es de leads, haz esto; si es de contactos, haz aquello".
- **Las hijas nuevas funcionan solas** en todos los sitios que ya usaban la base.
- **Los tests de la base protegen a todas las hijas.**

### Relación con la O

La [O](principios-solid-o.md) dice "añade piezas nuevas sin tocar lo que ya funciona". La **L** es lo que **garantiza que eso funcione**: si una pieza nueva no respetara el contrato, el código que la usa se rompería, y habría que modificarlo.

---

## 2. Dónde se aplicó

| # | Zona | Archivos | Quién usa las hijas sin saber cuál es |
|---|---|---|---|
| L.1 | Sincronización con HubSpot | `integrations/hubspot/services.py`, `inmediato.py` y el comando `sincronizar_hubspot` | El envío inmediato y el comando |
| L.2 | Inicio de sesión | `accounts/autenticacion.py` (nuevo) y `accounts/views.py` | `LoginBaseView` |

---

## L.1: Los sincronizadores de HubSpot

**Archivos:** [`services.py`](../src/Quinana.Api/apps/integrations/hubspot/services.py), [`inmediato.py`](../src/Quinana.Api/apps/integrations/hubspot/inmediato.py) y [`management/commands/sincronizar_hubspot.py`](../src/Quinana.Api/apps/integrations/hubspot/management/commands/sincronizar_hubspot.py)

### Contexto: ¿qué se sincroniza?

Hay **dos cosas** que se envían a HubSpot:

1. **Cotizaciones** (`LeadCotizacion`): cuando un turista pide una cotización, se envía como **Contact** (la persona) más **Deal** (la oportunidad de venta).
2. **Viajeros registrados** (`SincronizacionContacto`): cuando alguien crea una cuenta en el sitio, se envía solo como **Contact**.

Las dos se envían por **dos caminos**:

- **Inmediato** (`inmediato.py`): justo después de guardarse, en segundo plano, con un reintento si HubSpot tarda.
- **Por lotes** (el comando `python manage.py sincronizar_hubspot`): recorre todo lo que quedó pendiente, por ejemplo si HubSpot estaba caído.

### Antes

Había **dos funciones casi gemelas**, una para cada tipo:

```python
def sincronizar_lead(client, lead_id):
    with transaction.atomic():
        lead = (leads_pendientes().select_for_update(skip_locked=True, of=("self",))
                .select_related("tour").filter(pk=lead_id).first())   # 1. bloquea el registro
        if lead is None:
            return None
        try:
            contact_id = sincronizar_contacto(client, lead)              # 2. lo envía (esto cambia)
            deal_id = sincronizar_deal(client, lead, contact_id)
        except HubSpotError as exc:
            logger.warning("HubSpot: lead %s falló ...", ...)          # 3. maneja el error
            _guardar_estado(lead, Sync.ERROR)
            return Sync.ERROR
        _guardar_estado(lead, Sync.COMPLETADO, deal_id)                 # 4. guarda el resultado
        return Sync.COMPLETADO


def sincronizar_contacto_registrado(client, fila_id):
    with transaction.atomic():
        fila = (_contactos_pendientes().select_for_update(skip_locked=True, of=("self",))
                .select_related("usuario", "usuario__perfil_viajero").filter(pk=fila_id).first())
        if fila is None:
            return None
        try:
            props = mapper.MapperContactoRegistrado(fila.usuario).propiedades()
            contact_id = _crear_o_actualizar_contacto(client, props)
        except HubSpotError as exc:
            logger.warning("HubSpot: contacto %s falló ...", ...)
            _guardar_estado(fila, Sync.ERROR)
            return Sync.ERROR
        _guardar_estado(fila, Sync.COMPLETADO, contact_id)
        return Sync.COMPLETADO
```

Los pasos 1, 3 y 4 eran **idénticos**; solo cambiaba el paso 2. Además, quien las usaba tenía que pasar **tres piezas sueltas** que debían coincidir entre sí:

```python
# inmediato.py
_al_confirmar(services.sincronizar_lead, LeadCotizacion, lead.pk)
#             ^ la función           ^ la tabla      ^ el ID
# Si alguien pasaba sincronizar_lead con la tabla SincronizacionContacto,
# el reintento "reiniciaba" un registro de la tabla equivocada.

# el comando
if solo != "contactos":
    errores += self._informe("Cotizaciones", sincronizar_pendientes(client, ...))
if solo != "cotizaciones":
    errores += self._informe("Viajeros registrados", sincronizar_contactos_pendientes(client, ...))
```

**Problemas:**

- **El contrato no existía en ningún sitio.** Que las dos funciones devolvieran lo mismo (`COMPLETADO`, `ERROR` o `None`) y nunca lanzaran errores de HubSpot era una **casualidad**, no una promesa. Una tercera función podía romperlo sin que nadie lo notara.
- **Lógica copiada:** el bloqueo, el manejo de errores y el guardado estaban dos veces.
- **Piezas sueltas que tenían que coincidir:** la función, la tabla y las consultas de pendientes viajaban por separado.

### Después

```
Sincronizador (molde base, incompleto)   → contrato + bloqueo + errores + guardado + lotes
├── SincronizadorLeads                   → envía Contact + Deal; excluye las cotizaciones de demo
└── SincronizadorContactos               → envía solo el Contact
```

#### La base: el contrato escrito

```python
class Sincronizador(ABC):
    """Contrato: sincronizar(pk) devuelve COMPLETADO, ERROR o None (en uso por otra ejecución)
    y nunca lanza HubSpotError."""

    modelo = None          # la tabla que se sincroniza; cada hija dice cuál
    nombre = ""            # cómo aparece en el log: "lead" o "contacto"
    relacionados = ()      # tablas que se cargan junto al registro

    def __init__(self, client):
        self.client = client                                   # el "cartero" que habla con HubSpot

    def pendientes(self):                                      # por defecto, todo lo que está PENDIENTE
        return self.modelo.objects.filter(estado_sincronizacion=Sync.PENDIENTE)

    @abstractmethod
    def enviar(self, registro):
        """OBLIGATORIO: manda el registro a HubSpot y devuelve el ID que HubSpot le dio;
        solo puede lanzar HubSpotError."""

    def sincronizar(self, registro_id):                        # LA RECETA, escrita una sola vez
        with transaction.atomic():
            registro = (self.pendientes().select_for_update(...)
                        .select_related(*self.relacionados).filter(pk=registro_id).first())
            if registro is None:
                return None                                    # promesa: None = otra ejecución lo tiene
            try:
                hubspot_id = self.enviar(registro)             # lo ÚNICO que cambia entre hijas
            except HubSpotError as exc:
                logger.warning("HubSpot: %s %s falló ...", self.nombre, ...)
                _guardar_estado(registro, Sync.ERROR)
                return Sync.ERROR                              # promesa: el error se convierte en ERROR
            _guardar_estado(registro, Sync.COMPLETADO, hubspot_id)
            return Sync.COMPLETADO

    def sincronizar_lote(self, tamano_lote=100):               # recorre todos los pendientes
        ...
```

Ahora el contrato **está escrito** (en el docstring de la clase y en el de `enviar()`) y **lo hace cumplir la propia base**:

- Las hijas **solo** implementan `enviar()`.
- El bloqueo, la captura de errores y los valores de retorno están en la base. **Ninguna hija puede romperlos**, porque no los toca.

#### Las hijas

```python
class SincronizadorLeads(Sincronizador):
    modelo = LeadCotizacion
    nombre = "lead"
    relacionados = ("tour",)

    def pendientes(self):                    # acota la consulta: las cotizaciones de demo nunca salen
        return super().pendientes().exclude(email_cliente__iendswith=DOMINIO_DEMO)

    def enviar(self, registro):
        contact_id = sincronizar_contacto(self.client, registro)    # primero la persona…
        return sincronizar_deal(self.client, registro, contact_id)  # …después la oportunidad de venta


class SincronizadorContactos(Sincronizador):
    modelo = SincronizacionContacto
    nombre = "contacto"
    relacionados = ("usuario", "usuario__perfil_viajero")

    def enviar(self, registro):
        props = mapper.MapperContactoRegistrado(registro.usuario).propiedades()
        return _crear_o_actualizar_contacto(self.client, props)
```

**¿`SincronizadorLeads.pendientes()` rompe Liskov al cambiar la consulta?** No. Sigue devolviendo "registros pendientes de su tabla", solo que **menos** (sin los de demo). No pide nada nuevo a quien lo usa ni devuelve algo de otro tipo. Es como un coche compacto que no admite remolque: sigue siendo un coche compacto que se conduce igual.

#### Quien las usa: sin preguntar cuál es

**El envío inmediato** (`inmediato.py`) ahora recibe **una sola pieza**, la clase, en vez de tres sueltas:

```python
def _ejecutar(clase, pk):
    for intento in range(INTENTOS):
        if clase(HubSpotClient()).sincronizar(pk) != Sync.ERROR or intento == INTENTOS - 1:
            return
        time.sleep(ESPERA_SEGUNDOS)
        clase.modelo.objects.filter(pk=pk, estado_sincronizacion=Sync.ERROR).update(...)  # la tabla viene con la clase

def enviar_lead(lead):
    _al_confirmar(services.SincronizadorLeads, lead.pk)

def enviar_contacto(fila):
    _al_confirmar(services.SincronizadorContactos, fila.pk)
```

`_ejecutar()` **no sabe** si está enviando una cotización o un viajero. Confía en el contrato: "`sincronizar()` me devuelve COMPLETADO, ERROR o None". Y como la tabla viaja **dentro** de la clase (`clase.modelo`), ya no se puede pasar la tabla equivocada.

**El comando** recorre las dos colas con **el mismo código**:

```python
COLAS = {
    "cotizaciones": ("Cotizaciones", SincronizadorLeads),
    "contactos": ("Viajeros registrados", SincronizadorContactos),
}

for clave, (titulo, clase) in COLAS.items():
    if solo in (None, clave):
        errores += self._informe(titulo, clase(client).sincronizar_lote(tamano_lote=lote))
```

Antes había un `if` por cada cola; ahora es un solo bucle que trata a las dos igual. Esa es la **sustitución** en acción.

> Después: la tabla de colas y este bucle pasaron a la fachada `SincronizadorHubSpot`, que sigue tratando igual a las dos colas; el comando y el envío inmediato solo la llaman. Ver [patron-facade.md](patron-facade.md).

### Resumen de L.1

| Antes | Después |
|---|---|
| Dos funciones gemelas; el contrato era una casualidad | Un contrato **escrito** en la base y **garantizado** por ella |
| Bloqueo, errores y guardado copiados dos veces | Escritos una vez en `Sincronizador.sincronizar()` |
| Se pasaban función, tabla e ID por separado (se podían mezclar) | Se pasa **la clase**, que trae su tabla consigo |
| El comando tenía un `if` por cola | Un solo bucle que trata a las dos colas igual |
| Un tercer tipo de registro obligaba a copiar otra función | Basta con una hija que implemente `enviar()` |

---

## L.2: El inicio de sesión

**Archivos:** [`src/Quinana.Api/apps/accounts/autenticacion.py`](../src/Quinana.Api/apps/accounts/autenticacion.py) (nuevo) y [`src/Quinana.Api/apps/accounts/views.py`](../src/Quinana.Api/apps/accounts/views.py)

### Contexto: dos formas de entrar

| | Viajeros (sitio web) | Equipo (CRM) |
|---|---|---|
| **Entran con** | Email + contraseña | Usuario + contraseña |
| **Quién puede entrar** | Cualquier cuenta | Solo cuentas del personal (`is_staff`) |
| **"Recordarme"** | Opcional: si no se marca, la sesión termina al cerrar el navegador | Nunca: la sesión siempre termina al cerrar el navegador |
| **Mensaje si falla** | "Correo o contraseña incorrectos." | "Usuario o contraseña incorrectos, o la cuenta no es del equipo." |

En los dos casos el mensaje de error es **el mismo** falle lo que falle, para no revelar qué cuentas existen.

### Antes

Dos vistas, `LoginView` y `StaffLoginView`, con **la misma receta copiada**:

```python
class LoginView(APIView):
    def post(self, request):
        serializer = LoginSerializer(data=request.data)          # 1. valida los datos
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        account = User.objects.filter(email__iexact=data["email"]).first()   # 2. comprueba (cambia)
        user = account and authenticate(request, username=account.username, password=data["password"])
        if not user:                                             # 3. si falla, mensaje (cambia el texto)
            return Response({"detail": "Correo o contraseña incorrectos."}, status=400)
        login(request, user)                                     # 4. inicia sesión
        if not data["remember"]:                                 # 5. duración de la sesión (cambia)
            request.session.set_expiry(0)
        return Response(user_data(user))                         # 6. responde


class StaffLoginView(APIView):
    def post(self, request):
        serializer = StaffLoginSerializer(data=request.data)     # 1. igual
        ...
        user = authenticate(request, username=data["username"], password=data["password"])  # 2. distinto
        if not user or not user.is_staff:                        # 3. igual, con otro texto
            return Response({"detail": "Usuario o contraseña incorrectos, ..."}, status=400)
        login(request, user)                                     # 4. igual
        request.session.set_expiry(0)                            # 5. distinto
        return Response(user_data(user))                         # 6. igual
```

**Problemas:**

- **Mezcla de responsabilidades (S):** la vista, que debería atender la petición web, también sabía cómo se comprueba una contraseña y cuánto dura una sesión.
- **Receta copiada:** los pasos 1, 4 y 6 eran iguales, y el 3 solo cambiaba el texto.
- **Sin contrato:** nada garantizaba que un tercer tipo de login (por ejemplo, agencias asociadas) se comportara igual que los otros dos. Por ejemplo, alguien podría olvidar el "mismo mensaje para cualquier fallo" y revelar qué emails existen.

### Después

```
Autenticador (molde base, incompleto)   → entrar(): valida → verificar → login → configurar_sesion
├── AutenticadorViajero                 → por email; respeta "recordarme"
└── AutenticadorEquipo                  → por usuario; solo personal; sesión nunca recordada

LoginBaseView                           → usa CUALQUIER Autenticador
├── LoginView        autenticador_class = AutenticadorViajero
└── StaffLoginView   autenticador_class = AutenticadorEquipo
```

#### La base: `Autenticador`

```python
class Autenticador(ABC):
    """Contrato: entrar(datos) devuelve el usuario con la sesión iniciada,
    o None con mensaje_error listo para mostrar."""

    serializer_class = None   # qué datos pide el formulario de acceso
    mensaje_error = ""        # mismo mensaje para cualquier fallo: no revela qué cuentas existen

    def __init__(self, request):
        self.request = request
        self.datos = {}

    def entrar(self, datos):                       # la receta común, escrita una sola vez
        serializer = self.serializer_class(data=datos)
        serializer.is_valid(raise_exception=True)  # datos mal formados → error 400 automático
        self.datos = serializer.validated_data
        user = self.verificar()                    # 1. ¿quién es y puede entrar? (cada hija a su manera)
        if user is None:
            return None
        login(self.request, user)                  # 2. inicia la sesión (igual para todos)
        self.configurar_sesion()                   # 3. cuánto dura la sesión (cada hija a su manera)
        return user

    @abstractmethod
    def verificar(self): ...                       # OBLIGATORIO: usuario válido o None

    @abstractmethod
    def configurar_sesion(self): ...               # OBLIGATORIO: duración de la sesión
```

#### Las hijas

```python
class AutenticadorViajero(Autenticador):
    serializer_class = LoginSerializer
    mensaje_error = "Correo o contraseña incorrectos."

    def verificar(self):
        cuenta = User.objects.filter(email__iexact=self.datos["email"]).first()   # busca la cuenta por email
        if cuenta is None:
            return None
        return authenticate(self.request, username=cuenta.username, password=self.datos["password"])

    def configurar_sesion(self):
        if not self.datos["remember"]:             # sin "recordarme", termina al cerrar el navegador
            self.request.session.set_expiry(0)


class AutenticadorEquipo(Autenticador):
    serializer_class = StaffLoginSerializer
    mensaje_error = "Usuario o contraseña incorrectos, o la cuenta no es del equipo."

    def verificar(self):
        user = authenticate(self.request, username=self.datos["username"], password=self.datos["password"])
        return user if user and user.is_staff else None   # un viajero no entra al CRM aunque su clave sea correcta

    def configurar_sesion(self):
        self.request.session.set_expiry(0)         # el CRM nunca recuerda la sesión
```

#### La vista: una sola, que acepta cualquier Autenticador

```python
class LoginBaseView(APIView):
    permission_classes = [AllowAny]
    autenticador_class = None                                  # cada hija dice qué Autenticador usa

    def post(self, request):
        autenticador = self.autenticador_class(request)        # no sabe si es de viajeros o del equipo
        user = autenticador.entrar(request.data)
        if user is None:
            return Response({"detail": autenticador.mensaje_error}, status=400)
        return Response(user_data(user))


class LoginView(LoginBaseView):
    autenticador_class = AutenticadorViajero


class StaffLoginView(LoginBaseView):
    autenticador_class = AutenticadorEquipo
```

`LoginBaseView.post()` funciona **igual** con los dos autenticadores. Si mañana hay un `AutenticadorAgencia`, basta con una hija nueva y una vista de **2 líneas**. Y como la receta está en la base, el "mismo mensaje para cualquier fallo" se cumple **siempre**.

### Resumen de L.2

| Antes | Después |
|---|---|
| Dos vistas con la receta de login copiada | La receta está una vez en `Autenticador.entrar()` |
| La vista comprobaba contraseñas y configuraba sesiones | La vista solo responde; el autenticador decide quién entra |
| Nada garantizaba que un login nuevo respetara las reglas de seguridad | El contrato y la receta común las garantizan para cualquier hija |
| Un login nuevo = copiar otra vista de 20 líneas | Un login nuevo = una hija de `Autenticador` + una vista de 2 líneas |

---

## 3. Liskov ya estaba en otras partes del proyecto

Las fases anteriores también respetan la L, porque sus hijas son intercambiables:

| Base | Hijas | Quién las usa sin saber cuál es |
|---|---|---|
| `HubSpotError` ([`exceptions.py`](../src/Quinana.Api/apps/integrations/hubspot/exceptions.py)) | `HubSpotConfigError`, `HubSpotRequestError`, `HubSpotTimeoutError`, `HubSpotConnectionError`, `DatosInvalidosError` | `Sincronizador.sincronizar()` captura **cualquiera** con un solo `except HubSpotError` |
| `MapperContacto` ([S.1](principios-solid-s.md#s1-el-traductor-de-hubspot-mapperpy)) | `MapperContactoDeLead`, `MapperContactoRegistrado` | Todas se usan con `.propiedades()` |
| `Grafica` ([S.2](principios-solid-s.md#s2-las-gráficas-y-los-números-del-panel-del-crm)) | `GraficaColumnas`, `Sparkline`, `GraficaBarras` | Todas se usan con `.dibujar()` |
| `AccionLead` ([O.1](principios-solid-o.md#o1-las-acciones-de-la-ficha-de-una-cotización)) | Las 6 acciones | `LeadDetailView.post()` llama a `.ejecutar()` en cualquiera |
| `ReglaAviso` ([O.2](principios-solid-o.md#o2-los-avisos-del-panel-de-inicio)) | Los 3 avisos | `PanelMetricas._avisos()` llama a `.candidatos()` y `.describir()` en cualquiera |

---

## 4. Resumen general de la L

| Zona | Clases nuevas | Quién se beneficia de la sustitución |
|---|---|---|
| HubSpot | `Sincronizador`, `SincronizadorLeads`, `SincronizadorContactos` | El envío inmediato y el comando de lotes |
| Login | `Autenticador`, `AutenticadorViajero`, `AutenticadorEquipo`, `LoginBaseView` | Las dos vistas de login |

**La clave de la L:** la base **escribe el contrato** y, siempre que puede, **lo hace cumplir ella misma**, dejando a las hijas solo la parte que de verdad cambia. Así ninguna hija puede romper la promesa por accidente.

En el código, cada clase base lleva encima las dos líneas de siempre:

```python
# SOLID (L): quien usa un Sincronizador (el comando, el envío inmediato) funciona igual con cualquiera de sus hijas.
# Antes: sincronizar_lead() y sincronizar_contacto_registrado() repetían bloqueo, errores y guardado; ver docs/principios-solid-l.md (L.1).
class Sincronizador(ABC):
```

**Verificación:** los 254 tests automáticos del backend pasan contra una base de datos local (SQLite). Se adaptaron los tests de HubSpot para usar los nombres nuevos (`SincronizadorLeads(cliente).sincronizar(id)` en vez de `sincronizar_lead(cliente, id)`), sin cambiar lo que comprueban.
