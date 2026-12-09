"""Every public page renders in a real browser without JS errors, and the
primary navigation reaches each section."""
import pytest
from playwright.sync_api import expect

from e2e.pages import BasePage

PAGES = ['/', '/map', '/donate', '/attributions', '/how-to-gather', '/contact', '/signin/',
         '/profile/e2e_user/', '/api/docs/']


@pytest.mark.parametrize('path', PAGES)
def test_page_loads_without_js_errors(page, path):
    resp = page.goto(path, wait_until='networkidle')
    assert resp.status == 200
    assert page.title()
    # `page` fixture fails the test on any uncaught JS error.


@pytest.mark.parametrize('link,expected', [
    ('Map', '/map'),
    ('About', '/#about'),
    ('Country data', '/#country-data'),
    ('How it works', '/#lifecycle'),
    ('Share data', '/#share-data'),
    ('Partners', '/#partners'),
])
def test_primary_navigation(page, base_url, link, expected):
    BasePage(page).open('/map').nav_link(link).click()
    page.wait_for_load_state('networkidle')
    assert page.url == base_url + expected


@pytest.mark.parametrize('link,href_prefix', [
    ('Blog', 'https://medium.com/healthsites-io'),
    ('Donate', 'https://www.gofundme.com/'),
])
def test_external_navigation_links(page, link, href_prefix):
    # External sites are not visited (offline/deterministic); pin the target.
    href = BasePage(page).open('/').nav_link(link).get_attribute('href')
    assert href.startswith(href_prefix)


@pytest.mark.parametrize('anchor', ['about', 'country-data', 'lifecycle', 'share-data', 'partners'])
def test_home_sections_exist(page, anchor):
    BasePage(page).open('/')
    expect(page.locator(f'span.scroll#{anchor}, #{anchor}').first).to_be_attached()


def test_cookie_bar_accept(page):
    page.context.clear_cookies(name='cb-enabled')
    home = BasePage(page).open('/')
    expect(home.cookie_bar_accept()).to_be_visible()
    home.cookie_bar_accept().click()
    page.wait_for_load_state('networkidle')
    expect(home.cookie_bar_accept()).to_be_hidden()
    assert any(c['name'] == 'cb-enabled' and c['value'] == 'accepted'
               for c in page.context.cookies())


def test_contact_form_renders_fields(page):
    BasePage(page).open('/contact')
    form = page.locator('form').filter(has=page.locator('textarea'))
    expect(form.first).to_be_visible()
