"""Authenticated journeys against the fake OSM: OAuth login/logout, profile,
adding and editing a facility (asserting the exact changeset sent to OSM)."""
import json
import re

import pytest
from playwright.sync_api import expect

from e2e.pages import AdminPage, MapPage

pytestmark = pytest.mark.mutating


def test_osm_login_and_logout(osm_login, page, fake_osm, actors):
    osm_login('/map')
    m = MapPage(page)
    expect(m.signed_in_user(actors['users']['osm_user']['username'])).to_be_visible()
    expect(m.add_button()).to_be_visible()
    paths = [r['path'] for r in fake_osm.requests()]
    assert paths[:3] == ['/oauth2/authorize', '/oauth2/token', '/api/0.6/user/details.json']

    m.sign_out_button().click()
    page.wait_for_load_state('networkidle')
    m.open('/map')
    expect(m.sign_in_button()).to_be_visible()
    expect(m.add_button()).to_be_hidden()


def test_profile_page_after_login(osm_login, page):
    osm_login('/profile/')
    expect(page).to_have_url(re.compile(r'/profile/$'))
    expect(page.get_by_text('Profile page')).to_be_visible()


def test_add_facility_pushes_changeset_to_osm(osm_login, page, fake_osm):
    osm_login('/map')
    m = MapPage(page)
    m.add_button().click()
    m.fill_facility(name='E2E Browser Clinic', lat=14.71, lon=-17.46, healthcare=['clinic'])
    resp = m.submit_changeset('e2e browser comment', 'e2e-source', '#e2e')
    assert resp.status == 200, resp.text()

    cs = fake_osm.requests('PUT', '/api/0.6/changeset/create')
    assert len(cs) == 1
    tags = cs[0]['parsed']['changeset_tags']
    assert tags['comment'] == 'e2e browser comment'
    assert tags['source'] == 'e2e-source'
    assert tags['hashtags'] == '#e2e'

    nodes = fake_osm.requests('PUT', '/api/0.6/node/create')
    assert len(nodes) == 1
    node = nodes[0]['parsed']
    assert (node['lat'], node['lon']) == ('14.71', '-17.46')
    assert node['tags']['name'] == 'E2E Browser Clinic'
    assert node['tags']['healthcare'] == 'clinic'
    assert node['tags']['amenity'] == 'clinic'
    assert all(r['authorization'] == 'Bearer e2e-fake-osm-token'
               for r in cs + nodes)
    assert fake_osm.requests('PUT', '/api/0.6/changeset/')[-1]['path'].endswith('/close')


def test_add_facility_without_required_healthcare_is_rejected(osm_login, page, fake_osm):
    """Characterisation: the form lets you save without the required
    `healthcare` tag; the server rejects it and nothing reaches OSM."""
    osm_login('/map')
    m = MapPage(page)
    m.add_button().click()
    m.fill_facility(name='E2E Missing Tag', lat=14.72, lon=-17.47)
    resp = m.submit_changeset('e2e missing healthcare tag', 'e2e-source')
    assert resp.status == 400
    assert '`healthcare` tag is missing' in json.loads(resp.text())['error']
    assert not fake_osm.requests('PUT', '/api/0.6/node/create')


def test_edit_existing_facility_updates_osm(osm_login, page, fake_osm):
    osm_login('/map')
    m = MapPage(page).open_facility('node', 4502739890)
    # Edit only works once the detail has loaded (clicking earlier is a no-op).
    expect(m.detail_name()).to_contain_text('Clinique La Conception')
    m.edit_button().click()
    expect(page.locator('[data-tag="name"] input:visible')).to_have_value('Clinique La Conception')
    m.fill_facility(name='Clinique La Conception E2E')
    resp = m.submit_changeset('e2e edit of an existing facility', 'e2e-source', '#e2e')
    assert resp.status == 200, resp.text()

    # osmapi reads the current node, then uploads the merged version.
    assert fake_osm.requests('GET', '/api/0.6/node/4502739890')
    updates = fake_osm.requests('PUT', '/api/0.6/node/4502739890')
    assert len(updates) == 1
    sent = updates[0]['parsed']
    assert sent['tags']['name'] == 'Clinique La Conception E2E'
    assert sent['tags']['amenity'] == 'clinic'
    cs = fake_osm.requests('PUT', '/api/0.6/changeset/create')[-1]['parsed']['changeset_tags']
    assert cs['comment'] == 'e2e edit of an existing facility'


def test_edit_pharmacy_requires_dispensing(osm_login, page, fake_osm):
    """Characterisation: editing a seeded pharmacy without `dispensing`
    is rejected by the server; nothing is sent to OSM."""
    osm_login('/map')
    m = MapPage(page).open_facility('node', 299621241)
    expect(m.detail_name()).to_contain_text('Pharmacie Stella')
    m.edit_button().click()
    m.fill_facility(name='Pharmacie Stella E2E')
    resp = m.submit_changeset('e2e edit of a pharmacy', 'e2e-source')
    assert resp.status == 400
    assert '`dispensing` tag is missing' in json.loads(resp.text())['error']
    assert not fake_osm.requests('PUT', '/api/0.6/node/')


def test_admin_login_and_changelists(page, actors, read_only):
    if read_only:
        pytest.skip('admin only on the e2e stack')
    admin = actors['users']['admin']
    AdminPage(page).login(admin['username'], admin['password'])
    expect(page.get_by_text('Site administration')).to_be_visible()
    links = page.locator('#content-main a[href$="/"]').evaluate_all(
        'els => [...new Set(els.map(e => e.getAttribute("href")).filter(h => /^\\/admin\\/[^/]+\\/[^/]+\\/$/.test(h)))]')
    assert len(links) >= 5, links
    failures = []
    for href in links:
        r = page.goto(href, wait_until='domcontentloaded')
        if r.status != 200:
            failures.append((href, r.status))
    assert not failures, failures
