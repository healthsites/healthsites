#!/usr/bin/env bash
# One entry point for the healthsites test suites.
#
#   tests/run.sh               # = all: up, seed, unit + contract + e2e + visual + meta, keep stack up
#   tests/run.sh up            # start the isolated stack (http://localhost:2100)
#   tests/run.sh seed          # re-seed a running stack (fresh DBs + actors)
#   tests/run.sh contract|e2e|visual|meta [pytest args...]
#   tests/run.sh unit          # Django unit/integration tests inside the stack
#   tests/run.sh coverage      # combine server coverage of everything run so far ->
#                              #   tests/reports/coverage/{index.html,coverage.xml}; fails
#                              #   below COVERAGE_FAIL_UNDER (default in tests/coverage-floor)
#   tests/run.sh coverage-reset  # forget collected coverage data
#   tests/run.sh update-snapshots   # re-record API snapshots + screenshot baselines
#   tests/run.sh dev-readonly  # read-only smoke of the DEV instance on :2000 (GET only)
#   tests/run.sh down          # stop and delete the isolated stack
#
# The dev stack (healthsites_* on :2000) is never started, stopped or written:
# everything mutating runs on the isolated project `healthsites_test`.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
COMPOSE="$HERE/stack/compose.sh"
VENV="$HERE/.venv"
PY="$VENV/bin/python"
export BASE_URL="${BASE_URL:-http://localhost:2100}"
export FAKE_OSM_URL="${FAKE_OSM_URL:-http://localhost:2199}"
export E2E_COVERAGE="${E2E_COVERAGE:-1}"
RCFILE=/home/web/tests/stack/coveragerc
REPORTS="$HERE/reports"
# Ratchet: the floor only ever goes up (raise it when coverage improves).
COVERAGE_FAIL_UNDER="${COVERAGE_FAIL_UNDER:-$(cat "$HERE/coverage-floor" 2>/dev/null || echo 0)}"

ensure_venv() {
  if [ ! -x "$PY" ]; then
    if command -v uv >/dev/null; then
      uv venv -q --python 3.12 "$VENV"
      uv pip install -q --python "$PY" -r "$HERE/requirements.txt"
    else
      python3 -m venv "$VENV"
      "$PY" -m pip install -q -r "$HERE/requirements.txt"
    fi
    "$VENV/bin/playwright" install --with-deps chromium >/dev/null 2>&1 \
      || "$VENV/bin/playwright" install chromium
  fi
}

wait_healthy() {
  local cid state
  cid="$("$COMPOSE" ps -q e2e-app)"
  for _ in $(seq 1 120); do
    state="$(docker inspect -f '{{.State.Health.Status}} {{.State.Status}}' "$cid" 2>/dev/null || true)"
    case "$state" in
      healthy*) echo "stack healthy at $BASE_URL"; return 0 ;;
      *exited*) "$COMPOSE" logs --tail 80 e2e-app; echo "e2e-app exited" >&2; return 1 ;;
    esac
    sleep 3
  done
  "$COMPOSE" logs --tail 80 e2e-app; echo "stack not healthy in time" >&2; return 1
}

up()   { "$COMPOSE" up -d ${E2E_BUILD:+--build}; wait_healthy; }
seed() {
  "$COMPOSE" exec -T e2e-app sh /home/web/tests/stack/seed.sh
  curl -fsS -X POST "$FAKE_OSM_URL/__reset" >/dev/null
}
down() { "$COMPOSE" down -v --remove-orphans; }

pytest_in() { ensure_venv; (cd "$HERE" && "$VENV/bin/pytest" "$@"); }

# Screenshots depend on the fonts and rasteriser of the machine taking them,
# so the visual suite always runs in the pinned official Playwright image:
# identical pixels on a laptop and on the CI runner. Host networking lets the
# browser reach the stack on localhost:2100/2199 exactly as on the host.
PLAYWRIGHT_IMAGE="${PLAYWRIGHT_IMAGE:-mcr.microsoft.com/playwright/python:v1.49.1-noble}"
pytest_visual() {
  docker run --rm --network host --ipc host \
    --user "$(id -u):$(id -g)" -e HOME=/tmp \
    -e BASE_URL -e FAKE_OSM_URL ${E2E_STACK_URL:+-e E2E_STACK_URL} \
    -v "$HERE:/tests" -w /tests "$PLAYWRIGHT_IMAGE" \
    sh -c 'pip install -q --disable-pip-version-check --target /tmp/pydeps -r requirements.txt \
           && PYTHONPATH=/tmp/pydeps exec python -m pytest -p no:cacheprovider visual "$@"' \
    visual "$@"
}

