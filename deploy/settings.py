"""Django settings for the Docker image.

Loads the app's own comsc4/settings.py unchanged and adjusts only what a
container behind APISIX needs, so a new version of the app can be dropped in
without editing its settings:

- Runtime data (SQLite database, uploads, backups, audit logs, secret key)
  lives in DATA_DIR, a mounted volume, so it survives image updates.
- DEBUG is off unless DJANGO_DEBUG=1.
- WhiteNoise serves /static/ and deploy/urls.py serves /media/ (with DEBUG off
  Django serves neither).
- HTTPS is detected from APISIX's X-Forwarded-Proto, so logins and other POSTs
  pass Django's CSRF origin check.
- Errors are logged to the container output.
"""
import os
import secrets
from pathlib import Path

DATA_DIR = Path(os.environ.get('DATA_DIR', '/app/data'))


def _secret_key():
    """DJANGO_SECRET_KEY if set, else a random key kept in DATA_DIR."""
    key = os.environ.get('DJANGO_SECRET_KEY', '').strip()
    if key:
        return key
    key_file = DATA_DIR / '.secret_key'
    if key_file.exists():
        stored = key_file.read_text(encoding='utf-8').strip()
        if len(stored) >= 32:
            return stored
    key = secrets.token_urlsafe(50)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    key_file.write_text(key, encoding='utf-8')
    key_file.chmod(0o600)
    return key


# comsc4.settings reads DJANGO_SECRET_KEY; set it first so its built-in
# development key is never used.
os.environ['DJANGO_SECRET_KEY'] = _secret_key()

# Load only EDUPRINT_* keys from persistent DATA_DIR/.env so rotations made via
# the Admin UI survive container rebuilds/restarts without overriding core settings.
_persistent_env_file = DATA_DIR / '.env'
if _persistent_env_file.exists():
    try:
        from dotenv import dotenv_values
        _persisted_vals = dotenv_values(_persistent_env_file)
    except Exception:
        _persisted_vals = {}
        for _line in _persistent_env_file.read_text(encoding='utf-8').splitlines():
            _s = _line.strip()
            if _s and not _s.startswith('#') and '=' in _s:
                _k, _v = _s.split('=', 1)
                _persisted_vals[_k.strip()] = _v.strip()
    for _k, _v in _persisted_vals.items():
        if _k.startswith('EDUPRINT_') and _v is not None:
            os.environ[_k] = str(_v)

from comsc4.settings import *  # noqa: E402,F401,F403
from comsc4.settings import ALLOWED_HOSTS, DATABASES, MIDDLEWARE, env_bool  # noqa: E402

DEBUG = env_bool('DJANGO_DEBUG', False)

DATABASES['default']['NAME'] = DATA_DIR / 'db.sqlite3'
MEDIA_ROOT = DATA_DIR / 'media'
BACKUP_DIR = DATA_DIR / 'backups'
AUDIT_LOG_DIR = DATA_DIR / 'audit_logs'
EDUPRINT_CACHE_FILE = Path(os.environ.get('EDUPRINT_CACHE_FILE') or (DATA_DIR / 'eduprint_cache.json'))
EDUPRINT_ENV_FILE = Path(os.environ.get('EDUPRINT_ENV_FILE') or (DATA_DIR / '.env'))

MIDDLEWARE = list(MIDDLEWARE)
MIDDLEWARE.insert(0, 'deploy.middleware.ProxyClientIPMiddleware')
MIDDLEWARE.insert(
    MIDDLEWARE.index('django.middleware.security.SecurityMiddleware') + 1,
    'whitenoise.middleware.WhiteNoiseMiddleware',
)
# Static files are collected into STATIC_ROOT when the image is built.
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage'},
}
ROOT_URLCONF = 'deploy.urls'

# ALLOWED_HOSTS and CSRF_TRUSTED_ORIGINS come from DJANGO_ALLOWED_HOSTS and
# DJANGO_CSRF_TRUSTED_ORIGINS (comsc4.settings). Keep localhost allowed for the
# container healthcheck.
if '*' not in ALLOWED_HOSTS:
    ALLOWED_HOSTS = [*ALLOWED_HOSTS, 'localhost', '127.0.0.1']

# Only APISIX can reach the container, so its X-Forwarded-Proto can be trusted.
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'
SESSION_COOKIE_SECURE = env_bool('DJANGO_SECURE_COOKIES', False)
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {'console': {'class': 'logging.StreamHandler'}},
    'root': {'handlers': ['console'], 'level': os.environ.get('DJANGO_LOG_LEVEL', 'WARNING')},
}
