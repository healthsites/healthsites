"""Contract: /api/public/* (no API key needed except the list endpoint)."""
import pytest
from jsonschema import validate

from contract.schemas import (
    AUTOCOMPLETE, CLUSTER, FACILITY, GEONAME, STATISTIC_PUBLIC)

P = '^api/public/'
FAC_LIST = P + 'facilities/^'
FAC_DETAIL = P + 'facilities/^(?P<osm_type>\\w+)/(?P<osm_id>-?\\d+)'
FAC_AUTO = P + 'facilities/^autocomplete/'
FAC_UUID = P + 'facilities/by-uuid/(?P<uuid>[\\w\\-]+)'
FAC_CLUSTER = P + 'facilities/^cluster'
FAC_COUNT = P + 'facilities/^count'
FAC_STAT = P + 'facilities/^statistic'
SHP_DETAIL = P + 'facilities/^shapefile/(?P<country>.+)/detail'
SHP_DOWNLOAD = P + 'facilities/^shapefile/(?P<country>.+)/download'
COUNTRY_AUTO = P + 'countries/^autocomplete'
GEONAME_SEARCH = P + '^search/geoname'
CSV_PROGRESS = P + 'csv-import-progress/'
USER_CHANGESETS = P + 'user/(?P<username>.*)/^changesets'
USER_REVIEWS = P + 'user/(?P<username>.*)/^reviews'
USER_UPDATES = P + 'user/(?P<username>.*)/^updates'

UUID = '620bd2449d354c1e968b73d427b9edf2'


@pytest.mark.route(FAC_LIST)
def test_public_list_requires_key(http, snap):
    r = http.get('/api/public/facilities/?page=1')
    assert r.status_code == 403
    snap(r)


@pytest.mark.route(FAC_LIST)
def test_public_list_with_key_matches_v3(http, api_keys):
    a = http.get(f'/api/public/facilities/?page=4&api-key={api_keys["read"]}')
    b = http.get(f'/api/v3/facilities/?page=4&api-key={api_keys["read"]}')
    assert a.status_code == b.status_code == 200
    assert a.json() == b.json()


@pytest.mark.route(FAC_DETAIL)
@pytest.mark.parametrize('ref', ['node/9989554771', 'way/166815845', 'node/1'])
def test_public_detail(http, snap, ref):
    r = http.get(f'/api/public/facilities/{ref}')
    if r.status_code == 200:
        validate(r.json(), FACILITY)
    snap(r)


@pytest.mark.route(FAC_UUID)
@pytest.mark.parametrize('uuid', [UUID, 'does-not-exist'])
def test_public_by_uuid(http, snap, uuid):
    r = http.get(f'/api/public/facilities/by-uuid/{uuid}')
    if r.status_code == 200:
        validate(r.json(), FACILITY)
        assert r.json()['attributes']['uuid'] == uuid
    snap(r)


@pytest.mark.route(FAC_AUTO)
@pytest.mark.parametrize('q', ['hos', 'pharmacie', 'zzzz-no-match', ''])
def test_facility_autocomplete(http, snap, q):
    r = http.get(f'/api/public/facilities/autocomplete/?q={q}')
    if r.status_code == 200:
        validate(r.json(), AUTOCOMPLETE)
    snap(r)


@pytest.mark.route(FAC_CLUSTER)
@pytest.mark.parametrize('params', [
    'zoom=2&bbox=-180,-90,180,90&iconsize=48,46',
    'zoom=8&bbox=-17.6,14.5,-17.0,15.0&iconsize=48,46',
    'zoom=12&bbox=-17.5,14.65,-17.4,14.75&iconsize=48,46',
    'zoom=8&bbox=30,-5,40,5&iconsize=48,46',
    'zoom=8&bbox=bad&iconsize=48,46',
    '',
])
def test_cluster(http, snap, params):
    r = http.get(f'/api/public/facilities/cluster?{params}')
    if r.status_code != 200:
        return snap(r)
    clusters = r.json()
    validate(clusters, CLUSTER)
    # Clustering walks an unordered queryset, so cluster centres/membership
    # vary between fresh seeds. Pin only what is order-independent: every
    # facility in the bbox is accounted for exactly once, and the item shape.
    snap(r, body={
        'total': sum(c['count'] for c in clusters),
        'item_keys': sorted({k for c in clusters for k in c}),
    })


@pytest.mark.server_side_effects
@pytest.mark.seeded
@pytest.mark.route(FAC_COUNT)
@pytest.mark.parametrize('params,expected', [
    ('', 2062),
    ('country=Senegal', 1923),
    ('country=Kenya', 0),
    ('extent=-17.5,14.5,-17.0,15.0', 735),
])
def test_count(http, params, expected):
    r = http.get(f'/api/public/facilities/count?{params}')
    assert r.status_code == 200
    assert r.json() == expected


