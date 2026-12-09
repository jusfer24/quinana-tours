# Integración outbound Django → HubSpot (MVP)

## 1. Arquitectura

- **Django/CDP es la fuente de verdad.** HubSpot solo recibe copias; nada vuelve de HubSpot a Django.
- **Alcance:** Contact (por email), Deal (por `quinana_lead_id`) y la asociación Deal↔Contact.
- **Inmediata pero desacoplada:** el formulario público (`POST /api/cotizaciones/`) guarda el lead con
  `estado_sincronizacion = PENDIENTE` y responde sin esperar a HubSpot. Al confirmarse la transacción, un hilo
  en segundo plano envía ese lead (`inmediato.py`), así aparece en HubSpot en segundos. Si el envío falla o la
  instancia se apaga antes de terminar, el lead queda en PENDIENTE o ERROR y el comando `sincronizar_hubspot`
  lo recupera. Una caída de HubSpot nunca afecta la captación.

Código en `src/Quinana.Api/apps/integrations/hubspot/` (app Django `integrations.hubspot`, sin modelos propios):

| Archivo | Responsabilidad |
|---|---|
| `client.py` | HTTP (requests), token Bearer, timeout de 10 s, rutas de la API y traducción de errores |
| `mapper.py` | `LeadCotizacion`/`Contacto` → propiedades de HubSpot; normaliza y valida el email |
| `services.py` | Sincronización de Contact, Deal, asociación y persistencia del estado; procesamiento por lotes |
| `fachada.py` | `SincronizadorHubSpot`: punto de entrada único (colas por lotes y envío inmediato con reintentos); ver [patron-facade.md](patron-facade.md) |
| `inmediato.py` / `signals.py` | Envío en un hilo tras el commit al crear una cotización, cambiar su etapa en el panel o registrarse/cambiar el perfil |
| `exceptions.py` | `HubSpotError` y subclases (config, HTTP, timeout, conexión, datos inválidos) |
| `management/commands/sincronizar_hubspot.py` | Comando de ejecución manual o por cron |
| `tests.py` | Pruebas con HubSpot simulado (sin red ni token) |

### Flujo por lead

1. Se bloquea la fila: `SELECT … FOR UPDATE SKIP LOCKED` filtrando por `PENDIENTE`. Si otra ejecución la tiene
   bloqueada, se omite. Así dos ejecuciones simultáneas no procesan el mismo lead (en PostgreSQL; SQLite ignora el bloqueo).
2. **Contact:** se normaliza el email (`strip().lower()`) y se valida. Después se busca por `email`: si existe,
   se actualiza con PATCH; si no, se crea. Un 409 al crear se resuelve buscando de nuevo.
3. **Deal:** se busca por `quinana_lead_id = <id local>`. Si existe, se reutiliza; si no, se crea en
   `HUBSPOT_PIPELINE_ID` / `HUBSPOT_DEAL_STAGE_ID`.
4. **Asociación:** asociación por defecto Deal→Contact (idempotente).
5. **Éxito:** `hubspot_id = <ID del Deal>`, `estado_sincronizacion = COMPLETADO`, `fecha_ultima_sincronizacion = now()`.
6. **Error:** `estado_sincronizacion = ERROR` y `fecha_ultima_sincronizacion = now()` (fecha del intento). Los datos
   del CDP no se tocan. El log solo lleva el ID local y el tipo o código del error, nunca el email, el nombre ni el token.
   El siguiente lead se procesa normalmente.

**Fallos parciales:** si el Deal se crea en HubSpot pero falla la asociación o el guardado local, al reintentar
se encuentra por `quinana_lead_id` y se reutiliza, sin duplicarlo.

### Mapeo de campos (según el código real)

| HubSpot | Origen en Django |
|---|---|
| Contact `email` | `LeadCotizacion.email_cliente` (normalizado) |
| Contact `firstname` / `lastname` | `LeadCotizacion.nombre_cliente`: primera palabra / resto. El modelo no tiene apellido separado |
| Contact `phone` | `Contacto.telefono` del contacto principal (el primero del lead), si existe |
| Deal `dealname` | `Cotización #<id> · <tour.title>` |
| Deal `quinana_lead_id` | `LeadCotizacion.pk` |
| Deal `amount` | `LeadCotizacion.valor_estimado` (precio del tour × pasajeros, calculado) |
| Deal `pipeline` | `HUBSPOT_PIPELINE_ID` |
| Deal `dealstage` | Estado del embudo del CRM interno (ver abajo) |

