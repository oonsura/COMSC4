"""
Django settings for comsc4 (ระบบจัดการการเรียนการสอนวิทยาการคำนวณ โรงเรียนเทพศิรินทร์)
ครอบคลุมโมดูล A-H:
- โมดูล A: ระบบล็อกอิน Google OAuth (@debsirin.ac.th), 1-Session Guard (เลือกเตะเครื่องเก่าหรือคงเครื่องเดิม), โปรไฟล์หมุน/Crop รูป
- โมดูล B: เนื้อหาบทเรียน และแบบทดสอบ AI (Claude API / Gemini API / Smart Generator)
- โมดูล C: กิจกรรมการเรียนรู้ ส่งผลงาน และสุ่มนำเสนอผลงานพร้อมรูปประจำตัว
- โมดูล D: เช็คชื่อด้วยโค้ด + ตรวจ IP + ผูกแผนผังที่นั่งห้องเรียน
- โมดูล E: ระบบคะแนนรวมและกฎคะแนนอัตโนมัติ (Sorting Top X, Bingo Winner, Lotto Pick)
- โมดูล F: ระบบกิจกรรมเรียงลำดับ (dsbasicsorting) พร้อมโหมดสอบและ Real-time Progress
- โมดูล G: ระบบเกม Bingo (สร้างตาราง, สุ่มปกติ/มีเงื่อนไข/นักเรียนเลือกพร้อม Guard ไม่ให้มุม-กลาง-Bingo ทันที, สถิติ)
- โมดูล H: ระบบ Debsirin Lotto (สุ่มเลขประจำตัว 5 หลัก สล็อตแมชชีน, ลบรายชื่อพร้อมเหตุผล, ประวัติการสุ่ม)
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

try:
    from dotenv import load_dotenv
    load_dotenv(BASE_DIR / '.env')
except ImportError:
    pass


def env_bool(name, default=False):
    return os.environ.get(name, str(default)).lower() in ('1', 'true', 'yes', 'on')


SECRET_KEY = os.environ.get(
    'DJANGO_SECRET_KEY',
    'django-insecure-comsc4-debsirin-secret-key-2026-!@#',
)
DEBUG = env_bool('DJANGO_DEBUG', True)
_env_allowed_hosts = os.environ.get('DJANGO_ALLOWED_HOSTS', '').strip()
if _env_allowed_hosts:
    ALLOWED_HOSTS = [h.strip() for h in _env_allowed_hosts.split(',') if h.strip()]
elif DEBUG:
    ALLOWED_HOSTS = ['*']
else:
    ALLOWED_HOSTS = ['localhost', '127.0.0.1', '127.0.0.4', 'testserver']
CSRF_TRUSTED_ORIGINS = [
    h.strip()
    for h in os.environ.get(
        'DJANGO_CSRF_TRUSTED_ORIGINS',
        'http://127.0.0.4:8004,http://localhost:8004,http://127.0.0.1:8004,http://localhost:8000,http://127.0.0.1:8000,https://*.app.github.dev,https://*.github.dev',
    ).split(',')
    if h.strip()
]
CSRF_FAILURE_VIEW = 'core.views.csrf_failure_view'

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',
    'core.apps.CoreConfig',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'core.middleware.SingleSessionEnforcementMiddleware',
]

ROOT_URLCONF = 'comsc4.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'core.context_processors.site_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'comsc4.wsgi.application'
ASGI_APPLICATION = 'comsc4.asgi.application'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
        'OPTIONS': {'timeout': 25},
    }
}

CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'comsc4-default-cache',
        'TIMEOUT': 30,
        'OPTIONS': {'MAX_ENTRIES': 2000},
    }
}

AUTH_USER_MODEL = 'core.User'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 4}},
]

LOGIN_URL = 'core:login'
LOGIN_REDIRECT_URL = 'core:home'
LOGOUT_REDIRECT_URL = 'core:login'

SESSION_COOKIE_AGE = 86400
SESSION_SAVE_EVERY_REQUEST = False
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SAMESITE = 'Lax'
X_FRAME_OPTIONS = 'SAMEORIGIN'
SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'

LANGUAGE_CODE = 'th'
TIME_ZONE = 'Asia/Bangkok'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

BACKUP_DIR = BASE_DIR / 'backups'
AUDIT_LOG_DIR = BASE_DIR / 'audit_logs'

DATA_UPLOAD_MAX_NUMBER_FIELDS = 20000
FILE_UPLOAD_MAX_MEMORY_SIZE = 15 * 1024 * 1024

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

DEFAULT_ADMIN_USERNAME = 'admin'
DEFAULT_ADMIN_PASSWORD = '1234'

# Google OAuth 2.0 / OIDC Sign-In (Environment Variables take precedence over DB settings)
GOOGLE_OAUTH_CLIENT_ID = (
    os.environ.get('GOOGLE_OAUTH_CLIENT_ID')
    or os.environ.get('GOOGLE_CLIENT_ID')
    or ''
).strip()
GOOGLE_OAUTH_CLIENT_SECRET = (
    os.environ.get('GOOGLE_OAUTH_CLIENT_SECRET')
    or os.environ.get('GOOGLE_CLIENT_SECRET')
    or ''
).strip()
GOOGLE_OAUTH_REDIRECT_URI = (
    os.environ.get('GOOGLE_OAUTH_REDIRECT_URI')
    or os.environ.get('GOOGLE_REDIRECT_URI')
    or ''
).strip()
GOOGLE_OAUTH_ALLOWED_DOMAIN = (
    os.environ.get('GOOGLE_OAUTH_ALLOWED_DOMAIN')
    or ''
).strip().lower().lstrip('@')

# EDUPRINT Directory Data Center API (Server-to-Server only; never expose key to browser)
EDUPRINT_API_BASE_URL = (os.environ.get('EDUPRINT_API_BASE_URL') or '').strip().rstrip('/')
EDUPRINT_API_KEY = (os.environ.get('EDUPRINT_API_KEY') or '').strip()
try:
    _eduprint_ttl = int(os.environ.get('EDUPRINT_META_TTL_SECONDS', '300') or '300')
except ValueError:
    _eduprint_ttl = 300
EDUPRINT_META_TTL_SECONDS = max(60, min(600, _eduprint_ttl))
try:
    EDUPRINT_API_TIMEOUT_SECONDS = max(2.0, float(os.environ.get('EDUPRINT_API_TIMEOUT_SECONDS', '10') or '10'))
except ValueError:
    EDUPRINT_API_TIMEOUT_SECONDS = 10.0
_eduprint_cache_env = (os.environ.get('EDUPRINT_CACHE_FILE') or '').strip()
EDUPRINT_CACHE_FILE = Path(_eduprint_cache_env) if _eduprint_cache_env else (BASE_DIR / 'eduprint_cache.json')
_eduprint_env_file = (os.environ.get('EDUPRINT_ENV_FILE') or '').strip()
EDUPRINT_ENV_FILE = Path(_eduprint_env_file) if _eduprint_env_file else (BASE_DIR / '.env')

if not DEBUG:
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_BROWSER_XSS_FILTER = True
    SESSION_COOKIE_SECURE = env_bool('DJANGO_SECURE_COOKIES', True)
    CSRF_COOKIE_SECURE = env_bool('DJANGO_SECURE_COOKIES', True)
    SECURE_SSL_REDIRECT = env_bool('DJANGO_SECURE_SSL_REDIRECT', False)
    SECURE_HSTS_SECONDS = int(os.environ.get('DJANGO_SECURE_HSTS_SECONDS', '0') or '0')
    if env_bool('DJANGO_USE_X_FORWARDED_PROTO', False):
        SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
