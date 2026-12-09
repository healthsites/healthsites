"""Contract: write paths of the API (create / update facility) against the
fake OSM. Asserts both the HTTP response and the exact OSM traffic produced."""
import pytest

pytestmark = pytest.mark.mutating

LIST = '^api/v3/facilities/^'
DETAIL = '^api/v3/facilities/^(?P<osm_type>\\w+)/(?P<osm_id>-?\\d+)'
PUB_LIST = '^api/public/facilities/^'
PUB_DETAIL = '^api/public/facilities/^(?P<osm_type>\\w+)/(?P<osm_id>-?\\d+)'
PUB_UUID = '^api/public/facilities/by-uuid/(?P<uuid>[\\w\\-]+)'

CLINIC = {'amenity': 'clinic', 'healthcare': 'clinic', 'operator': 'E2E', 'source': 'e2e'}


def _create(http, key, name, lat=14.70, lon=-17.45, **extra):
    body = {'lat': lat, 'lon': lon, 'tag': {**CLINIC, 'name': name},
            'comment': 'e2e api create', 'source': 'e2e', **extra}
    return http.post(f'/api/v3/facilities/?api-key={key}', json=body)


@pytest.mark.route(LIST)
def test_create_facility_pushes_node(http, api_keys, fake_osm):
    r = _create(http, api_keys['write'], 'E2E API Clinic', hashtags='#e2e #api')
    assert r.status_code == 200, r.text
    body = r.json()
    assert body['changeset'] >= 900001 and body['version'] == 1
    assert body['tag'] == {**CLINIC, 'name': 'E2E API Clinic'}

    overpass = fake_osm.requests('POST', '/overpass/interpreter')
    assert len(overpass) == 1 and 'E2E API Clinic' in overpass[0]['parsed']['query']

    cs = fake_osm.requests('PUT', '/api/0.6/changeset/create')
    assert cs[0]['parsed']['changeset_tags'] == {
        'comment': 'e2e api create', 'source': 'e2e', 'hashtags': '#e2e;#api',
        'created_by': cs[0]['parsed']['changeset_tags']['created_by']}
    node = fake_osm.requests('PUT', '/api/0.6/node/create')[0]['parsed']
    assert node['tags'] == {**CLINIC, 'name': 'E2E API Clinic'}
    assert (node['lat'], node['lon']) == ('14.7', '-17.45')
    assert fake_osm.requests('PUT', '/api/0.6/changeset/')[-1]['path'].endswith('/close')


@pytest.mark.route(LIST)
def test_create_detects_duplicates(http, api_keys, fake_osm):
    r = _create(http, api_keys['write'], 'E2E DUPLICATE Clinic')
    assert r.status_code == 400
    assert 'Duplication detected' in r.json()['error']
    assert not fake_osm.requests('PUT', '/api/0.6/node/create')


@pytest.mark.route(LIST)
def test_create_duplicate_check_can_be_disabled(http, api_keys, fake_osm):
    body = {'lat': 14.7, 'lon': -17.45, 'tag': {**CLINIC, 'name': 'E2E DUPLICATE Forced'},
            'comment': 'e2e api create', 'source': 'e2e'}
    r = http.post(f'/api/v3/facilities/?duplication-check=false&api-key={api_keys["write"]}', json=body)
    assert r.status_code == 200, r.text
    assert not fake_osm.requests('POST', '/overpass/interpreter')


@pytest.mark.route(LIST)
@pytest.mark.parametrize('tag,error', [
    ({'amenity': 'clinic', 'name': 'x'}, '`healthcare` tag is missing'),
    ({'healthcare': 'clinic', 'amenity': 'clinic'}, '`name` tag is missing'),
    ({'healthcare': 'pharmacy', 'amenity': 'pharmacy', 'name': 'x'}, '`dispensing` tag is missing'),
])
def test_create_validation_errors(http, api_keys, fake_osm, tag, error):
    r = http.post(f'/api/v3/facilities/?api-key={api_keys["write"]}',
                  json={'lat': 14.7, 'lon': -17.45, 'tag': tag, 'comment': 'c', 'source': 's'})
    assert r.status_code == 400
    assert error in r.json()['error'], r.text
    assert not fake_osm.requests('PUT')


@pytest.mark.route(LIST)
def test_create_requires_lat_lon(http, api_keys, fake_osm):
    r = http.post(f'/api/v3/facilities/?api-key={api_keys["write"]}',
                  json={'tag': {**CLINIC, 'name': 'No Location'}, 'comment': 'c', 'source': 's'})
    assert r.status_code == 400
    assert not fake_osm.requests('PUT')


@pytest.mark.route(DETAIL)
def test_update_facility_pushes_new_version(http, api_keys, fake_osm):
    body = {'lat': 14.79, 'lon': -16.92,
            'tag': {'amenity': 'clinic', 'healthcare': 'clinic', 'name': 'Clinique La Conception API'},
            'comment': 'e2e api update', 'source': 'e2e'}
    r = http.post(f'/api/v3/facilities/node/4502739890?api-key={api_keys["write"]}', json=body)
    assert r.status_code == 200, r.text
    assert fake_osm.requests('GET', '/api/0.6/node/4502739890')
    put = fake_osm.requests('PUT', '/api/0.6/node/4502739890')
    assert len(put) == 1
    assert put[0]['parsed']['tags']['name'] == 'Clinique La Conception API'


@pytest.mark.route(DETAIL)
def test_update_unsupported_type(http, api_keys, fake_osm):
    r = http.post(f'/api/v3/facilities/relation/1?api-key={api_keys["write"]}',
                  json={'tag': {}, 'comment': 'c', 'source': 's'})
    assert r.status_code in (400, 404)
    assert not fake_osm.requests('PUT')


@pytest.mark.route(PUB_DETAIL)
def test_public_update_requires_login(http, fake_osm):
    r = http.post('/api/public/facilities/node/4502739890', json={'tag': {}})
    assert r.status_code == 403
    assert not fake_osm.requests('PUT')


@pytest.mark.route(PUB_LIST)
def test_public_create_requires_auth(http, fake_osm):
    r = http.post('/api/public/facilities/', json={'tag': {}})
    assert r.status_code == 403
    assert not fake_osm.requests('PUT')


@pytest.mark.route(PUB_UUID)
def test_public_update_by_uuid_requires_login(http, fake_osm):
    r = http.post('/api/public/facilities/by-uuid/620bd2449d354c1e968b73d427b9edf2', json={'tag': {}})
    assert r.status_code == 403
    assert not fake_osm.requests('PUT')