### Etapas: el embudo interno manda

La etapa del Deal sigue el estado comercial del CRM interno. Al mover una cotización en el panel,
esta vuelve a PENDIENTE y el comando reenvía solo su etapa y su valor:

El pipeline de Deals "default" fue renombrado por el equipo con etiquetas en español; los IDs
internos de HubSpot (de fábrica) no cambiaron, solo su etiqueta visible:

| Estado en el CRM | Etapa del Deal en HubSpot (ID interno) | Etiqueta en el portal |
|---|---|---|
| Nueva | `HUBSPOT_DEAL_STAGE_ID` = `appointmentscheduled` | "Nuevo" |
| En seguimiento | `qualifiedtobuy` | "En proceso" |
| Cotizada | `decisionmakerboughtin` | "Cotización enviada" |
| En negociación | `contractsent` | "En negociación" |
| Cerrada (ganada) | `closedwon` | "Cerrado ganado" |
| Cerrada (perdida o cancelada) | `closedlost` | "Cerrado perdido" |

El mapa va por el **nombre** de la etapa, no por el ID técnico (que ya no coincide con su
etiqueta). La etapa `presentationscheduled` ("Esperando información") no tiene estado equivalente
en el CDP: existe solo en HubSpot para que el equipo comercial la use a mano sin que el
sincronizador la sobreescriba en la siguiente corrida. El mapa se puede cambiar con `HUBSPOT_ETAPAS`
en settings (dict `estado → ID de etapa`) si el equipo vuelve a renombrar el pipeline.

> Se evaluó mover este embudo al objeto **Tickets** de HubSpot (el equipo llegó a crear ahí un
> pipeline "Soporte Al Cliente" con las mismas 7 etapas). Se descartó: Ticket no tiene un `amount`
> nativo, `quinana_lead_id` no existe en ese objeto, y los reportes de HubSpot (ganado/perdido,
> pronóstico) solo funcionan sobre Deals. El pipeline de Tickets quedó sin usar por esta integración.

Al reenviar un Deal que ya existe **solo** se actualizan `dealstage` y `amount`. No se tocan
`dealname` ni `pipeline`, por si el equipo comercial los ajustó a mano en HubSpot. El Deal se
localiza por el `hubspot_id` guardado (sin gastar una búsqueda ni sufrir el retraso del buscador)
y, si no hay, por `quinana_lead_id`.

Diferencias con la documentación previa: no existe un "código de cotización" (se usa el ID). Tampoco hay apellido
ni teléfono en `LeadCotizacion`: el teléfono está en `Contacto`. El `mensaje` no se envía en el MVP, porque son
datos libres del cliente y no existe propiedad estándar para ellos. No se modificó ningún modelo ni se creó ninguna migración.

## 2. Variables de entorno

| Variable | Obligatoria | Descripción |
|---|---|---|
| `HUBSPOT_ACCESS_TOKEN` | Sí (para el comando) | Token de la Private App (o Service Key) de HubSpot. Se acepta `HUBSPOT_API_KEY` como nombre antiguo |
| `HUBSPOT_PIPELINE_ID` | No (`default`) | ID interno del pipeline de Deals |
| `HUBSPOT_DEAL_STAGE_ID` | Sí (para crear Deals) | ID interno de la etapa inicial. En este portal es `appointmentscheduled` (etiqueta "Nuevo") |
| `HUBSPOT_PROP_CANAL_ORIGEN` | No (vacío) | Nombre interno de una propiedad de Deal donde guardar el origen (WhatsApp, Instagram…). Vacío = no se envía |
| `HUBSPOT_ENVIO_INMEDIATO` | No (`True`) | `False` desactiva el envío al guardar; entonces solo envía el comando |

Si faltan estas variables, el CDP, el CRM interno y los formularios funcionan igual. El comando termina con un error
claro y no cambia ningún lead. Si falta la etapa, los leads que intenten crear un Deal quedan en `ERROR`.
En Render las variables están declaradas con `sync: false` en `render.yaml` y se escriben en el panel.
Nunca deben versionarse.

