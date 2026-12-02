<h1 align="center">Quinana Tours</h1>

<p align="center">
  Catálogo web de tours por Ecuador donde los viajeros internacionales<br>
  descubren experiencias y solicitan cotizaciones personalizadas.
</p>

## Índice

- [Descripción](#descripción)
- [Estado del proyecto](#estado-del-proyecto)
- [Funcionalidades](#funcionalidades)
- [Arquitectura MVC](#arquitectura-mvc)
- [Requisitos](#requisitos)
- [Instalación y ejecución](#instalación-y-ejecución)
- [Pruebas](#pruebas)
- [Estructura del proyecto](#estructura-del-proyecto)
- [Tecnologías](#tecnologías)
- [Cómo contribuir](#cómo-contribuir)
- [Contribuidores](#contribuidores)
- [Licencia](#licencia)

## Descripción

Quinana Tours es un catálogo web de tours por Ecuador (Andes, Amazonía y Galápagos) dirigido a viajeros extranjeros.

Los paquetes de turismo receptivo son de alto valor (de USD 1.500 a 10.000 o más) y el viajero quiere hablar con una persona antes de pagar. Por eso el sitio no usa un carrito de compras: cada llamado a la acción es «Solicitar cotización» o «Consultar disponibilidad», y el equipo de ventas cierra la venta de forma personalizada.

El repositorio contiene dos partes:

- **Aplicación Django (MVC):** panel interno donde el equipo inicia sesión y gestiona el catálogo de tours (crear, listar, editar y eliminar). Todas sus URLs están protegidas por autenticación.
- **Sitio Astro:** frontend público para los viajeros, generado como sitio estático para lograr la máxima velocidad y un buen posicionamiento en buscadores.

## Estado del proyecto

En desarrollo (MVP).

| Módulo | Estado |
|---|---|
| CRUD de tours con patrón MVC (Django) | Completado |
| Inicio y cierre de sesión con rutas protegidas (Django) | Completado |
| Página de acceso del sitio público (Astro): diseño, validación y términos | Interfaz completada |
| Catálogo público de tours y formulario «Solicitar cotización» (crea el lead en el CRM) | Completado |
| Panel interno (CRM): menú lateral, inicio y acceso solo para el equipo | Completado |
| Catálogo editable en el CRM (tours, destinos con fotos y categorías): el sitio público lo muestra tal cual | Completado |
| Gestión de cotizaciones (leads) en el CRM: lista, embudo, ficha e historial | Completado |
| Inicio del CRM con indicadores, gráficas y calendario de viajes | Completado |

## Funcionalidades

### Aplicación Django

- **Inicio de sesión del equipo** desde el «Acceso del equipo» del sitio público (`/login#equipo`), con usuario y contraseña de Django. Solo entran cuentas de personal (`is_staff`), mediante la API `/api/auth/staff-login/`. Django no tiene página de login propia.
- **Panel interno (CRM) en `/crm/`:** barra lateral desplegable (en escritorio se contrae a íconos y recuerda la elección; en móvil se abre con un botón), buscador de clientes y usuario en la barra superior. Solo entra el personal (`is_staff`): sin sesión se redirige al «Acceso del equipo» del sitio público y un viajero con sesión recibe una página 403. El catálogo de tours está en `/crm/catalogo/tours/` (la ruta antigua `/tours/` redirige ahí).
- **Cotizaciones (`/crm/cotizaciones/`):** lista con filtros (estado, responsable, tour, fechas y búsqueda), vista de embudo por etapas con el valor estimado de cada una, alta manual de cotizaciones que llegan por teléfono o WhatsApp, y ficha con contacto (email y WhatsApp), pasajeros, pagos, asignación de responsable, cambio de etapa, cierre (ganada, perdida o cancelada, con motivo) y reapertura. Cada cambio queda en el historial (`ActividadLead`) junto con las notas de seguimiento del equipo.
- **Catálogo en el CRM, única fuente del sitio público:** `/crm/catalogo/tours/` muestra cada tour como su tarjeta en la portada (foto, destino, días, título, descripción y precio) y `/crm/catalogo/destinos/` edita las regiones: nombre y frase en español e inglés, foto con su descripción y orden. Las fotos que se suben son propias: al cambiar la foto de un destino se borra el crédito de la anterior (las cuatro iniciales son de Wikimedia con licencia CC y su crédito se muestra en el pie mientras se usen). `/crm/catalogo/categorias/` edita los tipos de viaje (Aventura, Naturaleza y fauna, Cultura, Playa, Crucero y Lujo), con nombre en español e inglés y un ícono a elegir (`tours/iconos.py`); cada tour puede tener varios. Son las mismas etiquetas del perfil del viajero: a HubSpot solo se envían las que existen como opción de `intereses_de_viaje` (`INTERESES_HUBSPOT` en `tours/models.py`); «Naturaleza y fauna» y las creadas en el CRM se quedan en el sitio hasta crear esa opción en HubSpot. Un tour puede tener foto propia; si no, usa la de su destino. El sitio lo lee de `/api/tours/`, `/api/destinos/` y `/api/categorias/` (sección «Destinos», perfil de altitud, filtros por tipo de viaje y destino, etiquetas y fotos de las tarjetas y créditos del pie). Al editar, el CRM pide confirmar y lista los campos que cambiaron; al guardar, un aviso flotante animado confirma el cambio. Las fotos (JPG, PNG o WebP, hasta 5 MB) se guardan en `media/` en local y en el bucket `quinana-media` de **Cloudflare R2** en producción (el disco de Render se borra en cada despliegue); Astro las descarga al compilar y las sirve optimizadas en WebP. R2 se activa con las variables `R2_BUCKET`, `R2_ENDPOINT`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` y `R2_PUBLIC_DOMAIN` (`config/almacenamiento.py`); los tests siempre usan el disco local. Si se pierde el archivo de una foto de destino, `python manage.py cargar_catalogo` vuelve a poner la foto inicial.
- **Inicio del CRM:** filtro de periodo (30 días, 90 días o 12 meses) e indicadores con su variación frente al periodo anterior: solicitudes recibidas, ventas ganadas (USD), tasa de cierre y primera respuesta (mediana contra la meta de 24 h). Gráfica de solicitudes por semana o mes (ganadas y resto), «Requieren atención» (sin responsable, viaje cercano aún abierto, sin movimiento), calendario de viajes confirmados con los días en ruta, demanda por destino, canal de llegada y tabla del equipo. Todo se calcula con la base de datos en `crm/metricas.py` y se dibuja en SVG, sin librerías de gráficas.
- **Cierre de sesión** mediante una petición POST con protección CSRF. Tras cerrar sesión, se vuelve al «Acceso del equipo» y las rutas quedan bloqueadas otra vez.
- **CRUD de tours:** crear, listar, editar y eliminar tours (título, destino, duración, descripción y precio), con mensajes de confirmación.
- **Diseño responsive** con media queries para móvil, tableta y escritorio.

### Sitio Astro

- Página de acceso con pantalla de bienvenida, pestañas de inicio de sesión y registro, recuperación de contraseña y validación en español.
- Formulario «Solicitar cotización» en la portada (isla React con React Hook Form y Zod, en español e inglés). Envía a `POST /api/cotizaciones/`, que crea la cotización «Nueva» en el CRM con origen «Sitio web». Protegido con CSRF, un límite de 10 solicitudes por hora por IP y un campo trampa contra bots. El botón «Consultar» de cada tour lo deja preseleccionado.
- Términos y política de privacidad redactados con base en la Ley Orgánica de Protección de Datos Personales y la Ley Orgánica de Defensa del Consumidor del Ecuador.

## Arquitectura MVC

Django implementa el patrón MVC con su propia nomenclatura (MTV: Model, Template, View):

| Capa MVC | En Django | Archivo |
|---|---|---|
| Modelo | Modelo | [`tours/models.py`](tours/models.py): clase `Tour` y su tabla en la base de datos |
| Vista | Plantilla | [`tours/Vistas/`](tours/Vistas/) y [`templates/`](templates/): HTML que ve el usuario |
| Controlador | Vista | [`tours/views.py`](tours/views.py): recibe la petición, usa el modelo y elige la plantilla |
| Enrutamiento | URLconf | [`config/urls.py`](config/urls.py) y [`tours/urls.py`](tours/urls.py) |

La protección de las rutas se aplica en el controlador: cada vista hereda de `LoginRequiredMixin`, y la configuración de [`config/settings.py`](config/settings.py) (`LOGIN_URL` y `LOGOUT_REDIRECT_URL`, construidas con `FRONTEND_URL`) define adónde se envía al usuario.

## Requisitos

- [Python](https://www.python.org/) 3.12 o superior
- [Node.js](https://nodejs.org/) 22.12 o superior (solo para el sitio Astro)
- Git

## Instalación y ejecución

### 1. Clonar el repositorio

```bash
git clone https://github.com/jusfer24/Web-Page_Quinana-Tours.git
cd Web-Page_Quinana-Tours
```

### 2. Aplicación Django (login y CRUD)

1. Crea y activa un entorno virtual:

   ```bash
   python -m venv .venv
   # Windows
   .venv\Scripts\activate
   # macOS / Linux
   source .venv/bin/activate
   ```

2. Instala las dependencias y crea la base de datos:

   ```bash
   pip install -r requirements.txt
   python manage.py migrate
   ```

3. Crea un usuario para iniciar sesión:

   ```bash
   python manage.py createsuperuser
   ```

   Opcional: carga el catálogo y cotizaciones de ejemplo para probar el CRM. `cargar_catalogo` solo crea lo
   que falta y completa las fotos de los destinos, sin tocar lo editado en el CRM. Las cotizaciones de ejemplo
   usan correos `@demo.quinana.test` y se reemplazan al volver a ejecutarlo; `--borrar` las elimina:

   ```bash
   python manage.py cargar_catalogo
   python manage.py cargar_leads_demo
   ```

4. Inicia el servidor:

   ```bash
   python manage.py runserver
   ```

5. Inicia también el sitio Astro (paso 3) y abre <http://localhost:4321/login#equipo>. Ingresa con el usuario del paso 3; después verás el panel en <http://localhost:8000/crm/>.

### 3. Sitio Astro (opcional)

```bash
npm install
npx astro dev --background
```

Abre <http://localhost:4321/login>. Para detener el servidor usa `npx astro dev stop`.

> Usa `npm install` en lugar de `npm ci`: el archivo `package-lock.json` todavía no está sincronizado con `package.json`.

## Pruebas

La aplicación Django incluye pruebas automáticas del acceso y la protección de las rutas. Las apps están en `apps/`, así que se indican por nombre:

```bash
python manage.py test tours accounts crm
```

| Prueba | Qué comprueba |
|---|---|
| `AuthApiTestCase` | Inicio de sesión, registro y cierre de sesión de los viajeros (`/api/auth/`) |
| `StaffLoginApiTestCase` | Acceso del equipo: entra el personal con usuario; un viajero o una contraseña incorrecta no |
| `CrmLoginRedirectTestCase` | Sin sesión, el CRUD envía al «Acceso del equipo»; `/login/` de Django ya no existe; cerrar sesión vuelve al acceso |
| `PublicTourApiTestCase`, `PublicDestinationApiTestCase` | Catálogo público de solo lectura (`/api/tours/`, `/api/destinos/`), con los textos de los destinos que antes estaban fijos en el sitio |
| `CategoriasTestCase` | Varias categorías por tour, ícono elegible (solo de la lista), slug generado y estable al renombrar, borrar una categoría no borra tours, categorías iniciales |
| `CatalogoEnElCrmTestCase` | Lo editado en el CRM llega a la API: fotos (formato, descripción obligatoria, se borra la anterior), destinos, permisos, no se borra lo que está en uso y `cargar_catalogo` no pisa lo editado |
| `PanelAccessTestCase` | El CRM es solo para el personal (403 amable para viajeros), menú con la sección activa y redirecciones de las rutas antiguas |
| `SolicitudCotizacionApiTests` | Formulario del sitio: crea la cotización, valida, campo trampa, CSRF y límite de envíos |
| `InicioMetricasTests` | Indicadores del periodo, avisos, calendario de viajes y coordenadas del SVG con punto decimal |
| `LeadServicesTests`, `LeadListTests`, `LeadCreateTests`, `LeadDetailActionsTests` | Etapas del embudo e historial, filtros y embudo, alta manual, acciones de la ficha (asignar, avanzar, cerrar con motivo, notas, pagos) y permisos |

## Estructura del proyecto

```text
Web-Page_Quinana-Tours/
├── config/                  # Configuración del proyecto Django
│   ├── settings.py              # Ajustes, incluida la configuración de login
│   └── urls.py                  # Rutas principales: /crm/, /logout/, /api/
├── crm/                     # Panel interno: acceso del personal (mixins.py), inicio, menú y cotizaciones
│   ├── services.py              # Acciones sobre cotizaciones (cada una deja su rastro en el historial)
│   ├── metricas.py              # Indicadores y gráficas del inicio
│   ├── api.py                   # POST /api/cotizaciones/ (formulario del sitio público)
│   └── management/commands/     # cargar_leads_demo: cotizaciones de ejemplo
├── tours/                   # Aplicación del CRUD de tours
│   ├── models.py                # Modelo (M)
│   ├── views.py                 # Controladores (C), protegidos con StaffRequiredMixin
│   ├── forms.py                 # Formulario de tours
│   ├── urls.py                  # Rutas del CRUD
│   ├── tests.py                 # Pruebas de login y CRUD
│   └── Vistas/                  # Plantillas del CRUD (V)
├── templates/               # Plantillas compartidas (V)
│   ├── base.html                # Estructura común y barra de usuario
│   ├── crm/base_crm.html        # Layout del panel con el menú lateral
│   └── 403.html                 # Página «solo para el equipo»
├── static/                  # CSS e imágenes de la aplicación Django
├── manage.py
├── requirements.txt         # Dependencias de Python
├── src/                     # Sitio Astro (frontend público)
│   ├── components/              # Formularios de acceso y términos
│   ├── pages/                   # Rutas del sitio (index.astro, login.astro)
│   ├── scripts/                 # Validación en el cliente
│   └── styles/                  # Estilos
├── public/                  # Archivos estáticos del sitio Astro
└── package.json             # Dependencias de Node.js
```

## Tecnologías

| Capa | Tecnología |
|---|---|
| Backend, login y CRUD | [Django](https://www.djangoproject.com) 5.2 |
| Base de datos (desarrollo) | SQLite |
| Frontend público | [Astro](https://astro.build) con generación estática |
| Interactividad | [React](https://react.dev) (islas), solo para formularios y calculadoras |
| Estilos | CSS con media queries y [Tailwind CSS](https://tailwindcss.com) |
| Base de datos (producción, planificado) | [PostgreSQL](https://www.postgresql.org) |
| Infraestructura (planificado) | [Cloudflare Pages](https://pages.cloudflare.com) para el frontend y un VPS en [Hetzner](https://www.hetzner.com) con Docker para el backend |

## Cómo contribuir

1. Crea una rama a partir de `develop` con el prefijo que corresponda:

   | Prefijo | Uso | Ejemplo |
   |---|---|---|
   | `feature/` | Nueva funcionalidad | `feature/catalogo-tours` |
   | `fix/` | Corrección de errores | `fix/validacion-correo` |
   | `docs/` | Documentación | `docs/guia-despliegue` |
   | `chore/` | Mantenimiento y configuración | `chore/actualizar-dependencias` |

2. Escribe los mensajes de commit con el formato [Conventional Commits](https://www.conventionalcommits.org/es/v1.0.0/):

   ```text
   feat(auth): protege las rutas del CRUD con inicio de sesión
   fix(tours): corrige la columna de acciones de la tabla
   docs: documenta la instalación de Django
   ```

3. Ejecuta `python manage.py test` antes de subir tus cambios.

4. Sube tu rama y abre un Pull Request hacia `develop`. Cuando `develop` esté estable, se integra en `main`, que siempre contiene código listo para producción.

## Contribuidores

| [<img src="https://github.com/jusfer24.png" width="100" alt="Foto de perfil de Justin Basantes"><br><sub>Justin Basantes</sub>](https://github.com/jusfer24) | [<img src="https://github.com/KamiNSoria.png" width="100" alt="Foto de perfil de KamiNSoria"><br><sub>KamiNSoria</sub>](https://github.com/KamiNSoria) |
| :---: | :---: |

## Licencia

Licencia pendiente de definir. Mientras tanto, todos los derechos están reservados por sus autores.

La fotografía de la Laguna del Quilotoa es de [Omri D. Cohen en Unsplash](https://unsplash.com/photos/MzeSloMrFTY) y se usa bajo la [Licencia Unsplash](https://unsplash.com/license).
