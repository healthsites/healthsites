"""Contract: /api/v3/facilities (list, detail, statistic) and /api/v3/shapefile."""
import pytest
from jsonschema import validate

from contract.schemas import FACILITY, FACILITY_LIST, GEOJSON_FC, STATISTIC_V3

LIST = '^api/v3/facilities/^'
DETAIL = '^api/v3/facilities/^(?P<osm_type>\\w+)/(?P<osm_id>-?\\d+)'
STAT = '^api/v3/facilities/^statistic/'
SHP = '^api/v3/shapefile/^(?P<country>.+)'

NODE = 'node/9989554771'
WAY = 'way/316471185'
SEED_TOTAL = 2062
PAGE_SIZE = 100


# ----------------------------------------------------------------- auth --
@pytest.mark.route(LIST)
@pytest.mark.route(DETAIL)
@pytest.mark.route(STAT)
@pytest.mark.server_side_effects
@pytest.mark.route(SHP)
@pytest.mark.parametrize('path', [
    '/api/v3/facilities/?page=1',
    f'/api/v3/facilities/{NODE}',
    '/api/v3/facilities/statistic/?country=Senegal',
    '/api/v3/shapefile/Senegal',
])
def test_api_key_required(http, path):
    r = http.get(path)
    assert r.status_code == 403
    assert r.json() == {'detail': 'API key is needed'}


@pytest.mark.route(LIST)
def test_invalid_key_rejected(http):
    r = http.get('/api/v3/facilities/?page=1&api-key=not-a-real-key')
    assert r.status_code == 403
    assert r.json()['detail'].startswith('API key invalid.')


@pytest.mark.route(LIST)
def test_inactive_key_rejected(http, api_keys):
    if 'inactive' not in api_keys:
        pytest.skip('needs e2e stack actors')
    r = http.get(f'/api/v3/facilities/?page=1&api-key={api_keys["inactive"]}')
    assert r.status_code == 403
    assert r.json() == {'detail': 'This API key is not active. '
                                  'Please wait for it to be approved by the admins.'}


@pytest.mark.mutating  # consumes the daily quota of the limited key
@pytest.mark.route(LIST)
def test_daily_limit_enforced(http, api_keys):
    key = api_keys['limited']  # max_request_per_day = 2
    codes = [http.get(f'/api/v3/facilities/?page=1&api-key={key}').status_code,
             http.get(f'/api/v3/facilities/?page=1&api-key={key}').status_code,
             http.get(f'/api/v3/facilities/?page=1&api-key={key}').status_code,
             http.get(f'/api/v3/facilities/?page=1&api-key={key}').status_code]
    assert 403 in codes, codes
    r = http.get(f'/api/v3/facilities/?page=1&api-key={key}')
    assert r.status_code == 403
    assert 'The number of today API requests is too high' in r.json()['detail']


@pytest.mark.route(LIST)
def test_read_key_cannot_post(http, api_keys, read_only):
    if read_only:
        pytest.skip('POST not allowed against read-only target')
    r = http.post(f'/api/v3/facilities/?api-key={api_keys["read"]}', json={})
    assert r.status_code == 403
    assert 'does not include access permissions to post data' in r.json()['detail']


# ----------------------------------------------------------------- list --
@pytest.mark.route(LIST)
def test_list_page1_snapshot(http, api_keys, snap):
    r = http.get(f'/api/v3/facilities/?page=1&api-key={api_keys["read"]}')
    assert r.status_code == 200
    data = r.json()
    validate(data, FACILITY_LIST)
    assert len(data) == PAGE_SIZE
    snap(r)


