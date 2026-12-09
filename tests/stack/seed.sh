#!/bin/sh
# (Re)load the deterministic seed into the ISOLATED test databases.
# Runs inside the test django container. Safe to re-run: it rebuilds both DBs.
set -eu

: "${DJANGO_SETTINGS_MODULE:?}"
if [ "$DJANGO_SETTINGS_MODULE" != "core.settings.e2e" ] || case "${DATABASE_HOST:-}" in e2e-*) false;; *) true;; esac; then
  echo "seed.sh refuses to run with DJANGO_SETTINGS_MODULE=$DJANGO_SETTINGS_MODULE" >&2
  exit 1
fi

TESTS_DIR="${E2E_TESTS_DIR:-/home/web/tests}"
cd /home/web/django_project

python - <<'EOF'
import time, psycopg2, os
for host, user, pw, db in [
    (os.environ['DATABASE_HOST'], os.environ['DATABASE_USERNAME'], os.environ['DATABASE_PASSWORD'], os.environ['DATABASE_NAME']),
    (os.environ['DATABASE_OSM_HOST'], os.environ['DATABASE_OSM_USERNAME'], os.environ['DATABASE_OSM_PASSWORD'], os.environ['DATABASE_OSM_NAME']),
]:
    for _ in range(120):
        try:
            psycopg2.connect(host=host, user=user, password=pw, dbname=db).close()
            break
        except psycopg2.OperationalError:
            time.sleep(1)
    else:
        raise SystemExit(f'database {host} not ready')
print('databases ready')
EOF

echo "--- OSM DB: reset + load facilities"
python "${TESTS_DIR}/stack/load_osm.py" "${TESTS_DIR}/fixtures/seed_osm.sql"
python manage.py migrate --database docker_osm --fake --noinput -v 0

echo "--- Django DB: flush + migrate + seed"
python manage.py migrate --noinput -v 0
python manage.py flush --noinput
python manage.py loaddata "${TESTS_DIR}/fixtures/seed_default.json" -v 1
python manage.py shell < "${TESTS_DIR}/fixtures/create_actors.py"

# Statistic/cluster caches live in the container filesystem and survive a
# restart; a warm cache changes responses (e.g. country=World), so every
# seed starts cold, the same as a fresh CI runner.
rm -rf /home/web/cache/statistic /home/web/cache/cluster
mkdir -p "${E2E_MAIL_DIR:-/home/web/e2e-mail}"
rm -f "${E2E_MAIL_DIR:-/home/web/e2e-mail}"/* 2>/dev/null || true
echo "--- seed complete"
