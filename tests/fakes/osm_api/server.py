"""Minimal fake of the OpenStreetMap API 0.6 + OAuth2, stdlib only (py3.8+).

Implements just what healthsites uses:
  OAuth2:   GET  /oauth2/authorize  -> 302 back to redirect_uri with ?code
            POST /oauth2/token      -> bearer token
  API 0.6:  GET  /api/0.6/user/details(.json)
            PUT  /api/0.6/changeset/create          -> changeset id
            PUT  /api/0.6/changeset/<id>/close
            PUT  /api/0.6/{node|way}/create         -> element id
            GET  /api/0.6/{node|way}/<id>           -> OSM XML
            PUT  /api/0.6/{node|way}/<id>           -> new version
            DELETE /api/0.6/{node|way}/<id>         -> new version
            GET  /api/capabilities, /api/0.6/capabilities
Test control:
            GET  /__requests  -> JSON list of every recorded request
            POST /__reset     -> clear recorded requests and created elements
            GET  /__health

Recording every request lets tests assert the exact changeset payload the app
sent to OSM without any real network access.

Run: python server.py [port]   (default 8099; env FAKE_OSM_PORT)
"""
import itertools
import json
import os
import re
import sys
import threading
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

ACTORS_PATH = os.environ.get(
    'FAKE_OSM_ACTORS',
    os.path.join(os.path.dirname(__file__), '..', '..', 'fixtures', 'actors.json'),
)
try:
    with open(ACTORS_PATH) as fh:
        PROFILE = json.load(fh)['osm_profile']
except (OSError, KeyError):
    PROFILE = {'id': 424242, 'display_name': 'e2e_osm_user',
               'account_created': '2020-01-01T00:00:00Z'}

TOKEN = 'e2e-fake-osm-token'

# Canned geocoder answers (Nominatim boundingbox = [south, north, west, east]).
NOMINATIM = {
    'dakar': {'display_name': 'Dakar, Senegal',
              'boundingbox': ['14.6464530', '14.7966431', '-17.5490249', '-17.3966032']},
    'banjul': {'display_name': 'Banjul, The Gambia',
               'boundingbox': ['13.4232000', '13.4787000', '-16.6050000', '-16.5560000']},
}
LOCK = threading.Lock()
STATE = {}


# Id counters live for the whole process: /__reset clears recorded traffic and
# elements but never re-issues an id (the app keeps pending rows per osm id).
CHANGESET_IDS = itertools.count(900001)
ELEMENT_IDS = itertools.count(8800000001)


def reset():
    with LOCK:
        STATE.clear()
        STATE.update(
            requests=[],
            elements={},  # (type, id) -> dict(lat, lon, tags, version, nd)
            changesets=CHANGESET_IDS,
            ids=ELEMENT_IDS,
        )


reset()


def element_xml(osm_type, eid, el):
    root = ET.Element('osm', version='0.6', generator='fake-osm')
    attrs = {
        'id': str(eid), 'version': str(el['version']), 'visible': 'true',
        'changeset': str(el.get('changeset', 1)), 'timestamp': '2020-01-01T00:00:00Z',
        'user': PROFILE['display_name'], 'uid': str(PROFILE['id']),
    }
    if osm_type == 'node':
        attrs.update(lat=str(el['lat']), lon=str(el['lon']))
    node = ET.SubElement(root, osm_type, **attrs)
    for ref in el.get('nd', []):
        ET.SubElement(node, 'nd', ref=str(ref))
    for k, v in sorted(el.get('tags', {}).items()):
        ET.SubElement(node, 'tag', k=k, v=v)
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)


def parse_element(body):
    """Parse the <osm><node|way ...> payload osmapi sends."""
    root = ET.fromstring(body)
    el = root[0] if root.tag == 'osm' else root
    tags = {t.get('k'): t.get('v') for t in el.findall('tag')}
    return {
        'type': el.tag,
        'id': el.get('id'),
        'lat': el.get('lat'),
        'lon': el.get('lon'),
        'version': el.get('version'),
        'changeset': el.get('changeset'),
        'tags': tags,
        'nd': [n.get('ref') for n in el.findall('nd')],
    }