## 3. Configuración en HubSpot

1. **Crear la app:** *Settings → Integrations → Private Apps → Create private app*, o una Service Key si la cuenta lo ofrece.
2. **Permisos (scopes):**
   - `crm.objects.contacts.read`, `crm.objects.contacts.write`
   - `crm.objects.deals.read`, `crm.objects.deals.write`
   - `crm.schemas.deals.write`, solo si se crea la propiedad por API (paso 3)
3. **Propiedad `quinana_lead_id` en Deals:** *Settings → Properties → Deal properties → Create property*.
   Nombre interno `quinana_lead_id`, tipo *Single-line text*. Conviene marcarla como valor único si la cuenta lo permite.
   Alternativa por API:
   ```bash
   curl -X POST https://api.hubapi.com/crm/v3/properties/deals \
     -H "Authorization: Bearer $HUBSPOT_ACCESS_TOKEN" -H "Content-Type: application/json" \
     -d '{"name":"quinana_lead_id","label":"Quinana lead ID","type":"string","fieldType":"text","groupName":"dealinformation","hasUniqueValue":true}'
   ```
4. **Pipeline y etapa inicial:** *Settings → Objects → Deals → Pipelines*. Copiar el ID interno del pipeline y de la
   etapa inicial, o consultarlos con `GET https://api.hubapi.com/crm/v3/pipelines/deals`.

### Endpoints utilizados

| Uso | Endpoint |
|---|---|
| Buscar Contact por email | `POST /crm/v3/objects/contacts/search` |
| Crear Contact | `POST /crm/v3/objects/contacts` |
| Actualizar Contact | `PATCH /crm/v3/objects/contacts/{id}` |
| Buscar Deal por `quinana_lead_id` | `POST /crm/v3/objects/deals/search` |
| Crear Deal | `POST /crm/v3/objects/deals` |
| Asociar Deal↔Contact | `PUT /crm/v4/objects/deals/{dealId}/associations/default/contacts/{contactId}` |

## 4. Ejecución

```bash
cd src/Quinana.Api
python manage.py sincronizar_hubspot                   # las dos colas, lotes de 100
python manage.py sincronizar_hubspot --lote 50
python manage.py sincronizar_hubspot --solo contactos  # o --solo cotizaciones
```

Informa cada cola por separado: `Pendientes | Procesados | Completados | Errores | Omitidos (en
uso por otra ejecución)`.

Pruebas, sin token ni red:
```bash
python manage.py test integrations.hubspot
python manage.py test tours accounts crm integrations.hubspot   # toda la suite
```

### Cron en Render

Crear un **Cron Job** (es un servicio de pago en Render; no se añadió al `render.yaml` para no cambiar el plan sin
autorización). Debe usar el mismo repo, `rootDir: src/Quinana.Api`, build `pip install -r requirements.txt` y las mismas
variables `DATABASE_URL` y `HUBSPOT_*`. Ejemplo:
```yaml
  - type: cron
    name: quinana-hubspot-sync
    runtime: python
    rootDir: src/Quinana.Api
    schedule: "*/15 * * * *"
    buildCommand: pip install -r requirements.txt
    startCommand: python manage.py sincronizar_hubspot
```

## 5. Recuperar registros en ERROR

Ver cuáles fallaron (el motivo técnico está en los logs del comando o del cron, por ID):
```bash
python manage.py shell -c "from tours.models import LeadCotizacion as L, SincronizacionContacto as S; print('cotizaciones:', list(L.objects.filter(estado_sincronizacion='ERROR').values_list('pk','fecha_ultima_sincronizacion'))); print('contactos:', list(S.objects.filter(estado_sincronizacion='ERROR').values_list('pk','usuario__email')))"
```
Corregir la causa (token, etapa, email del lead…) y devolverlos a PENDIENTE:
```bash
python manage.py shell -c "from tours.models import LeadCotizacion as L, SincronizacionContacto as S; print(L.objects.filter(estado_sincronizacion='ERROR').update(estado_sincronizacion='PENDIENTE'), S.objects.filter(estado_sincronizacion='ERROR').update(estado_sincronizacion='PENDIENTE'))"
```
La siguiente ejecución los reprocesa sin duplicar el Contact ni el Deal.