@pytest.mark.seeded
@pytest.mark.route(LIST)
def test_list_pagination_covers_all_facilities(http, api_keys):
    seen = set()
    page = 1
    while True:
        r = http.get(f'/api/v3/facilities/?page={page}&api-key={api_keys["read"]}')
        assert r.status_code == 200
        batch = r.json()
        if not batch:
            break
        assert len(batch) <= PAGE_SIZE
        seen.update(f'{f["osm_type"]}/{f["osm_id"]}' for f in batch)
        page += 1
    assert len(seen) == SEED_TOTAL
    assert page - 1 == -(-SEED_TOTAL // PAGE_SIZE)


@pytest.mark.route(LIST)
def test_list_without_page_defaults_to_first_page(http, api_keys):
    a = http.get(f'/api/v3/facilities/?api-key={api_keys["read"]}').json()
    b = http.get(f'/api/v3/facilities/?page=1&api-key={api_keys["read"]}').json()
    assert a == b


@pytest.mark.route(LIST)
@pytest.mark.parametrize('query,status,body', [
    ('page=0', 400, 'page less than 1'),
    ('page=x', 400, 'page is not a number'),
    ('page=1&output=bad', 400, 'bad is not recognized'),
    ('page=999', 200, '[]'),
])
def test_list_parameter_errors(http, api_keys, query, status, body):
    r = http.get(f'/api/v3/facilities/?{query}&api-key={api_keys["read"]}')
    assert r.status_code == status
    assert r.text == body


@pytest.mark.route(LIST)
def test_list_geojson(http, api_keys, snap):
    r = http.get(f'/api/v3/facilities/?page=2&output=geojson&api-key={api_keys["read"]}')
    assert r.status_code == 200
    validate(r.json(), GEOJSON_FC)
    snap(r)


@pytest.mark.route(LIST)
def test_list_xml(http, api_keys, snap):
    # Characterisation: XML is returned as a JSON-encoded string.
    r = http.get(f'/api/v3/facilities/?page=3&output=xml&api-key={api_keys["read"]}')
    assert r.status_code == 200
    assert r.json().startswith('<?xml')
    snap(r)


@pytest.mark.route(LIST)
@pytest.mark.parametrize('params', [
    'country=Senegal', 'country=The Gambia', 'country=Kenya', 'country=World',
    'extent=-17.5,14.5,-17.0,15.0', 'flat=true', 'tag-format=hxl',
    'from=1609459200', 'to=1609459200', 'from=1609459200&to=1640995200',
])
def test_list_filters_snapshot(http, api_keys, snap, params):
    r = http.get(f'/api/v3/facilities/?page=1&{params}&api-key={api_keys["read"]}')
    snap(r)


@pytest.mark.route(LIST)
def test_list_bad_extent(http, api_keys, snap):
    r = http.get(f'/api/v3/facilities/?page=1&extent=abc&api-key={api_keys["read"]}')
    assert r.status_code == 400
    snap(r)


# --------------------------------------------------------------- detail --
@pytest.mark.route(DETAIL)
@pytest.mark.parametrize('ref', [NODE, WAY])
def test_detail_snapshot(http, api_keys, snap, ref):
    r = http.get(f'/api/v3/facilities/{ref}?api-key={api_keys["read"]}')
    assert r.status_code == 200
    validate(r.json(), FACILITY)
    snap(r)


@pytest.mark.route(DETAIL)
@pytest.mark.parametrize('output', ['geojson', 'xml'])
def test_detail_formats(http, api_keys, snap, output):
    snap(http.get(f'/api/v3/facilities/{NODE}?output={output}&api-key={api_keys["read"]}'))


@pytest.mark.route(DETAIL)
@pytest.mark.parametrize('ref', ['node/1', 'relation/1', 'foo/1'])
def test_detail_not_found(http, api_keys, snap, ref):
    snap(http.get(f'/api/v3/facilities/{ref}?api-key={api_keys["read"]}'))


# ------------------------------------------------------------ statistic --
@pytest.mark.server_side_effects
@pytest.mark.route(STAT)
@pytest.mark.parametrize('country', ['Senegal', 'The Gambia', 'Kenya'])
def test_statistic_snapshot(http, api_keys, snap, country):
    r = http.get(f'/api/v3/facilities/statistic/?country={country}&api-key={api_keys["read"]}')
    assert r.status_code == 200
    validate(r.json(), STATISTIC_V3)
    snap(r)


@pytest.mark.server_side_effects
@pytest.mark.route(STAT)
def test_statistic_world_known_bug(http, api_keys, snap):
    """KNOWN BUG (baseline): country=World -> 400 'NoneType ... polygon_geometry'."""
    snap(http.get(f'/api/v3/facilities/statistic/?country=World&api-key={api_keys["read"]}'))


# ------------------------------------------------------------ shapefile --
@pytest.mark.route(SHP)
@pytest.mark.parametrize('country', ['Senegal', 'Kenya', 'Atlantis'])
def test_shapefile_download(http, api_keys, snap, country):
    snap(http.get(f'/api/v3/shapefile/{country}?api-key={api_keys["read"]}'))
