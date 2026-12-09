"""Map journeys: clusters, totals, zoom, facility search, country search,
facility detail via deep link."""
import re

from playwright.sync_api import expect

SEED_TOTAL = 2062


def test_map_shows_world_cluster_and_total(map_page):
    expect(map_page.map()).to_be_visible()
    expect(map_page.listed_total()).to_have_text(re.compile(rf'{SEED_TOTAL}\s+healthsites listed'))
    counts = map_page.cluster_counts()
    assert sum(counts) == SEED_TOTAL, counts


def test_zooming_splits_clusters(map_page, page):
    before = map_page.cluster_counts()
    with page.expect_response(lambda r: '/facilities/cluster' in r.url):
        map_page.zoom_in(3)
    page.wait_for_timeout(500)
    after = map_page.cluster_counts()
    assert len(after) >= len(before)


def test_search_facility_opens_detail(map_page, page):
    map_page.search_facility('Pharmacie Stel', pick='Pharmacie Stella')
    expect(page).to_have_url(re.compile(r'#!/locality/node/299621241$'))
    expect(map_page.detail_name()).to_contain_text('Pharmacie Stella')
    expect(page.get_by_text('620bd2449d354c1e968b73d427b9edf2')).to_be_visible()


def test_facility_deep_link(page):
    from e2e.pages import MapPage
    m = MapPage(page).open_facility('way', 316471185)
    expect(m.detail_name()).to_contain_text('Amadou Sakhir Mbaye')


def test_unknown_facility_deep_link_does_not_crash(page):
    from e2e.pages import MapPage
    MapPage(page).open_facility('node', 1)
    # The `page` fixture asserts no uncaught JS errors happened.


def test_search_country_shows_country_statistics(page):
    from e2e.pages import MapPage
    home = MapPage(page).open('/')
    home.search_country('Seneg', pick='Senegal')
    # Heading is split across elements: "<b>Senegal</b> - <span>1923</span> healthsites".
    expect(page.locator('body')).to_contain_text(re.compile(r'Senegal\s*-\s*1923\s+healthsites'))


def test_anonymous_user_sees_sign_in(map_page):
    expect(map_page.sign_in_button()).to_be_visible()
    expect(map_page.add_button()).to_be_hidden()