unit() {
  # Django's own test runner inside the stack container (test DBs are created
  # on the e2e-* servers); coverage data joins the server's in the same dir.
  "$COMPOSE" exec -T -e COVERAGE_RCFILE="$RCFILE" e2e-app sh -c \
    'cd /home/web/django_project && python -m coverage run manage.py test --noinput -v 1 "$@"' \
    sh "$@"
}

coverage_reset() {
  "$COMPOSE" run --rm --no-deps -T e2e-app sh -c 'rm -rf /home/web/coverage-data/.coverage* /home/web/coverage-data/html /home/web/coverage-data/coverage.*' >/dev/null
}

coverage_report() {
  # Stop the server so `coverage run` flushes its data (sigterm = True), then
  # combine + report in a throw-away container sharing the data volume.
  "$COMPOSE" stop -t 30 e2e-app >/dev/null
  "$COMPOSE" run --rm --no-deps -T -e COVERAGE_RCFILE="$RCFILE" e2e-app sh -c '
      cd /home/web/django_project &&
      python -m coverage combine --keep -q &&
      python -m coverage html -q &&
      python -m coverage xml -q &&
      python -m coverage json -q -o /home/web/coverage-data/coverage.json &&
      python -m coverage report' | tee "$REPORTS/coverage.txt"
  rm -rf "$REPORTS/coverage"; mkdir -p "$REPORTS/coverage"
  local cid; cid="$("$COMPOSE" ps -a -q e2e-app)"
  docker cp -q "$cid:/home/web/coverage-data/html/." "$REPORTS/coverage/"
  docker cp -q "$cid:/home/web/coverage-data/coverage.xml" "$REPORTS/coverage.xml"
  docker cp -q "$cid:/home/web/coverage-data/coverage.json" "$REPORTS/coverage.json"
  local total
  total="$(python3 -c "import json;print(round(json.load(open('$REPORTS/coverage.json'))['totals']['percent_covered'],1))")"
  echo "server coverage: ${total}%  (floor ${COVERAGE_FAIL_UNDER}%)  html: $REPORTS/coverage/index.html"
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
    { echo "### Server coverage: ${total}% (floor ${COVERAGE_FAIL_UNDER}%)"; echo '```'; tail -n 1 "$REPORTS/coverage.txt"; echo '```'; } >> "$GITHUB_STEP_SUMMARY"
  fi
  python3 -c "import sys; sys.exit(0 if $total >= $COVERAGE_FAIL_UNDER else 1)" \
    || { echo "coverage ${total}% is below the floor ${COVERAGE_FAIL_UNDER}%" >&2; return 1; }
}

cmd="${1:-all}"; shift || true
case "$cmd" in
  up) up ;;
  seed) seed ;;
  down) down ;;
  visual) pytest_visual "$@" ;;
  contract|e2e|meta) pytest_in "$cmd" "$@" ;;
  unit) unit "$@" ;;
  coverage) mkdir -p "$REPORTS"; coverage_report ;;
  coverage-reset) coverage_reset ;;
  update-snapshots)
    seed
    pytest_in contract --snapshot-update "$@"
    pytest_visual --update-baselines "$@" ;;
  dev-readonly)
    # GET-only checks against the dev instance; mutating / side-effect /
    # browser tests are skipped automatically by tests/conftest.py.
    BASE_URL="${DEV_URL:-http://localhost:2000}" pytest_in contract meta "$@" ;;
  all)
    # Fresh app process + fresh coverage data, so the report covers this run only.
    mkdir -p "$REPORTS"
    "$COMPOSE" stop e2e-app >/dev/null 2>&1 || true
    coverage_reset || true
    up
    rc=0
    pytest_in meta contract "$@" || rc=1
    seed
    pytest_in e2e "$@" || rc=1
    pytest_visual "$@" || rc=1
    unit || rc=1
    if [ "$E2E_COVERAGE" = "1" ]; then coverage_report || rc=1; fi
    exit $rc ;;
  *) sed -n '2,15p' "$0"; exit 2 ;;
esac
