"""Visual regression of key pages at desktop and mobile widths.

Catches CSS/JS library upgrades (bootstrap, leaflet, jquery-ui) that break
layout without breaking behaviour.
"""
import pytest

from e2e.pages import AdminPage, MapPage

pytestmark = pytest.mark.visual

VIEWPORTS = {'desktop': {'width': 1366, 'height': 900},
             'mobile': {'width': 390, 'height': 844}}

# Volatile: generation timestamps and version strings.
MASK = ['text=/last update/i', 'text=/version/i', '.cb-enable', '#cookie-bar']

# NB: anonymous /how-to-gather is JS-redirected to /map (so its shot equals
# the map's); the guide itself is covered by test_how_to_gather_signed_in.
PAGES = ['/', '/map', '/attributions', '/how-to-gather', '/contact',
         '/signin/', '/donate', '/api/docs/']


def _slug(path):
    return path.strip('/').replace('/', '_') or 'home'


@pytest.mark.parametrize('viewport', VIEWPORTS)
@pytest.mark.parametrize('path', PAGES)
def test_page(page, assert_screenshot, path, viewport):
    page.set_viewport_size(VIEWPORTS[viewport])
    page.goto(path, wait_until='networkidle')
    # Full-page shots for long static pages; the map is viewport-sized.
    assert_screenshot(f'{_slug(path)}-{viewport}', mask=MASK,
                      full_page=path not in ('/map', '/'))


@pytest.mark.parametrize('viewport', VIEWPORTS)
def test_facility_detail(page, assert_screenshot, viewport):
    page.set_viewport_size(VIEWPORTS[viewport])
    MapPage(page).open_facility('node', 299621241)
    assert_screenshot(f'facility-detail-{viewport}', mask=MASK, full_page=False)


@pytest.mark.parametrize('viewport', VIEWPORTS)
def test_how_to_gather_signed_in(page, assert_screenshot, actors, viewport):
    staff = actors['users']['staff']
    AdminPage(page).login(staff['username'], staff['password'])
    page.set_viewport_size(VIEWPORTS[viewport])
    page.goto('/how-to-gather', wait_until='networkidle')
    assert page.url.endswith('/how-to-gather')
    assert_screenshot(f'how-to-gather-signed-in-{viewport}', mask=MASK, full_page=True)
