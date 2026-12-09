# healthsites test suites

An executable baseline of how the app behaves today. Use it to upgrade dependencies
(Django, DRF, social-auth, frontend libraries) or swap whole components safely.
After an upgrade the suite must stay green. Any change it reports must be a
deliberate snapshot or baseline update, committed on its own.

```
tests/run.sh              # everything: isolated stack, all suites, server coverage report
tests/run.sh contract     # API contract only (fast, ~1-2 min)
tests/run.sh e2e          # browser journeys (Playwright)
tests/run.sh visual       # screenshot regression
tests/run.sh unit         # Django unit/integration tests inside the stack
tests/run.sh coverage     # combined server coverage -> tests/reports/coverage/index.html
tests/run.sh dev-readonly # GET-only smoke test of the dev instance on :2000
tests/run.sh down         # remove the isolated stack
```
Equivalent `make -C deployment test-*` targets exist. CI: `.github/workflows/tests.yml`
runs on every push and pull request.

## The dev instance is never touched

* All mutating work runs on a **separate** compose project, `healthsites_test`
  (`tests/stack/`). It has its own services (`e2e-*`), its own tmpfs databases and
  ports **2100** (app) and **2199** (fake OSM). Always start it through
  `tests/stack/compose.sh`, which forces the project name, ignores
  `deployment/.env` and refuses any config that isn't `e2e-*`.
  Never put a compose file for this stack in `deployment/`: `deployment/.env` sets
  `COMPOSE_PROJECT_NAME=healthsites`, and compose would replace the dev containers.
* `core.settings.e2e`, `seed.sh`, `load_osm.py` and `create_actors.py` refuse to
  run against any database host that isn't named `e2e-*`.
* Any `BASE_URL` other than the isolated stack is **read-only**. The HTTP client
  raises on anything but GET/HEAD/OPTIONS. Tests marked `mutating`, `seeded` or
  `server_side_effects`, and all browser/visual tests, are skipped. Some GETs queue
  cache-refresh tasks on the server (count, statistic, shapefile), so those are
  skipped as well.

## Layers

| layer | where | talks to the app via | survives a framework swap |
|---|---|---|---|
| meta: route completeness | `meta/` | `route_inventory.json` | yes |
| API contract (status, JSON Schema, golden snapshots) | `contract/` | HTTP | yes |
| browser journeys (page objects) | `e2e/` | Playwright | yes (update `e2e/pages.py` only) |
| visual regression | `visual/` | Playwright screenshots | yes |
| unit/integration | `django_project/*/tests` | Django test runner | no, by design |

**Completeness gate.** `tests/tools/list_routes.py` lists every URL route into
`route_inventory.json`. `meta/test_route_coverage.py` fails when a route has no test
claiming it via `@pytest.mark.route('<pattern>')`, or when a test claims a route that
no longer exists. Regenerate the inventory after upgrades; the diff shows added or
removed routes:

```
tests/stack/compose.sh exec -T e2e-app python manage.py shell \
    < tests/tools/list_routes.py > tests/route_inventory.json
```

**Server coverage.** By default the stack runs the Django server under
`coverage run` (`E2E_COVERAGE=1`, config in `stack/coveragerc`). So
`tests/run.sh coverage` reports the server code exercised by **all** layers combined:
unit + contract + browser. Reports go to `tests/reports/coverage/` (HTML) and
`tests/reports/coverage.xml`. The run fails below the floor in
`tests/coverage-floor`. Only ever raise that number.

## Deterministic data and offline fakes

* `fixtures/seed_osm.sql` holds the 2,062 healthcare facilities of the docker-osm DB
  (public ODbL OpenStreetMap data, including OSM changeset usernames).
  `fixtures/seed_default.json` holds country polygons (Senegal, The Gambia, Kenya plus
  the parent region), facility UUID extensions and site preferences. There are no
  users and no personal data. Regenerate both from a running instance with
  `tools/export_seed.py` and `pg_dump`; both read-only.
* `fixtures/actors.json` defines throwaway test users and API keys (read, write,
  inactive, rate-limited). They are created only in the isolated stack.
* `fakes/osm_api/server.py` is a stdlib fake of OSM API 0.6, OAuth2, Overpass and
  Nominatim. It records every request, so tests assert the exact changeset the app
  would send to OpenStreetMap (`GET :2199/__requests`, `POST :2199/__reset`).
  The browser blocks all other external hosts.
* The optional `sandbox` marker (`--run-sandbox`) is reserved for smoke tests
  against the real OSM dev API.

## Known bugs pinned by the baseline

When one of these gets fixed, its test fails. Update the test to the corrected
behaviour on purpose.

* `statistic?country=World` returns **400** (`'NoneType' object has no attribute
  'polygon_geometry'`).
* `LOGIN_URL` is `/login`, which isn't a route, so login-gated pages redirect to a 404.
* `GET /complete/openstreetmap-oauth2/` without OAuth state returns 500.
* The add-facility form lets you save without the required `healthcare` tag. Only the
  server rejects it.

## Non-determinism handled on purpose

* The facility list, statistic `last_update` ties and map clusters all come from
  unordered querysets (Django logs `UnorderedObjectListWarning`). Contract
  snapshots sort these lists, and the cluster snapshot pins only the facility
  total and the item shape. A DB or Django upgrade can reorder results without
  any test failing for that reason alone.
* Server coverage varies by about 1–2% between runs, so `coverage-floor` sits a
  little below the measured value. Raise it as coverage grows.
* Anonymous `/how-to-gather` is redirected by JavaScript to `/map`. The guide
  itself has its own signed-in visual test.

* Screenshots depend on the fonts and rasteriser of the machine taking them,
  so `tests/run.sh visual` runs inside the pinned Playwright image
  (`mcr.microsoft.com/playwright/python:v1.49.1-noble`), locally and in CI.
  Re-record baselines with `tests/run.sh update-snapshots`, never with
  host-side pytest. Bump the image only when you bump `playwright` in
  requirements.txt, and re-record baselines in the same commit.
* The app caches statistics in the container's `/home/web/cache`, and that
  cache survives restarts. `seed.sh` clears it so every run starts cold.

## Updating baselines on purpose

```
tests/run.sh update-snapshots      # API snapshots + screenshots
git diff tests/contract/__snapshots__ tests/visual/baselines
```
