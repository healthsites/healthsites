"""JSON Schemas for API responses.

Deliberately describe the *contract* clients rely on (required keys, types),
not every value: snapshots pin values, schemas pin shape. When swapping the
backend these are the minimum a replacement must satisfy.
"""

POINT = {
    'type': 'object',
    'required': ['type', 'coordinates'],
    'properties': {
        'type': {'const': 'Point'},
        'coordinates': {'type': 'array', 'items': {'type': 'number'},
                        'minItems': 2, 'maxItems': 2},
    },
}

FACILITY = {
    'type': 'object',
    'required': ['attributes', 'centroid', 'osm_id', 'osm_type', 'completeness'],
    'properties': {
        'attributes': {
            'type': 'object',
            'required': ['uuid', 'changeset_id', 'changeset_version',
                         'changeset_timestamp', 'changeset_user'],
            'properties': {
                'uuid': {'type': 'string', 'pattern': '^[0-9a-f]{32}$'},
                'amenity': {'type': 'string'},
                'name': {'type': 'string'},
            },
        },
        'centroid': POINT,
        'osm_id': {'type': 'integer'},
        'osm_type': {'enum': ['node', 'way', 'relation']},
        'completeness': {'type': 'number', 'minimum': 0, 'maximum': 100},
    },
}

FACILITY_LIST = {'type': 'array', 'items': FACILITY}

GEOJSON_FC = {
    'type': 'object',
    'required': ['type', 'features'],
    'properties': {
        'type': {'const': 'FeatureCollection'},
        'features': {
            'type': 'array',
            'items': {
                'type': 'object',
                'required': ['type', 'geometry', 'properties'],
                'properties': {
                    'type': {'const': 'Feature'},
                    'geometry': {
                        'type': 'object',
                        'required': ['type', 'coordinates'],
                        'properties': {
                            'type': {'enum': ['Point', 'LineString', 'Polygon',
                                              'MultiPolygon']},
                            'coordinates': {'type': 'array'},
                        },
                    },
                    'properties': {'type': 'object'},
                },
            },
        },
    },
}

_NUMBERS = {'type': 'object', 'additionalProperties': {'type': 'integer'}}
_LAST_UPDATE = {
    'type': 'array',
    'items': {'type': 'object', 'required': ['uuid', 'osm_id', 'osm_type']},
}

STATISTIC_V3 = {
    'type': 'object',
    'required': ['numbers', 'last_update'],
    'properties': {'numbers': _NUMBERS, 'last_update': _LAST_UPDATE},
}

STATISTIC_PUBLIC = {
    'type': 'object',
    'required': ['localities', 'numbers', 'last_update'],
    'properties': {'localities': {'type': 'integer'}, 'numbers': _NUMBERS,
                   'last_update': _LAST_UPDATE},
}

AUTOCOMPLETE = {
    'type': 'array',
    'items': {'type': 'object', 'required': ['label', 'id'],
              'properties': {'label': {'type': 'string'}}},
}

CLUSTER = {
    'type': 'array',
    'items': {
        'type': 'object',
        'required': ['geom', 'count'],
        'properties': {
            'geom': {'type': 'array', 'minItems': 2, 'maxItems': 2},
            'count': {'type': 'integer', 'minimum': 1},
        },
    },
}

GEONAME = {
    'type': 'object',
    'required': ['northeast', 'southwest'],
    'properties': {
        'northeast': {'type': 'object', 'required': ['lat', 'lng']},
        'southwest': {'type': 'object', 'required': ['lat', 'lng']},
    },
}
