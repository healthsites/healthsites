"""Shared fixtures for the black-box suites (contract / e2e / visual / meta).

Targets
-------
* Default: the ISOLATED test stack (tests/stack/compose.sh up -d) on
  http://localhost:2100 with the fake OSM on http://localhost:2199.
* Any other BASE_URL (e.g. the dev instance http://localhost:2000) runs in
  READ-ONLY mode:
    - the HTTP client refuses every non GET/HEAD/OPTIONS request,
    - the browser aborts every non-GET request to the app,
    - tests marked `mutating` are skipped,
  so the dev instance is never written to.
"""
import json
import os
import pathlib
from urllib.parse import urlparse

import pytest
import requests

HERE = pathlib.Path(__file__).parent
ACTORS = json.loads((HERE / 'fixtures' / 'actors.json').read_text())

BASE_URL = os.environ.get('BASE_URL', 'http://localhost:2100').rstrip('/')
FAKE_OSM_URL = os.environ.get('FAKE_OSM_URL', 'http://localhost:2199').rstrip('/')
E2E_STACK_URL = 'http://localhost:2100'

SAFE_METHODS = {'GET', 'HEAD', 'OPTIONS'}


def _fake_osm_up():
    try:
        return requests.get(f'{FAKE_OSM_URL}/__health', timeout=2).ok
    except requests.RequestException:
        return False


# Read-only unless we are *positively* pointed at the isolated stack.
IS_E2E_STACK = BASE_URL == os.environ.get('E2E_STACK_URL', E2E_STACK_URL) and _fake_osm_up()
READ_ONLY = not IS_E2E_STACK


class ReadOnlyViolation(AssertionError):
    pass


class AppSession(requests.Session):
    """requests.Session bound to BASE_URL that enforces read-only mode."""

    def __init__(self, read_only):
        super().__init__()
        self.read_only = read_only
        self.headers['User-Agent'] = 'healthsites-e2e-tests'

    def request(self, method, url, *args, **kwargs):
        if url.startswith('/'):
            url = BASE_URL + url
        if self.read_only and method.upper() not in SAFE_METHODS:
            raise ReadOnlyViolation(
                f'Refusing {method} {url}: target {BASE_URL} is read-only '
                '(only the isolated e2e stack may be written to)')
        kwargs.setdefault('timeout', 60)
        return super().request(method, url, *args, **kwargs)

    # requests.Session.get/options force allow_redirects=True; for a contract
    # suite redirects must be observed, not followed, unless asked for.
    def get(self, url, **kwargs):
        kwargs.setdefault('allow_redirects', False)
        return self.request('GET', url, **kwargs)

    def options(self, url, **kwargs):
        kwargs.setdefault('allow_redirects', False)
        return self.request('OPTIONS', url, **kwargs)


# ------------------------------------------------------------------ hooks --
def pytest_sessionstart(session):
    """On the e2e stack, refuse to run against an unseeded database: the
    seeded actors (and their API keys) must exist, or every test would fail
    with a misleading 403."""
    if not IS_E2E_STACK:
        return
    key = json.loads((HERE / 'fixtures' / 'actors.json').read_text())['api_keys']['read']['key']
    try:
        r = requests.get(f'{BASE_URL}/api/v3/facilities/?page=1&api-key={key}', timeout=30)
    except requests.RequestException as exc:
        pytest.exit(f'e2e stack not reachable at {BASE_URL}: {exc}. Run: tests/run.sh up', 3)
    if r.status_code != 200:
        pytest.exit(f'e2e stack is not seeded (read key -> HTTP {r.status_code}). '
                    'Run: tests/run.sh seed', 3)


def pytest_addoption(parser):
    parser.addoption('--run-sandbox', action='store_true',
                     help='run tests that hit the real OSM dev sandbox')


def pytest_report_header(config):
    mode = 'isolated e2e stack (read/write)' if IS_E2E_STACK else 'READ-ONLY'
    return f'target: {BASE_URL}  mode: {mode}'


