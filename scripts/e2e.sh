#!/bin/sh
# BK-701 (AU-310): jedno polecenie uruchamia E2E w przeglądarce na pełnym stosie bez internetu
# (PostGIS + backend z zamrożonymi źródłami + frontend + Playwright) i zwraca status testów.
#
#   scripts/e2e.sh                      # wszystkie scenariusze
#   E2E_ARGS='-g adres' scripts/e2e.sh  # wybrane scenariusze
#   E2E_ARGS='--repeat-each=3' scripts/e2e.sh
#   E2E_ARGS=--update-snapshots scripts/e2e.sh   # odnowienie wzorców zrzutów (frontend/e2e/__screenshots__)
#
# Sprząta wyłącznie własny projekt Compose (`dzialki-e2e`, domyślnie): kontenery, sieć i wolumeny stosu E2E; nie dotyka
# stosu deweloperskiego ani cudzych zasobów. Artefakty awarii (ślady, zrzuty, raport, logi) trafiają do
# frontend/e2e-artifacts/. Nie czyta pliku .env.
set -u

cd "$(dirname "$0")/.."
PROJECT="${E2E_PROJECT:-dzialki-e2e}"
compose() {
  docker compose -p "$PROJECT" --env-file /dev/null -f docker-compose.e2e.yml "$@"
}

mkdir -p frontend/e2e-artifacts

cleanup() {
  compose down -v --remove-orphans >/dev/null 2>&1
}
trap 'cleanup; exit 130' INT TERM

# Czysty start: pozostałości po przerwanym przebiegu własnego projektu.
cleanup

if ! compose up -d --build --wait frontend; then
  echo "E2E: stos nie wystartował (db, backend, frontend)." >&2
  compose logs --no-color > frontend/e2e-artifacts/stack.log 2>&1
  cleanup
  exit 1
fi

compose run --rm e2e
status=$?

if [ "$status" -ne 0 ]; then
  compose logs --no-color backend frontend > frontend/e2e-artifacts/stack.log 2>&1
fi
cleanup
exit "$status"
