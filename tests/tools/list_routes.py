"""Print every URL route of the app as JSON (sorted, stable).

    tests/stack/compose.sh exec -T e2e-app python manage.py shell \
        < tests/tools/list_routes.py > tests/route_inventory.json

The meta test (tests/meta/test_route_coverage.py) fails when a route in this
inventory is not covered by any test marked @pytest.mark.route(...). Re-run
after upgrades: added/removed routes show up as a diff of this file.
Admin internals are summarised by the admin smoke tests, not listed one by one.
"""
import json
import sys

from django.urls import URLPattern, URLResolver, get_resolver


def walk(patterns, prefix=''):
    for p in patterns:
        if isinstance(p, URLResolver):
            yield from walk(p.url_patterns, prefix + str(p.pattern))
        elif isinstance(p, URLPattern):
            cb = p.callback
            view = getattr(cb, 'view_class', None) or getattr(cb, 'cls', None) or cb
            yield {
                'pattern': prefix + str(p.pattern),
                'view': f'{view.__module__}.{getattr(view, "__name__", repr(view))}',
                'name': p.name,
            }


routes = [r for r in walk(get_resolver().url_patterns)
          if not r['pattern'].startswith('^admin/')]
seen, unique = set(), []
for r in routes:
    key = (r['pattern'], r['view'])
    if key not in seen:
        seen.add(key)
        unique.append(r)
unique.sort(key=lambda r: (r['pattern'], r['view']))
sys.stdout.write(json.dumps(unique, indent=1) + '\n')