@pytest.mark.server_side_effects
@pytest.mark.route(FAC_COUNT)
def test_count_by_country_sums_to_total(http):
    total = http.get('/api/public/facilities/count').json()
    parts = sum(http.get(f'/api/public/facilities/count?country={c}').json()
                for c in ('Senegal', 'The Gambia'))
    # Facilities outside both polygons (e.g. on borders/sea) make up the rest.
    assert parts <= total


@pytest.mark.server_side_effects
@pytest.mark.route(FAC_STAT)
@pytest.mark.parametrize('params', ['', 'country=Senegal', 'country=The Gambia',
                                    'country=Kenya', 'extent=-17.5,14.5,-17.0,15.0'])
def test_statistic(http, snap, params):
    r = http.get(f'/api/public/facilities/statistic?{params}')
    assert r.status_code == 200
    validate(r.json(), STATISTIC_PUBLIC)
    snap(r)


@pytest.mark.server_side_effects
@pytest.mark.route(FAC_STAT)
def test_statistic_last_update_is_newest_first(http):
    stamps = [e['changeset_timestamp'] for e in
              http.get('/api/public/facilities/statistic').json()['last_update']]
    assert stamps == sorted(stamps, reverse=True)


@pytest.mark.server_side_effects
@pytest.mark.route(FAC_STAT)
def test_statistic_world_known_bug(http):
    """KNOWN BUG (baseline): country=World -> 400.

    Which error text you get depends on the statistic cache, which the server
    fills in the background (cache/statistic/world): with it, the country
    lookup is skipped and the missing polygon fails; without it, the lookup
    fails. Both are the same bug, so accept either."""
    r = http.get('/api/public/facilities/statistic?country=World')
    assert r.status_code == 400
    assert r.text in ("'NoneType' object has no attribute 'polygon_geometry'",
                      'World is not found or not a country.'), r.text


@pytest.mark.server_side_effects
@pytest.mark.route(SHP_DETAIL)
@pytest.mark.parametrize('country', ['Senegal', 'World'])
def test_shapefile_detail(http, snap, country):
    # The detail only exists once a download has generated the zip (celery
    # runs eagerly on the e2e stack), so generate it first: order-independent.
    http.get(f'/api/public/facilities/shapefile/{country}/download')
    snap(http.get(f'/api/public/facilities/shapefile/{country}/detail'))


@pytest.mark.route(SHP_DETAIL)
def test_shapefile_detail_unknown_country(http):
    assert http.get('/api/public/facilities/shapefile/Atlantis/detail').status_code == 404


@pytest.mark.server_side_effects
@pytest.mark.route(SHP_DOWNLOAD)
@pytest.mark.parametrize('country', ['Senegal', 'World'])
def test_shapefile_download(http, snap, country):
    snap(http.get(f'/api/public/facilities/shapefile/{country}/download'))


@pytest.mark.route(COUNTRY_AUTO)
@pytest.mark.parametrize('q', ['ken', 'sen', 'gam', 'xyz', ''])
def test_country_autocomplete(http, snap, q):
    r = http.get(f'/api/public/countries/autocomplete?q={q}')
    if r.status_code == 200:
        validate(r.json(), AUTOCOMPLETE)
    snap(r)


@pytest.mark.route(GEONAME_SEARCH)
@pytest.mark.parametrize('q', ['dakar', 'banjul', 'nowhere-at-all'])
def test_geoname_search(http, snap, read_only, q):
    if read_only:
        pytest.skip('calls the real Nominatim when not on the e2e stack')
    r = http.get(f'/api/public/search/geoname?q={q}')
    if r.status_code == 200:
        validate(r.json(), GEONAME)
    snap(r)


@pytest.mark.route(CSV_PROGRESS)
@pytest.mark.parametrize('params', ['', 'username=e2e_user', 'username=nobody'])
def test_csv_import_progress(http, snap, params):
    snap(http.get(f'/api/public/csv-import-progress/?{params}'))


@pytest.mark.route(USER_CHANGESETS)
@pytest.mark.route(USER_REVIEWS)
@pytest.mark.route(USER_UPDATES)
@pytest.mark.parametrize('kind', ['changesets', 'reviews', 'updates'])
@pytest.mark.parametrize('username', ['e2e_user', 'nobody-here'])
def test_user_lists(http, snap, kind, username):
    snap(http.get(f'/api/public/user/{username}/{kind}'))
