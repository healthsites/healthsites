#!/bin/sh
# Wrapper for the ISOLATED test stack (project healthsites_test, services e2e-*).
# Forces its own project name/dir and ignores deployment/.env so it can never
# recreate or touch the dev stack (healthsites_* containers on localhost:2000).
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
unset COMPOSE_PROJECT_NAME COMPOSE_FILE COMPOSE_PROFILES
dc() {
  docker compose -p healthsites_test --project-directory "$HERE" \
    --env-file /dev/null -f "$HERE/docker-compose.yml" "$@"
}
# Guard: the resolved config must be ours only.
CFG="$(dc config)"
echo "$CFG" | grep -q '^name: healthsites_test$' || { echo "refusing: project is not healthsites_test" >&2; exit 1; }
if echo "$CFG" | grep -qE 'container_name:|/deployment/volumes'; then
  echo "refusing: test config references dev container names or dev volumes" >&2; exit 1
fi
for svc in $(dc config --services); do
  case "$svc" in e2e-*) ;; *) echo "refusing: non e2e- service '$svc'" >&2; exit 1;; esac
done
exec docker compose -p healthsites_test --project-directory "$HERE" \
  --env-file /dev/null -f "$HERE/docker-compose.yml" "$@"
