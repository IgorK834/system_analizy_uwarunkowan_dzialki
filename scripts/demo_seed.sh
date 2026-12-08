#!/usr/bin/env bash
# Zasilenie danymi demonstracyjnymi (AU-014): jedna komenda daje mapę POG i podpowiedzi adresowe dla gmin demo.
# Szczegóły, pomiary i kody wyjścia: docs/operations/demo.md.
#
#   scripts/demo_seed.sh                 # uruchamia bazę i backend (jeśli trzeba) i zasila dane
#   scripts/demo_seed.sh --verify-only   # tylko kontrola przez API, bez importu
#
# Argumenty są przekazywane do `python -m app.demo_seed`. Zmienne środowiskowe (np. COMPOSE_PROJECT_NAME) działają
# jak w `docker compose`. Kod wyjścia: 0 — gotowe, 1 — błąd, 2 — błąd użycia, 3 — import niepełny (ponów polecenie).
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

if ! command -v docker >/dev/null 2>&1; then
  echo "Brak polecenia docker — zainstaluj Docker Desktop albo Docker Engine z wtyczką compose." >&2
  exit 1
fi

echo "[demo] start bazy i backendu (pierwszy build trwa kilka minut)…" >&2
docker compose up -d --build --wait db backend >&2

# `run` uruchamia zależności z profilu demo; stdout = jedna linia JSON, stderr = postęp.
exec docker compose --profile demo run --rm demo-seed python -m app.demo_seed "$@"
