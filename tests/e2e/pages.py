"""Page objects for the healthsites UI.

All selectors live here. When the frontend is upgraded or swapped, this is
the one file to adapt; the journeys in test_*.py describe user intent and
should not need to change. Prefer stable hooks (data-tag, ids, roles, visible
text) over layout classes.
"""
import re

from playwright.sync_api import Page, expect


class BasePage:
    path = '/'

    def __init__(self, page: Page):
        self.page = page

    def open(self, path=None):
        self.page.goto(path or self.path, wait_until='networkidle')
        return self

    def cookie_bar_accept(self):
        return self.page.get_by_text('I Understand', exact=True)

    # ------------------------------------------------------------- navbar --
    def nav_link(self, text):
        return self.page.locator('.navbar').get_by_role('link', name=text, exact=True).first

    def signed_in_user(self, username):
        return self.page.locator(f'a[href="/profile/{username}"]:visible').first

    def sign_out_button(self):
        return self.page.get_by_role('link', name=re.compile('sign out', re.I))

    def sign_in_button(self):
        return self.page.locator('#signin-button')


class MapPage(BasePage):
    path = '/map'

    def map(self):
        return self.page.locator('#map.leaflet-container')

    def cluster_counts(self):
        """Numbers rendered inside cluster markers on the map."""
        return [int(t) for t in self.map().locator('.leaflet-marker-icon').all_inner_texts()
                if t.strip().isdigit()]

    def zoom_in(self, times=1):
        for _ in range(times):
            self.map().locator('.leaflet-control-zoom-in').click()
            self.page.wait_for_load_state('networkidle')

    def listed_total(self):
        return self.page.get_by_text(re.compile(r'healthsites listed')).locator('visible=true').first

    # ------------------------------------------------------------- search --
    def open_search(self):
        self.page.locator('a.navbar-search:visible').first.click()
        expect(self.page.locator('#search-box')).to_be_visible()

    def search_facility(self, text, pick):
        self.open_search()
        self.page.locator('#search-box').fill(text)
        option = self.page.locator('ul.ui-autocomplete li', has_text=pick).first
        expect(option).to_be_visible()
        option.click()
        self.page.wait_for_load_state('networkidle')

    def search_country(self, text, pick):
        """Navbar search in 'country' mode."""
        self.open_search()
        self.page.locator('#radio-country').check(force=True)
        box = self.page.locator('#search-box')
        box.fill(text)
        option = self.page.locator('ul.ui-autocomplete:visible li', has_text=pick).first
        expect(option).to_be_visible()
        option.click()
        self.page.wait_for_load_state('networkidle')

    def country_heading(self):
        return self.page.get_by_text(re.compile(r'^\s*\S.* - \d+ healthsites\s*$')).locator('visible=true').first

    # ------------------------------------------------------------- detail --
    def open_facility(self, osm_type, osm_id):
        self.page.goto(f'/map#!/locality/{osm_type}/{osm_id}', wait_until='networkidle')
        return self

    def detail_value(self, tag):
        return self.page.locator(f'[data-tag="{tag}"] .data').first

    def detail_name(self):
        return self.page.locator('[data-tag="name"]').first

    # --------------------------------------------------------- add / edit --
    def _action(self, css, label):
        return self.page.locator(f'{css}:visible',
                                 has_text=re.compile(rf'^\s*{label}\s*$', re.I)).first

    def add_button(self):
        return self._action('.button.add', 'add new')

    def edit_button(self):
        return self._action('.button.edit', 'edit')

    def save_button(self):
        return self._action('.button.edit', 'save')

    def fill_facility(self, name=None, lat=None, lon=None, healthcare=None):
        if name is not None:
            self.page.locator('[data-tag="name"] input:visible').first.fill(name)
        if lat is not None:
            field = self.page.locator('[data-tag="latitude"] input:visible').first
            field.fill(str(lat))
            field.dispatch_event('change')
        if lon is not None:
            field = self.page.locator('[data-tag="longitude"] input:visible').first
            field.fill(str(lon))
            field.dispatch_event('change')
        for value in healthcare or ():
            self.page.locator(f'[data-tag="healthcare"] input[value="{value}"]:visible').first.check()

    # Client-side rules of the changeset modal (strictly longer than these).
    MIN_COMMENT, MIN_SOURCE = 10, 5

    def submit_changeset(self, comment, source, hashtags=''):
        assert len(comment) > self.MIN_COMMENT and len(source) > self.MIN_SOURCE, (
            'changeset comment/source too short: the modal would refuse to submit')
        # The changeset modal clears its fields in its own `shown.bs.modal`
        # handler (after the fade). Wait for that event - deferred, so the
        # app's reset has run - before typing.
        self.page.evaluate("""() => {
            window.__e2eModalShown = false;
            const $m = $('#changeset-comment-input').closest('.modal');
            $m.one('shown.bs.modal', () => setTimeout(() => { window.__e2eModalShown = true; }, 0));
        }""")
        self.save_button().click()
        self.page.wait_for_function('() => window.__e2eModalShown === true')
        for selector, value in (('#changeset-comment-input', comment),
                                ('#changeset-comment-source-input', source),
                                ('#changeset-comment-hashtags-input', hashtags)):
            self.page.fill(selector, value)
            expect(self.page.locator(selector)).to_have_value(value)
        with self.page.expect_response(
                lambda r: '/api/public/facilities/' in r.url
                and r.request.method == 'POST') as resp:
            self.page.click('#changeset-comment-submit')
        return resp.value


class ProfilePage(BasePage):
    path = '/profile/'


class AdminPage(BasePage):
    path = '/admin/'

    def login(self, username, password):
        self.page.goto('/admin/login/?next=/admin/', wait_until='networkidle')
        self.page.fill('input[name=username]', username)
        self.page.fill('input[name=password]', password)
        self.page.click('input[type=submit]')
        self.page.wait_for_load_state('networkidle')
