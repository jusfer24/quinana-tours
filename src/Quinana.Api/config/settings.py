import os
import sys

import dj_database_url
from dotenv import load_dotenv
from pathlib import Path

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent

# Las apps de apps/ se importan por su nombre.
sys.path.insert(0, os.path.join(BASE_DIR, 'apps'))

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.getenv('DJANGO_SECRET_KEY')

# Sin token todo funciona igual: no se envía nada y el comando sincronizar_hubspot se niega a correr.
HUBSPOT_ACCESS_TOKEN = os.getenv("HUBSPOT_ACCESS_TOKEN") or os.getenv("HUBSPOT_API_KEY", "")
HUBSPOT_ENABLED = bool(HUBSPOT_ACCESS_TOKEN)
HUBSPOT_PIPELINE_ID = os.getenv("HUBSPOT_PIPELINE_ID", "default")
HUBSPOT_DEAL_STAGE_ID = os.getenv("HUBSPOT_DEAL_STAGE_ID", "")
# Vacío = no se envía; la propiedad debe existir antes en HubSpot.
HUBSPOT_PROP_CANAL_ORIGEN = os.getenv("HUBSPOT_PROP_CANAL_ORIGEN", "")
# Con "False" solo envía el comando sincronizar_hubspot.
HUBSPOT_ENVIO_INMEDIATO = os.getenv("HUBSPOT_ENVIO_INMEDIATO", "True").lower() != "false"

# En producción render.yaml pone DJANGO_DEBUG=False.
DEBUG = os.getenv('DJANGO_DEBUG', 'True').lower() == 'true'

# Pagos en línea (integrations/pagos). PAGOS_PASARELA elige el Adapter (ver registro.py):
# "paypal" o "simulada" (aprueba todo, solo para desarrollo). Sin credenciales el sitio sigue
# igual: «Pagar ahora» avisa que no está disponible y la cotización funciona como siempre.
PAGOS_PASARELA = os.getenv("PAGOS_PASARELA", "paypal")
PAGOS_PERMITIR_SIMULADA = DEBUG
PAYPAL_CLIENT_ID = os.getenv("PAYPAL_CLIENT_ID", "")
PAYPAL_SECRET = os.getenv("PAYPAL_SECRET", "")
PAYPAL_ENTORNO = os.getenv("PAYPAL_ENTORNO", "sandbox")  # sandbox o live

ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')
    if host.strip()
]
if os.getenv('RENDER_EXTERNAL_HOSTNAME'):
    ALLOWED_HOSTS.append(os.environ['RENDER_EXTERNAL_HOSTNAME'])

# El front y la API deben compartir dominio para que el navegador envíe la cookie de sesión.
FRONTEND_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        'FRONTEND_ORIGINS', 'http://localhost:4321,http://localhost:4322'
    ).split(',')
    if origin.strip()
]
FRONTEND_URL = os.getenv('FRONTEND_URL', 'http://localhost:4321/')

# Django no tiene login propio: el CRM envía al «Acceso del equipo» del sitio.
LOGIN_URL = LOGOUT_REDIRECT_URL = f"{FRONTEND_URL.rstrip('/')}/login#equipo"
CORS_ALLOWED_ORIGINS = FRONTEND_ORIGINS
CORS_ALLOW_CREDENTIALS = True
CORS_URLS_REGEX = r'^/api/.*$'
CSRF_TRUSTED_ORIGINS = FRONTEND_ORIGINS

# Con front y API en dominios distintos, COOKIE_SAMESITE=None; Safari puede bloquearla igual.
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')  # Render termina el HTTPS
    SESSION_COOKIE_SAMESITE = CSRF_COOKIE_SAMESITE = os.getenv('COOKIE_SAMESITE', 'Lax')

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.SessionAuthentication',
    ],
    'DEFAULT_RENDERER_CLASSES': ['rest_framework.renderers.JSONRenderer'],
    # Capturas con más margen: el comprador puede reintentar con otra tarjeta.
    'DEFAULT_THROTTLE_RATES': {'cotizaciones': '10/hour', 'pagos': '20/hour', 'pagos_captura': '60/hour'},
}


INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    "rest_framework",
    "corsheaders",
    "tours",
    "accounts",
    "crm",
    "integrations.hubspot",
    "integrations.pagos",
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',  # sirve static/ en producción
    'django.contrib.sessions.middleware.SessionMiddleware',
    'corsheaders.middleware.CorsMiddleware',  # antes de CommonMiddleware
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'



TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [
            BASE_DIR / 'apps' / 'tours' / 'Vistas',
            BASE_DIR / 'apps' / 'crm' / 'Vistas',
            BASE_DIR / 'templates',
        ],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'crm.context_processors.panel',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# Sin DATABASE_URL se usa SQLite local.
DATABASES = {
    'default': dj_database_url.config(
        default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
        conn_max_age=600,
    )
}


AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


LANGUAGE_CODE = 'es'

TIME_ZONE = 'America/Guayaquil'

USE_I18N = True

USE_TZ = True


STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
# El disco de Render se borra en cada despliegue: en producción hace falta almacenamiento externo.
MEDIA_URL = 'media/'
MEDIA_ROOT = BASE_DIR / 'media'
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage'},
}

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
