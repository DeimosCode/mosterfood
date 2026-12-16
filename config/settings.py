"""
Configuración de Django para el proyecto "Pedidos por WhatsApp".

Las variables de entorno permiten adaptar la tienda sin tocar el código:
  DJANGO_SECRET_KEY, DJANGO_DEBUG, DJANGO_ALLOWED_HOSTS, DJANGO_CSRF_TRUSTED_ORIGINS,
  BUSINESS_NAME, BUSINESS_WHATSAPP, BUSINESS_HOURS
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Carga variables KEY=VALUE desde un .env local sin pisar las del sistema."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv(BASE_DIR / ".env")


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "si", "sí", "on"}


def _env_list(name: str, default: str) -> list[str]:
    raw = os.environ.get(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


DEBUG = _env_bool("DJANGO_DEBUG", True)

SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "dev-only-insegura-cambia-esta-clave-en-produccion-0!9x",
)

# En desarrollo se acepta cualquier host para poder abrir la tienda desde el
# celular usando la IP local o un túnel (ngrok, cloudflared, etc.).
ALLOWED_HOSTS = _env_list(
    "DJANGO_ALLOWED_HOSTS",
    "*" if DEBUG else "localhost,127.0.0.1",
)

CSRF_TRUSTED_ORIGINS = _env_list("DJANGO_CSRF_TRUSTED_ORIGINS", "")
if DEBUG and not CSRF_TRUSTED_ORIGINS:
    # Permite túneles HTTPS habituales durante el desarrollo.
    CSRF_TRUSTED_ORIGINS = ["https://*.ngrok-free.app", "https://*.trycloudflare.com"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "pedidos.apps.PedidosConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "pedidos.context_processors.business",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es-cl"
TIME_ZONE = "America/Santiago"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Sesión / acceso al panel de cocina -------------------------------------
LOGIN_URL = "cocina_login"
LOGIN_REDIRECT_URL = "cocina_panel"
LOGOUT_REDIRECT_URL = "menu"
# El carrito vive en la sesión: lo conservamos por 7 días.
SESSION_COOKIE_AGE = 60 * 60 * 24 * 7
SESSION_SAVE_EVERY_REQUEST = True

# --- Datos del negocio -------------------------------------------------------
BUSINESS_NAME = os.environ.get("BUSINESS_NAME", "Monsterfood")
BUSINESS_TAGLINE = os.environ.get("BUSINESS_TAGLINE", "Comida real, sabor de verdad")
# Número de WhatsApp del negocio en formato internacional, solo dígitos.
# Ejemplo Chile: 56912345678. Si queda vacío se oculta el botón de WhatsApp.
BUSINESS_WHATSAPP = "".join(
    ch for ch in os.environ.get("BUSINESS_WHATSAPP", "56912345678") if ch.isdigit()
)
BUSINESS_HOURS = os.environ.get("BUSINESS_HOURS", "Lunes a domingo · 12:00 a 23:30")
# Dirección pública del sitio (por ejemplo https://monsterfood.cl o el enlace
# HTTPS de un túnel). Si está vacía se usa el host de la petición actual, que en
# desarrollo es http://127.0.0.1:8000 y solo funciona en este computador.
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "").strip().rstrip("/")

# En Render la URL pública se entrega automáticamente. La usamos para los
# enlaces de retorno/webhook de Mercado Pago y para confiar en el dominio.
RENDER_EXTERNAL_HOSTNAME = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()
RENDER_EXTERNAL_URL = os.environ.get("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
if RENDER_EXTERNAL_HOSTNAME and "*" not in ALLOWED_HOSTS and RENDER_EXTERNAL_HOSTNAME not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)
if RENDER_EXTERNAL_URL:
    if not PUBLIC_BASE_URL:
        PUBLIC_BASE_URL = RENDER_EXTERNAL_URL
    if RENDER_EXTERNAL_URL not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(RENDER_EXTERNAL_URL)

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
if not DEBUG:
    CSRF_COOKIE_SECURE = True
    SESSION_COOKIE_SECURE = True

# Número fijo que recibe automáticamente cada pedido nuevo por WhatsApp.
# Si no se define ORDER_ALERT_WHATSAPP se usa el WhatsApp del negocio.
ORDER_ALERT_WHATSAPP = "".join(
    ch
    for ch in os.environ.get(
        "ORDER_ALERT_WHATSAPP", os.environ.get("BUSINESS_WHATSAPP", "56912345678")
    )
    if ch.isdigit()
)

# WhatsApp Cloud API (Meta) para envío automático de mensajes. Sin estos datos
# el sistema no envía mensajes automáticos, pero genera los enlaces wa.me.
WHATSAPP_CLOUD_TOKEN = os.environ.get("WHATSAPP_CLOUD_TOKEN", "").strip()
WHATSAPP_PHONE_NUMBER_ID = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "").strip()
WHATSAPP_API_VERSION = os.environ.get("WHATSAPP_API_VERSION", "v25.0").strip()


def _env_int(name: str, default: int) -> int:
    try:
        return int(str(os.environ.get(name, default)).strip())
    except (TypeError, ValueError):
        return default


# Costo fijo de delivery en pesos chilenos (0 = sin costo).
DELIVERY_FEE = max(0, _env_int("DELIVERY_FEE", 2000))

# WhatsApp del repartidor: si está definido, el panel de cocina envía el aviso
# de cada pedido listo directo a su celular con un solo toque.
COURIER_WHATSAPP = "".join(
    ch for ch in os.environ.get("COURIER_WHATSAPP", "") if ch.isdigit()
)

# --- Mercado Pago (Checkout Pro) ---------------------------------------------
# Sin credenciales, la tienda usa un simulador local de Mercado Pago para que
# se pueda probar todo el flujo. Con Access Token, redirige al Checkout Pro real
# usando siempre init_point (Mercado Pago decide sandbox/prueba según el token).
MERCADO_PAGO_ENV = os.environ.get("MERCADO_PAGO_ENV", "sandbox").strip().lower()
MERCADO_PAGO_ACCESS_TOKEN = os.environ.get("MERCADO_PAGO_ACCESS_TOKEN", "").strip()
MERCADO_PAGO_PUBLIC_KEY = os.environ.get("MERCADO_PAGO_PUBLIC_KEY", "").strip()
MERCADO_PAGO_WEBHOOK_SECRET = os.environ.get("MERCADO_PAGO_WEBHOOK_SECRET", "").strip()