def pytest_collection_modifyitems(config, items):
    skip_mut = pytest.mark.skip(reason=f'mutating test; {BASE_URL} is read-only')
    skip_sbx = pytest.mark.skip(reason='needs --run-sandbox')
    skip_seed = pytest.mark.skip(reason=f'asserts seed data; {BASE_URL} is not the e2e stack')
    skip_fx = pytest.mark.skip(reason=f'GET with server-side effects; {BASE_URL} is read-only')
    skip_browser = pytest.mark.skip(reason=f'browser suites run on the e2e stack only, not {BASE_URL}')
    for item in items:
        if READ_ONLY and 'mutating' in item.keywords:
            item.add_marker(skip_mut)
        if READ_ONLY and 'seeded' in item.keywords:
            item.add_marker(skip_seed)
        if READ_ONLY and 'server_side_effects' in item.keywords:
            item.add_marker(skip_fx)
        # Browser suites load pages whose JS triggers cache-refresh tasks
        # (count/statistic), so they only ever run on the isolated stack.
        if READ_ONLY and item.nodeid.split('/')[0] in ('e2e', 'visual'):
            item.add_marker(skip_browser)
        if 'sandbox' in item.keywords and not config.getoption('--run-sandbox'):
            item.add_marker(skip_sbx)


# --------------------------------------------------------------- fixtures --
@pytest.fixture(scope='session')
def base_url():
    # Also consumed by pytest-playwright for page.goto('/...').
    return BASE_URL


@pytest.fixture(scope='session')
def read_only():
    return READ_ONLY


@pytest.fixture(scope='session')
def actors():
    return ACTORS


@pytest.fixture
def http():
    """Anonymous HTTP client against the app (read-only enforced off-stack)."""
    with AppSession(READ_ONLY) as s:
        yield s


@pytest.fixture(scope='session')
def api_keys():
    """Deterministic API keys; only valid on the isolated stack."""
    if READ_ONLY:
        key = os.environ.get('DEV_READ_API_KEY')
        if not key:
            pytest.skip('API-key tests need the e2e stack (or DEV_READ_API_KEY for read-only runs)')
        return {'read': key}
    return {name: spec['key'] for name, spec in ACTORS['api_keys'].items()}


@pytest.fixture
def fake_osm():
    """Control handle for the fake OSM API (only on the e2e stack)."""
    if not IS_E2E_STACK:
        pytest.skip('fake OSM only available on the e2e stack')

    class FakeOSM:
        url = FAKE_OSM_URL

        def reset(self):
            requests.post(f'{FAKE_OSM_URL}/__reset', timeout=5).raise_for_status()

        def requests(self, method=None, path_prefix=None):
            data = requests.get(f'{FAKE_OSM_URL}/__requests', timeout=5).json()
            return [r for r in data
                    if (method is None or r['method'] == method)
                    and (path_prefix is None or r['path'].startswith(path_prefix))]

    f = FakeOSM()
    f.reset()
    _clear_pending_state()
    return f


def _clear_pending_state():
    """Drop pending updates/reviews left by earlier writes (e2e stack only).

    Each write records a pending row per OSM element until docker-osm syncs
    it back; a second write to the same element is then refused. The stack
    has no sync, so tests clear them. Runs through the guarded wrapper, which
    can only ever reach the isolated `healthsites_test` project.
    """
    import subprocess
    code = ('from localities_osm_extension.models.pending_state import '
            'PendingUpdate, PendingReview;'
            'PendingUpdate.objects.all().delete();PendingReview.objects.all().delete()')
    subprocess.run([str(HERE / 'stack' / 'compose.sh'), 'exec', '-T', 'e2e-app',
                    'python', 'manage.py', 'shell', '-c', code],
                   check=True, capture_output=True, timeout=120)


