import os
from pathlib import Path
import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent

# Clé secrète : en production, définir la variable d'environnement SECRET_KEY.
SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-hmd-a-remplacer-avant-mise-en-production')
# Clé Fernet réservée aux codes/mots de passe consultables par les administrateurs.
# À définir sur Render ; à défaut, une clé est dérivée proprement depuis SECRET_KEY.
SECRET_CODE_FERNET_KEY = os.environ.get('SECRET_CODE_FERNET_KEY', '').strip()
# DEBUG=True en local par défaut ; mettre DEBUG=False en production.
DEBUG = os.environ.get('DEBUG', 'True').lower() in ('1', 'true', 'yes')
# Hôtes autorisés (séparés par des virgules). Exemple : "monapp.onrender.com,localhost"
# On conserve la variable d'environnement ALLOWED_HOSTS si présente, tout en garantissant
# les hôtes indispensables (local + domaine Render) pour éviter les DisallowedHost.
_ALLOWED_HOSTS_ENV = [h.strip() for h in os.environ.get('ALLOWED_HOSTS', '').split(',') if h.strip()]
ALLOWED_HOSTS = _ALLOWED_HOSTS_ENV or ['localhost', '127.0.0.1']
for _host in ('localhost', '127.0.0.1', 'hmd-dabou-stats-1.onrender.com'):
    if _host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_host)
# Render expose automatiquement le hostname public du service.
_render_host = os.environ.get('RENDER_EXTERNAL_HOSTNAME', '').strip()
if _render_host and _render_host not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_render_host)

# Origines CSRF de confiance pour le HTTPS (séparées par des virgules).
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.environ.get('CSRF_TRUSTED_ORIGINS', '').split(',') if o.strip()]
for _origin in ('https://hmd-dabou-stats-1.onrender.com',):
    if _origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(_origin)
if _render_host:
    _render_origin = f'https://{_render_host}'
    if _render_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(_render_origin)

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'gestion',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',  # sert les fichiers statiques en production
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'gestion.middleware.NoCacheDevMiddleware',
]

ROOT_URLCONF = 'config.urls'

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
                'gestion.context_processors.profil_utilisateur',
                'gestion.context_processors.apparence_et_permissions',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# Base de données : PostgreSQL via DATABASE_URL sur Render, SQLite en local.
_database_url = os.environ.get('DATABASE_URL', '').strip()
DATABASES = {
    'default': dj_database_url.config(
        default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
        conn_max_age=600,
        ssl_require=bool(_database_url),
    )
}

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'fr'
TIME_ZONE = 'Africa/Abidjan'
USE_I18N = True
USE_TZ = True

STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
# WhiteNoise : compression des fichiers statiques (sans manifest pour compatibilité
# avec les fichiers vendor bootstrap/fontawesome locaux).
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}
MEDIA_URL = 'media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Persistance des médias (images, PDF, vidéos) :
# - par défaut en développement : stockage local (MEDIA_ROOT) ;
# - en production : Cloudflare R2 / S3 via django-storages + boto3 dès que
#   USE_R2_STORAGE=true et que les identifiants/bucket sont fournis.
# R2 n'utilise pas les ACL S3 et requiert le region "auto" + adressage en chemin.
USE_R2_STORAGE = os.environ.get('USE_R2_STORAGE', '').strip().lower() in ('1', 'true', 'yes')
R2_BUCKET_NAME = os.environ.get('R2_BUCKET_NAME', '').strip()
R2_ENDPOINT_URL = os.environ.get('R2_ENDPOINT_URL', '').strip()
R2_ACCESS_KEY_ID = os.environ.get('R2_ACCESS_KEY_ID', '').strip()
R2_SECRET_ACCESS_KEY = os.environ.get('R2_SECRET_ACCESS_KEY', '').strip()
R2_CUSTOM_DOMAIN = os.environ.get('R2_CUSTOM_DOMAIN', '').strip()

STOCKAGE_R2_ACTIF = bool(
    USE_R2_STORAGE and R2_BUCKET_NAME and R2_ENDPOINT_URL and R2_ACCESS_KEY_ID and R2_SECRET_ACCESS_KEY
)

if STOCKAGE_R2_ACTIF:
    STORAGES["default"] = {"BACKEND": "storages.backends.s3boto3.S3Boto3Storage"}
    AWS_ACCESS_KEY_ID = R2_ACCESS_KEY_ID
    AWS_SECRET_ACCESS_KEY = R2_SECRET_ACCESS_KEY
    AWS_STORAGE_BUCKET_NAME = R2_BUCKET_NAME
    AWS_S3_ENDPOINT_URL = R2_ENDPOINT_URL
    AWS_S3_REGION_NAME = os.environ.get('R2_REGION_NAME', 'auto').strip() or 'auto'
    AWS_S3_ADDRESSING_STYLE = 'path'
    AWS_DEFAULT_ACL = None
    AWS_QUERYSTRING_AUTH = False
    AWS_S3_FILE_OVERWRITE = False
    AWS_S3_OBJECT_PARAMETERS = {'CacheControl': 'max-age=86400'}
    if R2_CUSTOM_DOMAIN:
        AWS_S3_CUSTOM_DOMAIN = R2_CUSTOM_DOMAIN
        MEDIA_URL = f'https://{R2_CUSTOM_DOMAIN}/'
    else:
        MEDIA_URL = f'{R2_ENDPOINT_URL.rstrip("/")}/{R2_BUCKET_NAME}/'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

LOGIN_URL = 'connexion'
LOGIN_REDIRECT_URL = 'tableau_de_bord'
LOGOUT_REDIRECT_URL = 'connexion'
