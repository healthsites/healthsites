"""Helpers for API contract tests: normalised golden snapshots.

A snapshot captures status, media type and the (normalised) body, so any
behavioural drift after an upgrade - a changed field, ordering, status code or
content type - shows up as a readable JSON diff. Update intentionally with
    pytest contract --snapshot-update
and commit the snapshot change on its own.
"""
import io
import json
import zipfile

import pytest
from syrupy.extensions.json import JSONSnapshotExtension

# Fields whose values legitimately change between runs.
VOLATILE_KEYS = {'csrfmiddlewaretoken', 'time'}  # 'time' = shapefile mtime


def _canonical_order(items):
    """Order lists whose server-side order is not deterministic.

    * statistic `last_update`: sorted by timestamp, but ties (same changeset
      timestamp) come back in arbitrary order -> break ties by uuid.
    * cluster lists: built from an unordered queryset -> sort by content.
    The *documented* order (newest first) is asserted separately.
    """
    if items and all(isinstance(i, dict) for i in items):
        if all('changeset_timestamp' in i for i in items):
            ordered = sorted(items, key=lambda i: (i['changeset_timestamp'] or '',
                                                   str(i.get('uuid'))), reverse=True)
            # The server takes the N newest with LIMIT: rows tied on the
            # oldest timestamp compete for the last slots arbitrarily. Keep
            # only how many slots they fill, not which rows won.
            cutoff = ordered[-1]['changeset_timestamp']
            kept = [i for i in ordered if i['changeset_timestamp'] != cutoff]
            return kept + [{'tied_at_cutoff': cutoff, 'count': len(ordered) - len(kept)}]
        if all('geom' in i and 'count' in i for i in items):
            return sorted(items, key=lambda i: json.dumps(i, sort_keys=True))
    return items


def _scrub(obj):
    if isinstance(obj, dict):
        return {k: ('<volatile>' if k in VOLATILE_KEYS else _scrub(v))
                for k, v in obj.items()}
    if isinstance(obj, list):
        return [_scrub(v) for v in _canonical_order(obj)]
    return obj


def media_type(resp):
    return (resp.headers.get('Content-Type') or '').split(';')[0].strip()


def shape(resp):
    """Deterministic, diff-friendly description of an HTTP response."""
    mt = media_type(resp)
    out = {'status': resp.status_code, 'media_type': mt}
    if resp.is_redirect:
        out['location'] = resp.headers.get('Location')
    if mt == 'application/json':
        out['body'] = _scrub(resp.json())
    elif mt == 'application/zip':
        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            out['zip_members'] = sorted(zf.namelist())
    elif mt.startswith('text/') and mt != 'text/html':
        out['body'] = resp.text
    elif mt == 'text/html' and resp.status_code >= 400 and len(resp.text) < 500:
        # Short plain error messages served as text/html (e.g. HttpResponseBadRequest).
        out['body'] = resp.text
    return out


@pytest.fixture
def snapshot_json(snapshot):
    return snapshot.use_extension(JSONSnapshotExtension)


@pytest.fixture
def snap(snapshot_json, read_only):
    """snap(resp) -> asserts the normalised response matches its snapshot.

    Snapshots are recorded against the seeded e2e stack; against any other
    (read-only) target the data differs, so only the shape is computed
    (catching non-JSON/garbled bodies) and the golden comparison is skipped.
    """
    def _snap(resp, **extra):
        data = shape(resp)
        data.update(extra)
        normalised = json.loads(json.dumps(data, sort_keys=True, default=str))
        if read_only:
            return
        assert normalised == snapshot_json
    return _snap
