#!/bin/sh
# Entrypoint of the test django container: fake OSM + seed + dev server.
set -eu
TESTS_DIR="${E2E_TESTS_DIR:-/home/web/tests}"

python "$TESTS_DIR/fakes/osm_api/server.py" "${FAKE_OSM_PORT:-2199}" &

sh "$TESTS_DIR/stack/seed.sh"

cd /home/web/django_project
# --noreload: deterministic single process (also required for coverage);
# restart the container to pick up code changes.
if [ "${E2E_COVERAGE:-1}" = "1" ]; then
  mkdir -p /home/web/coverage-data
  echo "--- server coverage ON (data in /home/web/coverage-data)"
  exec python -m coverage run --rcfile="$TESTS_DIR/stack/coveragerc" \
    manage.py runserver 0.0.0.0:8080 --noreload
fi
exec python manage.py runserver 0.0.0.0:8080 --noreload
