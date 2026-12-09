"""Settings for the isolated end-to-end test stack (deployment/docker-compose.test.yml).

Everything external is redirected to local fakes so runs are deterministic
and offline:
  * OSM API + OAuth2   -> tests/fakes/osm_api (FAKE_OSM_URL)
  * e-mail             -> file backend (E2E_MAIL_DIR), readable by tests
  * celery             -> eager, no broker needed
  * cache              -> local memory (per-process, reset with the server)
"""
import os

from .dev import *  # noqa

E2E_STACK = True

# Hard guard: the e2e stack flushes and reseeds its databases. Refuse to boot
# against anything but the isolated e2e-* database hosts.
for _alias, _db in DATABASES.items():  # noqa: F405
    if not str(_db.get('HOST', '')).startswith('e2e-'):
        from django.core.exceptions import ImproperlyConfigured
        raise ImproperlyConfigured(
            f'core.settings.e2e refuses DB "{_alias}" on host '
            f'"{_db.get("HOST")}": only e2e-* hosts are allowed'
        )

SECRET_KEY = 'e2e-not-secret-key-only-for-isolated-test-stack'
DEBUG = True
ALLOWED_HOSTS = ['*']
TIME_ZONE = 'UTC'

# ------------------------------------------------------------------ OSM ----
FAKE_OSM_URL = os.environ.get('FAKE_OSM_URL', 'http://localhost:2199')
OSM_API_URL = FAKE_OSM_URL
AUTHENTICATION_BACKENDS = (
    'core.backends.dev_openstreetmap.OpenStreetMapDevOAuth',
    'django.contrib.auth.backends.ModelBackend',
)
SOCIAL_AUTH_AUTHENTICATION_BACKENDS = (
    'core.backends.dev_openstreetmap.OpenStreetMapDevOAuth',
)
SOCIAL_AUTH_OPENSTREETMAP_OAUTH2_KEY = 'e2e-client-id'
SOCIAL_AUTH_OPENSTREETMAP_OAUTH2_SECRET = 'e2e-client-secret'
# The test stack is served over plain http.
SOCIAL_AUTH_REDIRECT_IS_HTTPS = False

# Geocoding (api/public/search/geoname) goes to the fake as well.
NOMINATIM_SEARCH_URL = f'{FAKE_OSM_URL}/nominatim/search'
# Duplicate detection (api.utils.validate_duplication) uses Overpass.
OVERPASS_API_URL = f'{FAKE_OSM_URL}/overpass/interpreter'

# ---------------------------------------------------------------- email ----
EMAIL_BACKEND = 'django.core.mail.backends.filebased.EmailBackend'
EMAIL_FILE_PATH = os.environ.get('E2E_MAIL_DIR', '/home/web/e2e-mail')

# --------------------------------------------------------------- celery ----
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_BROKER_URL = 'memory://'

# ---------------------------------------------------------------- cache ----
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
    }
}

# ------------------------------------------------------- third parties ----
# Empty keys disable captcha widgets / analytics where templates check them.
CAPTCHA_SITE_KEY = ''
CAPTCHA_SECRET_KEY = ''
TEST_USERS = []

# Keep logs quiet unless asked.
LOGGING['loggers']['django.db.backends']['level'] = 'WARNING'  # noqa: F405
