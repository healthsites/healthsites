"""Create deterministic test users and API keys in the TEST stack.

Executed inside the test django container:
    python manage.py shell < /home/web/tests/fixtures/create_actors.py
Refuses to run unless DJANGO_SETTINGS_MODULE is core.settings.e2e, so it
can never write throwaway credentials into a dev/prod database.
"""
import json
import os

from django.conf import settings
from django.contrib.auth.models import User

from api.models.user_api_key import ApiKeyAccess, UserApiKey

assert os.environ.get('DJANGO_SETTINGS_MODULE') == 'core.settings.e2e', (
    'create_actors.py must only run against the isolated e2e stack'
)
assert getattr(settings, 'E2E_STACK', False)
assert os.environ.get('DATABASE_HOST', '').startswith('e2e-')

TESTS_DIR = os.environ.get('E2E_TESTS_DIR', '/home/web/tests')
with open(os.path.join(TESTS_DIR, 'fixtures', 'actors.json')) as fh:
    ACTORS = json.load(fh)

users = {}
for role, spec in ACTORS['users'].items():
    user, _ = User.objects.update_or_create(
        username=spec['username'],
        defaults=dict(
            email=spec['email'],
            is_superuser=spec['is_superuser'],
            is_staff=spec['is_staff'],
            is_active=True,
        ),
    )
    if spec['password']:
        user.set_password(spec['password'])
    else:
        user.set_unusable_password()
    user.save()
    users[role] = user

# The OSM user is linked to the fake OSM via a social-auth association holding
# the fake bearer token, so API-key writes can push changesets to the fake.
from social_django.models import UserSocialAuth  # noqa: E402

UserSocialAuth.objects.update_or_create(
    provider=settings.DEFAULT_PROVIDER,
    uid=str(ACTORS['osm_profile']['id']),
    defaults=dict(
        user=users['osm_user'],
        extra_data={
            'id': ACTORS['osm_profile']['id'],
            'access_token': 'e2e-fake-osm-token',
            'token_type': 'Bearer',
        },
    ),
)

ApiKeyAccess.objects.all().delete()
for name, spec in ACTORS['api_keys'].items():
    UserApiKey.objects.update_or_create(
        api_key=spec['key'],
        defaults=dict(
            user=users[spec['user']],
            is_active=spec['is_active'],
            allow_write=spec['allow_write'],
            max_request_per_day=spec['max_request_per_day'],
        ),
    )

print('actors ok:', sorted(u.username for u in users.values()))
