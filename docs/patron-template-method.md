# Patrón Template Method (Método Plantilla)

Este documento explica el patrón **Template Method**: dónde ya estaba en el proyecto gracias a SOLID y dónde se aplicó ahora, en el borrado del catálogo del panel. Está escrito para que se entienda **sin saber programar**. El índice de todos los patrones está en [patrones-de-diseno.md](patrones-de-diseno.md).

> Lo que ve el usuario no cambió: los mismos mensajes, las mismas protecciones y las mismas fotos borradas. Se sumó un test que comprueba que al eliminar un tour se borra su foto y aparece el aviso.

---

## 1. ¿Qué es el patrón Template Method?

> **La clase madre fija el orden de los pasos. Las hijas solo rellenan los pasos que cambian.**

### Analogía: la receta con huecos

Una cadena de pizzerías tiene **una receta fija** en la pared:

1. Estirar la masa.
2. Poner la salsa.
3. **Poner los ingredientes** ← *esto cambia según la pizza*
4. Hornear 12 minutos.
5. Cortar en 8.

Cada pizza (margarita, hawaiana, vegetariana) **solo decide el paso 3**. Nadie puede saltarse el horno ni cambiar el orden. Si la cadena decide hornear 14 minutos, se cambia **una vez** en la receta y vale para todas las pizzas.

### Las piezas del patrón

| Pieza | Qué es |
|---|---|
| **Método plantilla** | El método de la madre que fija el orden de los pasos |
| **Pasos obligatorios** (`@abstractmethod`) | Huecos que toda hija **debe** llenar |
| **Ganchos** (*hooks*) | Pasos con una respuesta por defecto que la hija **puede** cambiar si quiere |

---

## 2. Dónde ya estaba (salió de SOLID)

| Método plantilla | Madre | Qué rellenan las hijas | Documento |
|---|---|---|---|
| `propiedades()` | `MapperContacto` | `nombre_completo`, `email`, `perfil`, `extras` | [S](principios-solid-s.md) |
| `sincronizar()` | `Sincronizador` | `enviar` | [L](principios-solid-l.md) |
| `entrar()` | `Autenticador` | `verificar`, `configurar_sesion` | [L](principios-solid-l.md) |
| `tramos()` | `Agrupacion` | `inicios`, `siguiente` | [Strategy](patron-strategy.md) |

---

## 3. Dónde se aplicó ahora: eliminar del catálogo

En el panel se pueden eliminar **tours**, **destinos** y **categorías**. Las tres pantallas siguen el mismo flujo:

1. ¿Hay algo que **impida** borrarlo? Si es así, mostrar un aviso rojo y volver a la lista.
2. Anotar **qué fotos** tiene (antes de borrar, porque después ya no se sabe cuáles eran).
3. Mostrar el aviso verde de **éxito**.
4. **Borrar** el registro (lo hace Django).
5. **Borrar las fotos** del disco.

### Antes

Cada pantalla escribía **su propio** `form_valid` (el método que Django llama cuando se confirma el borrado):

```python
class TourDeleteView(..., DeleteView):
    def form_valid(self, form):
        if self.object.cotizaciones.exists():
            messages.error(self.request, f"«{self.object.title}» tiene cotizaciones y no se puede eliminar.")
            return redirect(url_lista_tours(self.request))
        fotos = almacen.del_tour(self.object)
        messages.success(self.request, f"Eliminado correctamente\nTour «{self.object.title}»")
        response = super().form_valid(form)
        almacen.borrar(*fotos)
        return response


class DestinationDeleteView(..., DeleteView):
    def form_valid(self, form):
        if self.object.tours.exists():
            messages.error(self.request, f"«{self.object.name}» tiene tours. Muévelos ...")
            return redirect("destino_list")
        foto = self.object.foto
        messages.success(self.request, f"Eliminado correctamente\nDestino «{self.object.name}»")
        response = super().form_valid(form)
        almacen.borrar(foto)
        return response


class CategoriaDeleteView(..., DeleteView):
    def form_valid(self, form):
        messages.success(self.request, f"Eliminada correctamente\nCategoría «{self.object.nombre}»")
        return super().form_valid(form)
```

Explicado:

- `self.object` es el registro que se va a borrar (el tour, el destino o la categoría).
- `messages.error` / `messages.success` son los avisos rojo y verde que aparecen arriba en el panel.
- `super().form_valid(form)` es "ahora sí, Django, bórralo".
- `almacen.borrar(...)` es el encargado de borrar fotos (creado en la [S](principios-solid-s.md)).

**El problema:**

- El **orden** de los pasos estaba copiado en dos sitios (tour y destino) y a medias en el tercero (categoría).
- El orden importa: si alguien pide las fotos **después** de borrar, ya no las encuentra y quedan archivos huérfanos en el disco. Con el orden copiado, cada copia es una oportunidad de equivocarse.
- Si mañana se quisiera, por ejemplo, **registrar en el historial** cada borrado, habría que tocar las tres pantallas.

### Después

#### 1) La receta: `BorradoSeguroMixin` ([tours/views.py](../src/Quinana.Api/apps/tours/views.py))

