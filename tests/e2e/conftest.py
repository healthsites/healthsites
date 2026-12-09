import pytest

from e2e.pages import MapPage


@pytest.fixture
def map_page(page):
    return MapPage(page).open()


@pytest.fixture
def osm_login(page, read_only):
    """Log in through the real social-auth flow against the fake OSM."""
    if read_only:
        pytest.skip('login only on the e2e stack')

    def _login(next_path='/map'):
        page.goto(f'/login/openstreetmap-oauth2/?next={next_path}', wait_until='networkidle')
        return page
    return _login
