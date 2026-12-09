# Patrón Command (Comando)

Este documento explica el patrón **Command**: dónde ya estaba (las acciones de una cotización) y dónde se aplicó ahora (las acciones sobre un beneficio entregado). Está escrito para que se entienda **sin saber programar**. El índice de todos los patrones está en [patrones-de-diseno.md](patrones-de-diseno.md).

> Lo que ve el usuario no cambió: los botones "Quitar de sus notificaciones" y "Volver a activar" de la ficha del cliente hacen lo mismo y muestran el mismo mensaje. Los tests que ya existían siguen pasando, y se sumaron 5 nuevos.

---

## 1. ¿Qué es el patrón Command?

> **Convertir cada orden en un objeto. Quien da la orden no necesita saber cómo se cumple: solo la busca y la ejecuta.**

### Analogía: el control remoto

- El control tiene botones: **subir volumen**, **cambiar de canal**, **apagar**.
- El control **no sabe** cómo funciona la tele por dentro. Solo **pulsa** el botón.
- Cada botón **sabe** qué hacer cuando lo pulsan.
- Si la tele trae una función nueva, se agrega un botón; los demás no cambian.

### Las piezas del patrón

| Pieza | Qué es | En las cotizaciones | En los beneficios |
|---|---|---|---|
| **Comando** (la forma común) | Todo comando sabe `ejecutar()` | `AccionLead` | `AccionBeneficio` |
| **Comandos concretos** | Cada orden distinta | `AccionEstado`, `AccionCerrar`, `AccionReabrir`… | `AccionRetirarBeneficio`, `AccionReactivarBeneficio` |
| **Invocador** (quien pulsa el botón) | Busca el comando y lo ejecuta | `LeadDetailView.post` | `RegaloEntregaAccionView.post` |
| **Receptor** (lo que cambia) | Sobre qué actúa el comando | La cotización | El beneficio entregado |

---

## 2. Dónde ya estaba: las acciones de una cotización

En la [O de SOLID](principios-solid-o.md) se convirtieron las acciones de la ficha de una cotización (cambiar de etapa, asignar, cerrar, reabrir, anotar, registrar pago) en clases hijas de `AccionLead`, cada una con su `ejecutar()`. **Eso ya era el patrón Command**, aunque entonces se explicó como principio "abierto/cerrado". Ahora lleva su nombre en el código.

---

## 3. Dónde se aplicó ahora: los beneficios entregados

### Contexto

En la ficha de un cliente aparecen los **beneficios** que se le entregaron (por ejemplo, "Traslado gratis al aeropuerto"). Para cada uno hay dos botones:

- **Quitar de sus notificaciones**: el viajero deja de verlo en el sitio.
- **Volver a activar**: vuelve a aparecerle.

Cada botón envía un campo oculto `accion` con el valor `"retirar"` o `"reactivar"`.

### Antes

```python
# crm/views_clientes.py
class RegaloEntregaAccionView(...):
    def post(self, request, pk):
        entrega = get_object_or_404(...)
        accion = request.POST.get("accion")
        nombre = entrega.usuario.first_name or entrega.usuario.email
        if entrega.usado:
            messages.error(request, "Ese beneficio ya se usó en una cotización: no se puede cambiar.")
        elif accion == "retirar":
            entrega.retirado = timezone.now()
            entrega.save(update_fields=["retirado"])
            messages.success(request, f"«{entrega.regalo.titulo}» ya no aparece en las notificaciones de {nombre}.")
        elif accion == "reactivar":
            entrega.retirado = None
            entrega.save(update_fields=["retirado"])
            messages.success(request, f"«{entrega.regalo.titulo}» vuelve a aparecer en las notificaciones de {nombre}.")
        return redirect(...)
```

Explicado:

- `entrega` es el beneficio que recibió **este** viajero.
- `entrega.retirado` guarda **cuándo** se quitó de sus notificaciones; vacío (`None`) significa que sigue visible.
- La vista hacía **todo**: leer la orden, decidir con `if/elif` qué hacer, cambiar los datos y armar el mensaje.
- Era el mismo problema que ya se había resuelto en las cotizaciones, pero aquí seguía con `if/elif`: **dos formas distintas** de hacer lo mismo en el mismo panel.

### Después

#### 1) La forma común: `AccionBeneficio` ([crm/acciones_beneficio.py](../src/Quinana.Api/apps/crm/acciones_beneficio.py))

```python
class AccionBeneficio(RegistroPorClave, ABC):
    _registradas = {}

    def __init__(self, entrega):
        self.entrega = entrega

    @property
    def destinatario(self):
        usuario = self.entrega.usuario
        return usuario.first_name or usuario.email

    @abstractmethod
    def ejecutar(self):
        """Aplica el cambio y devuelve el mensaje de éxito."""
```

- `__init__(self, entrega)`: cada comando se prepara **para un beneficio concreto**.
- `destinatario`: el nombre del viajero para el mensaje. Está en la madre porque **todos** los comandos lo usan.
- `ejecutar()` es **obligatorio** (`@abstractmethod`): todo comando debe saber cumplirse y devolver su mensaje.
- `_registradas = {}` es la lista propia de esta familia (se explica en la sección 4).