```python
class BorradoSeguroMixin(ABC):
    def form_valid(self, form):
        motivo = self.motivo_bloqueo()            # 1
        if motivo:
            messages.error(self.request, motivo)
            return redirect(self.get_success_url())
        fotos = self.fotos_a_borrar()             # 2
        messages.success(self.request, self.mensaje_exito())  # 3
        response = super().form_valid(form)       # 4
        almacen.borrar(*fotos)                    # 5
        return response

    def motivo_bloqueo(self):     # gancho: por defecto, nada lo impide
        return ""

    def fotos_a_borrar(self):     # gancho: por defecto, no hay fotos
        return []

    @abstractmethod
    def mensaje_exito(self):      # obligatorio
        ...
```

- Un **mixin** es una pieza que una pantalla "suma" heredándola (como los de [la I](principios-solid-i.md#4-la-i-ya-estaba-en-los-mixins-del-crm)).
- `form_valid` es el **método plantilla**: los 5 pasos, en orden, escritos **una sola vez**.
- Las preguntas que cambian según la pantalla están separadas:
  - `motivo_bloqueo()` es un **gancho**: por defecto responde "nada lo impide" (un texto vacío, `""`). Quien tenga una restricción la cambia.
  - `fotos_a_borrar()` es otro **gancho**: por defecto, "no hay fotos".
  - `mensaje_exito()` es **obligatorio** (`@abstractmethod`): toda pantalla debe decir su mensaje. Si alguien lo olvida, Python no deja ni crear la pantalla.
- `self.get_success_url()` es la dirección de la lista; es la misma a la que se volvía antes cuando el borrado estaba bloqueado.

#### 2) Cada pantalla solo responde sus preguntas

```python
class TourDeleteView(StaffRequiredMixin, PermissionRequiredMixin, BorradoSeguroMixin, DeleteView):
    def motivo_bloqueo(self):
        if self.object.cotizaciones.exists():
            return f"«{self.object.title}» tiene cotizaciones y no se puede eliminar."
        return ""

    def fotos_a_borrar(self):
        return almacen.del_tour(self.object)  # la portada y toda la galería

    def mensaje_exito(self):
        return f"Eliminado correctamente\nTour «{self.object.title}»"
```

```python
class DestinationDeleteView(..., BorradoSeguroMixin, DeleteView):
    def motivo_bloqueo(self):  # un destino con tours no se puede borrar
        ...
    def fotos_a_borrar(self):
        return [self.object.foto]
    def mensaje_exito(self):
        return f"Eliminado correctamente\nDestino «{self.object.name}»"
```

```python
class CategoriaDeleteView(..., BorradoSeguroMixin, DeleteView):
    # Sin bloqueo ni fotos: usa los ganchos por defecto y solo da su mensaje.
    def mensaje_exito(self):
        return f"Eliminada correctamente\nCategoría «{self.object.nombre}»"
```

- `BorradoSeguroMixin` va **antes** de `DeleteView` en la lista de herencia: así su `form_valid` se ejecuta primero y, en el paso 4, `super()` llama al borrado normal de Django.
- Ninguna pantalla repite el orden. Cada una dice **qué**, y la receta decide **cuándo**.

### Resumen

| Antes | Después |
|---|---|
| Tres `form_valid`, dos con el mismo orden copiado | Un único `form_valid` en `BorradoSeguroMixin` |
| El orden "fotos antes de borrar" dependía de no equivocarse al copiar | Está fijado una vez en la receta |
| Categoría seguía el flujo a medias | Las tres siguen el mismo flujo; categoría usa los ganchos por defecto |
| Olvidar el mensaje de éxito pasaba desapercibido | `mensaje_exito` es obligatorio: Python avisa al crear la pantalla |
| Un paso nuevo (p. ej. un registro de auditoría) se escribía 3 veces | Se escribe una vez en la receta |

---

## 4. Template Method frente a Strategy

Los dos sirven para "partes que cambian", pero de forma distinta:

| | Template Method | Strategy |
|---|---|---|
| ¿Cómo se elige la variante? | **Heredando**: la hija rellena los huecos | **Pasando un objeto**: el contexto recibe una estrategia |
| ¿Cuándo se decide? | Al escribir la clase | Al usarla (puede cambiar en cada petición) |
| En este proyecto | Las pantallas de borrado | La agrupación de la gráfica según el período |

---

## 5. Relación con SOLID

- **O:** una pantalla de borrado nueva solo responde sus preguntas; la receta no se toca.
- **L:** las tres pantallas cumplen el mismo contrato y se comportan igual por fuera.
- Y con **Clean Code (DRY)**: el **conocimiento** "en qué orden se borra algo con fotos" vive en un solo lugar ([clean-code-dry.md](clean-code-dry.md)).

---

## 6. Tests

En [tours/tests.py](../src/Quinana.Api/apps/tours/tests.py):

- Los tests que ya existían siguen pasando: no se borra un destino con tours, ni un tour con cotizaciones, y borrar una categoría no borra sus tours.
- `test_eliminar_un_tour_borra_su_foto_y_avisa` (nuevo): sube una foto, elimina el tour y comprueba que el archivo ya no existe y que aparece el aviso correcto.
- `test_el_borrado_seguro_exige_un_mensaje` (nuevo): una pantalla que no define `mensaje_exito` no se puede crear.
