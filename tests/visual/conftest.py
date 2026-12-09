"""Screenshot comparison against committed baselines (tests/visual/baselines).

    tests/run.sh visual                       # compare
    tests/run.sh visual --update-baselines    # re-record (commit the PNGs)

Diffs of failing comparisons are written to tests/visual/__diff__/ (uploaded
by CI). Volatile regions (timestamps, version strings) are masked.
"""
import io
import pathlib

import pytest
from PIL import Image
from pixelmatch.contrib.PIL import pixelmatch

HERE = pathlib.Path(__file__).parent
BASELINES = HERE / 'baselines'
DIFFS = HERE / '__diff__'

# Fraction of differing pixels tolerated (anti-aliasing / font hinting noise).
MAX_DIFF_RATIO = 0.002


def pytest_addoption(parser):
    parser.addoption('--update-baselines', action='store_true',
                     help='re-record visual baselines instead of comparing')


@pytest.fixture
def assert_screenshot(request, page):
    update = request.config.getoption('--update-baselines')

    def _assert(name, mask=(), full_page=True):
        page.wait_for_load_state('networkidle')
        # Let CSS transitions/leaflet animations settle; freeze carets.
        page.add_style_tag(content='*{transition:none!important;animation:none!important;caret-color:transparent!important}')
        page.wait_for_timeout(300)
        png = page.screenshot(full_page=full_page, animations='disabled',
                              mask=[page.locator(m) for m in mask],
                              mask_color='#FF00FF')
        baseline = BASELINES / f'{name}.png'
        if update or not baseline.exists():
            BASELINES.mkdir(parents=True, exist_ok=True)
            baseline.write_bytes(png)
            if not update:
                pytest.skip(f'baseline created: {baseline.name} (commit it)')
            return
        actual = Image.open(io.BytesIO(png)).convert('RGBA')
        expected = Image.open(baseline).convert('RGBA')
        if actual.size != expected.size:
            DIFFS.mkdir(exist_ok=True)
            actual.save(DIFFS / f'{name}.actual.png')
            pytest.fail(f'{name}: size changed {expected.size} -> {actual.size}')
        diff = Image.new('RGBA', actual.size)
        mismatched = pixelmatch(expected, actual, diff, threshold=0.1, includeAA=False)
        ratio = mismatched / (actual.size[0] * actual.size[1])
        if ratio > MAX_DIFF_RATIO:
            DIFFS.mkdir(exist_ok=True)
            actual.save(DIFFS / f'{name}.actual.png')
            diff.save(DIFFS / f'{name}.diff.png')
            pytest.fail(f'{name}: {ratio:.3%} pixels differ (> {MAX_DIFF_RATIO:.1%}); '
                        f'see {DIFFS.relative_to(HERE.parent)}/{name}.diff.png')
    return _assert
