"""Export the deterministic seed for the Django DB from a running instance.

Run (read-only against the source DB) with:
    docker exec -i healthsites_dev python manage.py shell < tests/tools/export_seed.py \
        > tests/fixtures/seed_default.json

Only public / non-personal data is exported: country polygons for the seed
countries, OSM extension rows + tags (uuids), site preferences and sites.
Users, API keys, enrollments, sessions and social auth rows are NOT exported;
test actors are created by tests/fixtures/create_actors.py instead.
"""
import sys

from django.contrib.sites.models import Site
from django.core import serializers

from core.models.preferences import SitePreferences
from localities.models import Country
from localities_osm_extension.models.extension import LocalityOSMExtension
from localities_osm_extension.models.tag import Tag

SEED_COUNTRIES = ['Senegal', 'The Gambia', 'Kenya']

objects = []
objects += list(Site.objects.all().order_by('pk'))
objects += list(SitePreferences.objects.all().order_by('pk'))
# Include ancestors (Country.parent FK), parents first so loaddata FKs resolve.
countries = {}
for country in Country.objects.filter(name__in=SEED_COUNTRIES):
    while country is not None and country.pk not in countries:
        countries[country.pk] = country
        country = country.parent
objects += sorted(countries.values(), key=lambda c: c.pk)
objects += list(LocalityOSMExtension.objects.all().order_by('pk'))
objects += list(Tag.objects.all().order_by('pk'))

sys.stdout.write(serializers.serialize('json', objects, indent=None))