#### 2) Los comandos concretos

```python
class AccionRetirarBeneficio(AccionBeneficio):
    clave = "retirar"

    def ejecutar(self):
        self.entrega.retirado = timezone.now()
        self.entrega.save(update_fields=["retirado"])
        return f"«{self.entrega.regalo.titulo}» ya no aparece en las notificaciones de {self.destinatario}."


class AccionReactivarBeneficio(AccionBeneficio):
    clave = "reactivar"

    def ejecutar(self):
        self.entrega.retirado = None
        self.entrega.save(update_fields=["retirado"])
        return f"«{self.entrega.regalo.titulo}» vuelve a aparecer en las notificaciones de {self.destinatario}."
```

- `clave` es el nombre del botón: lo que llega en el campo oculto `accion`.
- Cada uno guarda **solo** el campo que cambia (`update_fields`) y devuelve su mensaje.

#### 3) La vista solo pulsa el botón

```python
def post(self, request, pk):
    entrega = get_object_or_404(...)
    clase = AccionBeneficio.buscar(request.POST.get("accion"))
    if entrega.usado:
        messages.error(request, "Ese beneficio ya se usó en una cotización: no se puede cambiar.")
    elif clase:
        messages.success(request, clase(entrega).ejecutar())
    return redirect(...)
```

- `AccionBeneficio.buscar(...)`: "¿hay un comando con ese nombre?". Si llega algo desconocido, devuelve `None` y no se hace nada, igual que antes.
- `clase(entrega).ejecutar()`: crea el comando para este beneficio, lo ejecuta y muestra el mensaje que devuelve.
- La regla "un beneficio **ya usado** en una cotización no se toca" sigue en la vista porque vale para **todos** los comandos.

---

## 4. Lo que se compartió: `RegistroPorClave` (Registry + DRY)

Las dos familias de comandos (cotizaciones y beneficios) necesitan lo mismo: que cada comando nuevo **se apunte solo** en una lista y que se pueda **buscar por su clave**. En vez de copiar ese mecanismo, se sacó a una madre común ([crm/registro.py](../src/Quinana.Api/apps/crm/registro.py)):

```python
class RegistroPorClave:
    clave = ""
    _registradas = None

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls._registradas is None:
            raise TypeError(f"{cls.__name__} debe declarar su propio _registradas = {{}}.")
        if cls.clave:
            cls._registradas[cls.clave] = cls

    @classmethod
    def buscar(cls, clave): ...

    @classmethod
    def todas(cls): ...
```

- `__init_subclass__` es un método especial que Python ejecuta **solo**, cada vez que se crea una clase hija. Ahí la hija se apunta en la lista.
- Cada familia declara **su propia** lista (`_registradas = {}`). Así "retirar" no aparece entre las acciones de cotización, ni "cerrar" entre las de beneficios.
- `_registradas = None` en la madre es una **protección**: si una familia nueva olvida crear su lista, el programa falla **al arrancar** con un mensaje claro, en vez de mezclar familias sin avisar.
- La madre de cada familia no tiene `clave` y por eso no se apunta a sí misma.

```
RegistroPorClave
├── AccionLead          (_registradas: estado, asignar, cerrar, reabrir, nota, pago)
└── AccionBeneficio     (_registradas: retirar, reactivar)
```

---

## 5. Resumen

| Antes | Después |
|---|---|
| `if accion == "retirar" / elif "reactivar"` en la vista | Un comando por botón, con su `ejecutar()` |
| La vista cambiaba los datos y armaba los mensajes | La vista solo busca el comando y lo ejecuta |
| Cotizaciones con comandos y beneficios con `if/elif` | Las dos partes del panel funcionan igual |
| El registro de comandos estaba dentro de `AccionLead` | `RegistroPorClave` lo comparten las dos familias |
| Un botón nuevo exigía otro `elif` en la vista | Un botón nuevo es una clase hija más |

---

## 6. Relación con SOLID

- **S:** la vista se ocupa de la petición web; cada comando, de su cambio.
- **O:** un comando nuevo se **agrega** sin modificar la vista.
- **L:** la vista trata igual a cualquier `AccionBeneficio`.

---

## 7. Tests

En [crm/tests_clientes.py](../src/Quinana.Api/apps/crm/tests_clientes.py), clase `AccionesBeneficioTests`:

- Cada clave encuentra su comando, y una clave desconocida no encuentra nada.
- Retirar y reactivar cambian el beneficio y devuelven el mensaje correcto.
- Las familias no se mezclan: "retirar" no es una acción de cotización, ni "cerrar" una de beneficio.
- Una acción desconocida enviada a la vista no cambia nada.
- Una familia que olvida su propia lista falla al crearse.

Los tests que ya existían (retirar y reactivar desde la ficha, no tocar un beneficio usado, volver a la página de origen, pedir permiso) siguen pasando.
