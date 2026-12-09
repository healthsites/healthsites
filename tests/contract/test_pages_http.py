"""HTTP-level contract of every HTML route: status, redirects, key content.

Browser behaviour lives in tests/e2e; this layer is fast and pins the routing,
auth gates and redirect targets that an upgrade (Django, social-auth) can
silently change.
"""
import pytest

PAGES = [
    pytest.param('/', 200, 'Healthsites',
                 marks=pytest.mark.route('^$')),
    pytest.param('/map', 200, 'Healthsites',
                 marks=pytest.mark.route('^map$')),
    pytest.param('/about', 200, 'modal-header',
                 marks=pytest.mark.route('^about$')),
    pytest.param('/help', 200, 'modal-header',
                 marks=pytest.mark.route('^help$')),
    pytest.param('/donate', 200, 'Healthsites',
                 marks=pytest.mark.route('^donate$')),
    pytest.param('/attributions', 200, 'Healthsites',
                 marks=pytest.mark.route('^attributions$')),
    pytest.param('/how-to-gather', 200, 'Healthsites',
                 marks=pytest.mark.route('^how-to-gather$')),
    pytest.param('/contact', 200, '<form',
                 marks=pytest.mark.route('^contact$')),
    pytest.param('/signin/', 200, 'Healthsites',
                 marks=pytest.mark.route('^signin/$')),
    pytest.param('/profile/e2e_user/', 200, 'Healthsites',
                 marks=pytest.mark.route('^profile/(?P<username>.*)/$')),
]

LOGIN_GATED = [
    pytest.param('/profile/', marks=pytest.mark.route('^profile/$')),
    pytest.param('/upload-form', marks=pytest.mark.route('^upload-form$')),
    pytest.param('/enrollment/form', marks=pytest.mark.route('^enrollment/form')),
    pytest.param('/disconnect/openstreetmap-oauth2/',
                 marks=pytest.mark.route('disconnect/<str:backend>/')),
]


@pytest.mark.parametrize('path,status,needle', PAGES)
def test_page_renders(http, path, status, needle):
    r = http.get(path)
    assert r.status_code == status
    assert 'text/html' in r.headers['Content-Type']
    assert needle in r.text


@pytest.mark.parametrize('path', LOGIN_GATED)
def test_login_required_redirects(http, path):
    r = http.get(path)
    assert r.status_code == 302
    # Characterisation: LOGIN_URL is '/login' (which itself does not exist).
    assert r.headers['Location'].split('?')[0].endswith('/login')
    assert 'next=' in r.headers['Location']


@pytest.mark.route('disconnect/<str:backend>/<int:association_id>/')
def test_disconnect_individual_requires_login(http):
    r = http.get('/disconnect/openstreetmap-oauth2/1/')
    assert r.status_code == 302
    assert '/login' in r.headers['Location']


@pytest.mark.route('^logout/$')
def test_logout_redirects_home(http):
    r = http.get('/logout/')
    assert r.status_code == 302
    assert r.headers['Location'] in ('/', 'http://localhost:2100/') or \
        r.headers['Location'].endswith('/')


@pytest.mark.route('^profile-update/$')
def test_profile_update_rejects_get(http):
    r = http.get('/profile-update/')
    assert r.status_code == 405


@pytest.mark.route('login/<str:backend>/')
def test_social_login_redirects_to_osm(http, read_only):
    r = http.get('/login/openstreetmap-oauth2/')
    assert r.status_code == 302
    loc = r.headers['Location']
    assert '/oauth2/authorize?' in loc
    assert 'response_type=code' in loc
    assert 'redirect_uri=' in loc and 'complete%2Fopenstreetmap-oauth2' in loc
    if not read_only:
        assert loc.startswith('http://localhost:2199/oauth2/authorize')


@pytest.mark.route('login/<str:backend>/')
def test_social_login_unknown_backend(http):
    assert http.get('/login/not-a-backend/').status_code == 404


@pytest.mark.route('complete/<str:backend>/')
def test_social_complete_without_state(http):
    """Characterisation: hitting the OAuth callback directly is a 500 today."""
    r = http.get('/complete/openstreetmap-oauth2/')
    assert r.status_code in (400, 500)


@pytest.mark.route('^campaign/(?P<url>.*/)$')
def test_unknown_campaign_404(http):
    assert http.get('/campaign/does-not-exist/').status_code == 404


def test_unknown_url_404(http):
    assert http.get('/this/does/not/exist/').status_code == 404