Los viajeros que ya estaban registrados **antes** de esta versión no tienen fila en la cola, así
que no se sincronizan solos. Para encolarlos (solo cuentas de viajeros, no del equipo):
```bash
python manage.py shell -c "from django.contrib.auth import get_user_model; from tours.models import marcar_contacto_pendiente; print(sum(bool(marcar_contacto_pendiente(u)) for u in get_user_model().objects.filter(is_staff=False).exclude(email='')))"
```

## 6. Perfil del viajero y etiquetas (vocabulario compartido)

El sitio público pide, de forma **opcional**, cómo le gusta viajar a quien se registra. Esas
respuestas usan **exactamente los mismos valores** que las propiedades de contacto que ya existen
en el portal de HubSpot, para no traducir nada en el camino:

| Django | HubSpot (propiedad de Contact) | Valores |
|---|---|---|
| `PerfilViajero.intereses` → `Categoria.slug` | `intereses_de_viaje` (checkbox múltiple) | aventura, cultural, playa, crucero, lujo |
| `PerfilViajero.frecuencia_viaje` | `frecuencia_de_viaje` (select) | una_vez_al_ano, varias_veces_al_ano, mensual, ocasional |
| `PerfilViajero.canal_preferido` | `canal_de_contacto_preferido` (select) | email, telefono, whatsapp, redes_sociales |
| `PerfilViajero.destino_preferido` → `Destination.name` | `destino_preferido` (texto) | Galápagos, Andes, Amazonía, Costa |

Las mismas etiquetas describen cada paquete: `Tour.categorias` (ManyToMany a `Categoria`). Así
`PerfilViajero.tours_recomendados()` cruza preferencias con catálogo ordenando por número de
etiquetas coincidentes, sin pedir nada a HubSpot.

**Contrato que no se puede romper:** el `slug` de una `Categoria` nueva debe existir también como
opción de `intereses_de_viaje` en HubSpot; si no, HubSpot rechaza el valor al sincronizar. El
vocabulario vive en `INTERESES_HUBSPOT` (`apps/tours/models.py`) y lo carga `cargar_catalogo`.

Endpoints del sitio público:
- `POST /api/auth/register/` acepta un objeto `preferencias` opcional.
- `GET` y `PATCH /api/auth/perfil/` (requiere sesión) leen y actualizan el perfil. El `PATCH` es
  parcial: lo que no se envía no se borra.
- `GET /api/auth/me/` devuelve ahora también el perfil.

### Las dos colas de sincronización

La sincronización del CDP arrancaba solo desde `LeadCotizacion`, así que un viajero que creaba su
cuenta sin pedir cotización nunca llegaba al CRM. Ahora hay dos colas, ambas con los estados
PENDIENTE / COMPLETADO / ERROR, y las dos las procesa el mismo comando:

| Cola | Modelo | Qué envía | Qué guarda en `hubspot_id` |
|---|---|---|---|
| Cotizaciones | `LeadCotizacion` | Contact + Deal + asociación | ID del **Deal** |
| Viajeros registrados | `SincronizacionContacto` | Solo Contact (con perfil) | ID del **Contact** |

Una fila de `SincronizacionContacto` se crea al registrarse (con o sin preferencias) y vuelve a
PENDIENTE cada vez que el viajero cambia su perfil, para que el comando reenvíe lo nuevo. El
`hubspot_id` ya obtenido no se borra al volver a encolar, así nunca se duplica el Contact.

Ni el registro ni el `PATCH` del perfil llaman a HubSpot: solo marcan la fila. El sitio sigue
funcionando con la integración caída o sin configurar.

El perfil también viaja en la cola de cotizaciones: `propiedades_contacto()` busca la cuenta
registrada con ese email (`perfil_por_email`) y añade sus preferencias. Así una cotización
anónima enriquece el Contact si esa persona ya tenía cuenta.

Un perfil vacío **no** envía las propiedades de preferencias: mandar cadenas vacías borraría en
HubSpot datos que el equipo comercial pudiera haber completado a mano.

## 7. Omnicanalidad: de dónde llega cada cliente

