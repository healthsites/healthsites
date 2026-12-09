"""Reset the docker-osm DB of the TEST stack and load tests/fixtures/seed_osm.sql.

pg_dump output contains COPY ... FROM stdin blocks, which psycopg2 can only
load through copy_expert, so the dump is split into SQL / COPY segments.
"""
import io
import os
import re
import sys

import psycopg2

dump_path = sys.argv[1]

# Hard guard: this script DROPS tables. Only ever run it against the isolated
# test stack (DB hosts are named e2e-*), never the dev/prod docker-osm DB.
if (os.environ.get('DJANGO_SETTINGS_MODULE') != 'core.settings.e2e'
        or not os.environ.get('DATABASE_OSM_HOST', '').startswith('e2e-')):
    sys.exit('load_osm.py refuses to run outside the e2e test stack')

conn = psycopg2.connect(
    host=os.environ['DATABASE_OSM_HOST'],
    user=os.environ['DATABASE_OSM_USERNAME'],
    password=os.environ['DATABASE_OSM_PASSWORD'],
    dbname=os.environ['DATABASE_OSM_NAME'],
)
conn.autocommit = True
cur = conn.cursor()
cur.execute('DROP VIEW IF EXISTS osm_healthcare_facilities CASCADE')
cur.execute(
    'DROP TABLE IF EXISTS osm_healthcare_facilities_node, '
    'osm_healthcare_facilities_way, django_migrations CASCADE'
)

def _has_sql(chunk):
    return any(
        line.strip() and not line.strip().startswith('--')
        for line in chunk.splitlines()
    )


with open(dump_path) as fh:
    sql = fh.read()

parts = re.split(r'^(COPY [^\n]+ FROM stdin;\n)', sql, flags=re.M)
cur.execute(parts[0])
for i in range(1, len(parts), 2):
    copy_stmt = parts[i].strip().rstrip(';').replace('FROM stdin', 'FROM STDIN')
    data, _, rest = parts[i + 1].partition('\\.\n')
    cur.copy_expert(copy_stmt, io.StringIO(data))
    if _has_sql(rest):
        cur.execute(rest)

cur.execute('SET search_path TO public')
cur.execute('SELECT count(*) FROM osm_healthcare_facilities')
print('osm facilities loaded:', cur.fetchone()[0])