def login_session(role):
    """Return an AppSession logged in through Django's admin login form."""
    if READ_ONLY:
        pytest.skip('login sessions only on the e2e stack')
    spec = ACTORS['users'][role]
    s = AppSession(read_only=False)
    s.get('/admin/login/')
    token = s.cookies.get('csrftoken')
    r = s.post('/admin/login/?next=/admin/', data={
        'username': spec['username'], 'password': spec['password'],
        'csrfmiddlewaretoken': token, 'next': '/admin/'},
        headers={'Referer': BASE_URL + '/admin/login/'})
    assert r.status_code in (200, 302), r.text[:500]
    assert 'sessionid' in s.cookies, f'login failed for {role}'
    return s


@pytest.fixture
def staff_http():
    with login_session('staff') as s:
        yield s


@pytest.fixture
def admin_http():
    with login_session('admin') as s:
        yield s


@pytest.fixture
def user_http():
    with login_session('user') as s:
        yield s


# ------------------------------------------------------------- playwright --
BLOCKED_EXTERNAL = (
    'googletagmanager.com', 'google-analytics.com', 'googleapis.com',
    'gstatic.com', 'tile.openstreetmap.org', 'tiles.', 'mapbox',
    'cloudflare', 'facebook', 'twitter', 'recaptcha',
)

NOMINATIM_REVERSE = json.dumps({
    'display_name': 'Avenue Test, Dakar, Senegal',
    'address': {'road': 'Avenue Test', 'city': 'Dakar', 'postcode': '10000',
                'country': 'Senegal', 'country_code': 'sn'},
})

# 1x1 transparent PNG so map tiles render deterministically offline.
BLANK_PNG = bytes.fromhex(
    '89504e470d0a1a0a0000000d4948445200000001000000010806000000'
    '1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082')


@pytest.fixture
def browser_context_args(browser_context_args):
    return {**browser_context_args, 'base_url': BASE_URL,
            'viewport': {'width': 1366, 'height': 900},
            'locale': 'en-US', 'timezone_id': 'UTC'}


@pytest.fixture
def context(context):
    app_origin = '{0.scheme}://{0.netloc}'.format(urlparse(BASE_URL))

    def guard(route):
        req = route.request
        url = req.url
        if url.startswith(app_origin):
            if READ_ONLY and req.method.upper() not in SAFE_METHODS:
                context._ro_violations.append(f'{req.method} {url}')
                return route.abort()
            return route.continue_()
        if url.startswith(FAKE_OSM_URL):
            return route.continue_()
        if 'nominatim.openstreetmap.org/reverse' in url:
            # The add/edit form reverse-geocodes from the browser.
            return route.fulfill(status=200, content_type='application/json',
                                 body=NOMINATIM_REVERSE)
        if any(h in url for h in BLOCKED_EXTERNAL) or url.startswith('http'):
            if req.resource_type == 'image':
                return route.fulfill(status=200, content_type='image/png', body=BLANK_PNG)
            return route.fulfill(status=204, body='')
        return route.continue_()

    context._ro_violations = []
    context.route('**/*', guard)
    # Pre-accept the cookie bar: its "I Understand" link reloads the page,
    # which would race with every journey. test_cookie_bar covers the bar.
    context.add_cookies([{'name': 'cb-enabled', 'value': 'accepted',
                          'url': app_origin}])
    yield context
    assert not context._ro_violations, (
        f'browser attempted writes against read-only target: {context._ro_violations}')


@pytest.fixture
def page(page):
    """Page that fails the test on uncaught JS errors."""
    errors = []
    page.on('pageerror', lambda exc: errors.append(str(exc)))
    page.js_errors = errors
    yield page
    ignored = [e for e in errors if not any(s in e for s in getattr(page, 'ignore_js_errors', ()))]
    assert not ignored, f'uncaught JS errors: {ignored}'


def browser_login(page, role):
    """Log a Playwright page in via the admin login form (e2e stack only)."""
    if READ_ONLY:
        pytest.skip('browser login only on the e2e stack')
    spec = ACTORS['users'][role]
    page.goto('/admin/login/?next=/')
    page.fill('input[name=username]', spec['username'])
    page.fill('input[name=password]', spec['password'])
    page.click('input[type=submit]')
    page.wait_for_load_state('networkidle')
