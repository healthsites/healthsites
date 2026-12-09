"""Contract: legacy API (v1/v2), docs/schema, /api/v3/user, enrollment, media."""
import base64
import json
import re

import pytest

V1 = '^api/v1/'
V2 = '^api/v2/'
DOCS = '^api/^^docs/'
DOCS_JS = '^api/^^docs/schema.js'
SCHEMA = '^api/^^schema/'
V3_USER = '^api/v3/user/'
ENROLL_FORM = '^enrollment/form'
ENROLL_NOTIFY = '^enrollment/(?P<pk>\\d+)/notification'
MEDIA = '^media/(?P<path>.*)$'


@pytest.mark.route(V1)
@pytest.mark.route(V2)
@pytest.mark.parametrize('version', ['v1', 'v2'])
def test_legacy_api_deprecated(http, base_url, version):
    r = http.get(f'/api/{version}/')
    assert r.status_code == 200
    msg = r.json()
    assert msg.startswith('This API is deprecated, please upgrade your application to use v3')
    assert msg.endswith('/enrollment/form')


@pytest.mark.route(SCHEMA)
def test_schema_document(http, snap):
    r = http.get('/api/schema/')
    assert r.status_code == 200
    body = r.json()
    assert body['_meta']['title'] == 'Healthsites API Version 2 Schema'
    body['_meta'].pop('url', None)  # host-dependent
    snap(r, body=body)


@pytest.mark.route(DOCS)
def test_docs_page(http):
    r = http.get('/api/docs/')
    assert r.status_code == 200
    assert 'text/html' in r.headers['Content-Type']
    assert 'schema.js' in r.text


@pytest.mark.route(DOCS_JS)
def test_docs_schema_js_embeds_the_schema(http, snapshot_json):
    r = http.get('/api/docs/schema.js')
    assert r.status_code == 200
    m = re.search(r"window\.atob\('([^']+)'\)", r.text)
    assert m, 'schema.js no longer embeds a base64 CoreJSON document'
    doc = json.loads(base64.b64decode(m.group(1)))
    doc.get('_meta', {}).pop('url', None)
    # Endpoint/section names are the public API surface of the docs.
    assert sorted(k for k in doc if not k.startswith('_')) == snapshot_json


@pytest.mark.route(V3_USER)
def test_v3_user_requires_key(http):
    r = http.get('/api/v3/user/')
    assert r.status_code == 403


USER_KEYS = ['email', 'first_name', 'is_active', 'is_default_provider', 'is_staff',
             'is_superuser', 'last_login', 'last_name', 'username']


@pytest.mark.seeded
@pytest.mark.route(V3_USER)
@pytest.mark.parametrize('key,username,osm_linked', [
    ('read', 'e2e_user', False),        # no social account
    ('write', 'e2e_osm_user', True),    # linked to the default OSM provider
])
def test_v3_user_with_key(http, api_keys, key, username, osm_linked):
    r = http.get(f'/api/v3/user/?api-key={api_keys[key]}')
    assert r.status_code == 200, r.text[:300]
    body = r.json()
    assert sorted(k for k in body if k != 'date_joined') == USER_KEYS
    assert body['username'] == username
    assert body['is_default_provider'] is osm_linked
    assert 'password' not in body and 'id' not in body


@pytest.mark.route(ENROLL_FORM)
def test_enrollment_form_requires_login(http):
    r = http.get('/enrollment/form')
    assert r.status_code == 302
    assert r.headers['Location'].startswith('/login?next=/enrollment/form') or \
        '/login?next=/enrollment/form' in r.headers['Location']


@pytest.mark.route(ENROLL_NOTIFY)
@pytest.mark.parametrize('pk', [1, 999999])
def test_enrollment_notification_anonymous(http, pk):
    r = http.get(f'/enrollment/{pk}/notification')
    assert r.status_code in (302, 403, 404)


@pytest.mark.route(MEDIA)
def test_media_missing_file_404(http):
    assert http.get('/media/does-not-exist.png').status_code == 404