def parse_changeset(body):
    root = ET.fromstring(body)
    cs = root.find('changeset') if root.tag == 'osm' else root
    return {t.get('k'): t.get('v') for t in cs.findall('tag')}


class Handler(BaseHTTPRequestHandler):
    server_version = 'FakeOSM/1.0'

    def log_message(self, fmt, *args):  # keep test output quiet
        if os.environ.get('FAKE_OSM_VERBOSE'):
            sys.stderr.write('fake-osm: ' + fmt % args + '\n')

    # ---------------------------------------------------------------- utils
    def _body(self):
        length = int(self.headers.get('Content-Length') or 0)
        return self.rfile.read(length) if length else b''

    def _send(self, status=200, body=b'', ctype='text/plain; charset=utf-8',
              headers=None):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(status)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def _json(self, obj, status=200):
        self._send(status, json.dumps(obj), 'application/json')

    def _record(self, body, parsed=None):
        url = urlparse(self.path)
        if url.path.startswith('/__'):
            return
        with LOCK:
            STATE['requests'].append({
                'method': self.command,
                'path': url.path,
                'query': parse_qs(url.query),
                'authorization': self.headers.get('Authorization'),
                'body': body.decode('utf-8', 'replace'),
                'parsed': parsed,
            })

    def _authed(self):
        return self.headers.get('Authorization') == f'Bearer {TOKEN}'

    # ------------------------------------------------------------- routing
    def do_GET(self):
        self._dispatch(b'')

    def do_HEAD(self):
        self._dispatch(b'')

    def do_POST(self):
        self._dispatch(self._body())

    def do_PUT(self):
        self._dispatch(self._body())

    def do_DELETE(self):
        self._dispatch(self._body())

    def _dispatch(self, body):
        url = urlparse(self.path)
        path = url.path.rstrip('/') or '/'
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        m = self.command
        parsed = None
        try:
            # ---- test control
            if path == '/__health':
                return self._json({'ok': True})
            if path == '/__requests':
                with LOCK:
                    return self._json(STATE['requests'])
            if path == '/__reset' and m == 'POST':
                reset()
                return self._json({'ok': True})

            # ---- OAuth2
            if path == '/oauth2/authorize':
                self._record(body)
                redirect = q.get('redirect_uri', '/')
                sep = '&' if '?' in redirect else '?'
                params = {'code': 'e2e-auth-code'}
                if 'state' in q:
                    params['state'] = q['state']
                return self._send(302, headers={
                    'Location': redirect + sep + urlencode(params)})
            if path == '/oauth2/token' and m == 'POST':
                self._record(body)
                return self._json({
                    'access_token': TOKEN, 'token_type': 'Bearer',
                    'scope': 'read_prefs write_api', 'created_at': 1577836800,
                })

            # ---- Nominatim (geocoding used by /api/public/search/geoname)
            if path == '/nominatim/search':
                self._record(body)
                place = NOMINATIM.get(q.get('q', '').strip().lower())
                return self._json([place] if place else [])

            # ---- Overpass (duplicate detection before creating a node).
            # A query for a name containing "E2E DUPLICATE" finds a match, as
            # does "RSIA Tambak": a real Jakarta hospital that the project's
            # own unit test (api.tests.test_utils) expects Overpass to find.
            if path == '/overpass/interpreter':
                form = {k: v[0] for k, v in parse_qs(body.decode('utf-8', 'replace')).items()}
                query = form.get('data', '') or q.get('data', '')
                self._record(body, {'query': query})
                elements = []
                if 'E2E DUPLICATE' in query:
                    elements = [{'type': 'node', 'id': 7700000001, 'lat': 14.7,
                                 'lon': -17.45, 'tags': {'name': 'E2E DUPLICATE'}}]
                elif 'RSIA Tambak' in query:
                    elements = [{'type': 'node', 'id': 7700000002, 'lat': -6.2062530,
                                 'lon': 106.8486027,
                                 'tags': {'name': 'RSIA Tambak', 'amenity': 'hospital'}}]
                return self._json({'version': 0.6, 'generator': 'fake-overpass',
                                   'elements': elements})

            # ---- capabilities
            if path in ('/api/capabilities', '/api/0.6/capabilities'):
                return self._send(200, (
                    '<?xml version="1.0"?><osm version="0.6"><api>'
                    '<version minimum="0.6" maximum="0.6"/>'
                    '<status database="online" api="online" gpx="online"/>'
                    '</api></osm>'), 'text/xml')

            # ---- user details
            if path in ('/api/0.6/user/details.json', '/api/0.6/user/details'):
                self._record(body)
                if not self._authed():
                    return self._send(401, 'Unauthorized')
                if path.endswith('.json'):
                    return self._json({'version': '0.6', 'user': {
                        'id': PROFILE['id'],
                        'display_name': PROFILE['display_name'],
                        'account_created': PROFILE['account_created'],
                        'img': {'href': 'https://example.test/avatar.png'},
                    }})
                return self._send(200, (
                    f'<osm version="0.6"><user id="{PROFILE["id"]}" '
                    f'display_name="{PROFILE["display_name"]}" '
                    f'account_created="{PROFILE["account_created"]}"/></osm>'),
                    'text/xml')

            # ---- changesets
            if path == '/api/0.6/changeset/create' and m == 'PUT':
                parsed = {'changeset_tags': parse_changeset(body)}
                self._record(body, parsed)
                if not self._authed():
                    return self._send(401, 'Unauthorized')
                with LOCK:
                    cid = next(STATE['changesets'])
                return self._send(200, str(cid))
            mm = re.fullmatch(r'/api/0\.6/changeset/(\d+)/close', path)
            if mm and m == 'PUT':
                self._record(body)
                return self._send(200, '')

            # ---- elements
            mm = re.fullmatch(r'/api/0\.6/(node|way)/create', path)
            if mm and m == 'PUT':
                parsed = parse_element(body)
                self._record(body, parsed)
                if not self._authed():
                    return self._send(401, 'Unauthorized')
                with LOCK:
                    eid = next(STATE['ids'])
                    STATE['elements'][(mm.group(1), eid)] = {
                        'lat': parsed['lat'], 'lon': parsed['lon'],
                        'tags': parsed['tags'], 'nd': parsed['nd'],
                        'version': 1, 'changeset': parsed['changeset'],
                    }
                return self._send(200, str(eid))

            mm = re.fullmatch(r'/api/0\.6/(node|way)/(-?\d+)', path)
            if mm:
                osm_type, eid = mm.group(1), int(mm.group(2))
                key = (osm_type, eid)
                if m in ('GET', 'HEAD'):
                    self._record(body)
                    with LOCK:
                        el = STATE['elements'].get(key) or {
                            # Unknown ids: synthesise a plausible element so
                            # edits of seeded facilities can be exercised.
                            'lat': '14.7', 'lon': '-17.4', 'version': 1,
                            'tags': {'amenity': 'clinic', 'healthcare': 'clinic',
                                     'name': f'Fake {osm_type} {eid}'},
                            'nd': [1, 2, 3, 1] if osm_type == 'way' else [],
                        }
                        STATE['elements'].setdefault(key, el)
                    return self._send(200, element_xml(osm_type, eid, el),
                                      'text/xml; charset=utf-8')
                if m in ('PUT', 'DELETE'):
                    parsed = parse_element(body) if body else None
                    self._record(body, parsed)
                    if not self._authed():
                        return self._send(401, 'Unauthorized')
                    with LOCK:
                        el = STATE['elements'].setdefault(
                            key, {'version': 1, 'tags': {}, 'nd': []})
                        el['version'] = int(el.get('version', 1)) + 1
                        if parsed and m == 'PUT':
                            el.update(tags=parsed['tags'],
                                      lat=parsed['lat'] or el.get('lat'),
                                      lon=parsed['lon'] or el.get('lon'))
                        version = el['version']
                    return self._send(200, str(version))

            self._record(body)
            return self._send(404, f'fake-osm: no route for {m} {path}')
        except ET.ParseError as e:
            return self._send(400, f'fake-osm: bad XML: {e}')


def main():
    port = int(sys.argv[1] if len(sys.argv) > 1 else os.environ.get('FAKE_OSM_PORT', 8099))
    httpd = ThreadingHTTPServer(('0.0.0.0', port), Handler)
    print(f'fake-osm listening on :{port}', flush=True)
    httpd.serve_forever()


if __name__ == '__main__':
    main()