Hay un solo vocabulario de orígenes (`apps/crm/origenes.py`) para los tres sitios donde aparece:
el formulario del panel, la API pública y la gráfica "cotizaciones por origen" del panel. Si cada
uno escribiera su etiqueta, la gráfica mostraría "Instagram", "instagram" e "IG" por separado.

| Canal | Cómo entra al CRM |
|---|---|
| Sitio web, redes sociales, buscadores | El sitio Astro manda el `utm_source` de la URL o el dominio que refirió la visita (`src/lib/attribution.ts`), y Django lo traduce a una etiqueta fija |
| WhatsApp, teléfono, feria, referido | El equipo registra la cotización en el panel (`/crm/cotizaciones/nueva/`) eligiendo "¿Cómo llegó?". Ese formulario ya existía y crea también el contacto con su teléfono |

El origen se recuerda en `sessionStorage`: el enlace con `?utm_source=` suele caer en la portada y
la cotización se envía después, así que sin recordarlo se perdería al navegar. Gana el primer
origen de la sesión (la visita original, no la última).

**Nada de lo que llega del navegador se guarda tal cual.** Una fuente desconocida cae en "Sitio
web", así la gráfica del panel no se llena de valores inventados ni de texto colado en la URL.

Para que el origen llegue también a HubSpot hace falta una propiedad de Deal tipo *enumeration*
con una opción por cada valor de `origenes.ORIGENES`, y su nombre interno en
`HUBSPOT_PROP_CANAL_ORIGEN`. Mientras esté vacío no se envía, porque HubSpot rechaza la petición
completa si se le manda una propiedad que no existe **o un valor que no está entre sus opciones**
(es un desplegable cerrado, no texto libre).

En este portal la propiedad se llama "Canal de captación" pero su **nombre interno** es
`hubspot_prop_canal_origen` (no `canal_de_captacion`: al crearla se escribió el nombre de la
variable de entorno en el campo de nombre interno en vez de dejar que HubSpot lo generara). Tiene
las 12 opciones de `origenes.ORIGENES`, con el valor interno igual a la etiqueta (`"Instagram"`,
`"WhatsApp"`, etc.) — verificado por API el 2026-11-30. Si se agrega un origen nuevo en
`origenes.py`, hay que agregar la misma opción en HubSpot (requiere el scope
`crm.schemas.deals.write`, solo para ese cambio puntual) o esa sincronización fallará.

## 8. Limitaciones del MVP

- Solo outbound. No hay webhooks, sincronización bidireccional ni reintentos automáticos con espera.
- El envío inmediato no reintenta: lo que quede en PENDIENTE o ERROR espera al comando, que hoy se corre a mano.
- Las cotizaciones de `cargar_leads_demo` (correos `@demo.quinana.test`) nunca se envían, ni al guardar ni con el comando.
  Si alguien mueve un Deal en HubSpot, el CRM interno no se entera y la siguiente sincronización
  del lead devuelve la etapa al estado que manda el panel.
- Las conversaciones de WhatsApp no entran solas: el equipo registra el contacto en el panel. La
  bandeja de conversaciones nativa de HubSpot con canal de WhatsApp no está en el plan gratuito.
- Los cambios de datos del cliente (nombre, email, mensaje) no se reenvían: solo reencolan los
  cambios de etapa y los del perfil del viajero.
- El perfil se asocia por email. Una cotización hecha con un correo distinto al de la cuenta queda
  como otro Contact en HubSpot.
- El teléfono solo llega desde `Contacto` de una cotización: una cuenta registrada no pide teléfono,
  así que un viajero sin cotizaciones va a HubSpot sin `phone`.
- La búsqueda de HubSpot es eventualmente consistente (unos segundos de retraso). Si un lead se reintenta justo
  después de crear su Deal, la búsqueda aún podría no verlo. Por eso el reintento es manual. Marcar
  `quinana_lead_id` como valor único en HubSpot cierra este hueco.
- Los leads creados antes de esta integración ya están en PENDIENTE (es el valor por defecto) y se enviarán
  en la primera ejecución.
- Sin control de *rate limit* (429): esos leads quedan en ERROR y se recuperan con el procedimiento anterior.
