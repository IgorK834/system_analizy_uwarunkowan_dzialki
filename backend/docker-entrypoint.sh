#!/bin/sh
set -eu

# #340: sekrety z plików (Docker/Compose secrets, `/run/secrets/...`) zamiast zmiennych środowiska widocznych w
# `docker inspect`. `NAZWA_FILE=/ścieżka` wczytuje zawartość pliku do `NAZWA` i ma pierwszeństwo przed `NAZWA`.
# Nieczytelny plik kończy start błędem: cichy powrót do pustej wartości oznaczałby np. losowy klucz tokenów.
for name in DATABASE_URL ACCESS_TOKEN_SECRET ACCESS_TOKEN_SECRETS ADMIN_API_KEYS GEMINI_API_KEY; do
  eval "file=\${${name}_FILE:-}"
  if [ -n "$file" ]; then
    if [ ! -r "$file" ]; then
      echo "dzialki-entrypoint: ${name}_FILE wskazuje nieczytelny plik" >&2
      exit 1
    fi
    value=$(cat "$file")
    export "$name=$value"
  fi
done

# Schemat bazy jest częścią kontraktu uruchomieniowego aplikacji. Domyślnie (RUN_MIGRATIONS=true) kontener nie
# zgłasza gotowości, dopóki wszystkie migracje nie zostaną zastosowane — pod blokadą doradczą PostgreSQL
# (`app.db.migrate`), więc równoległy start kilku kontenerów nie uruchamia dwóch migracji naraz.
# Wdrożenia z wieloma replikami uruchamiają migracje raz, w osobnej usłudze `migrate` (docker-compose.yml), a
# pozostałym kontenerom ustawiają RUN_MIGRATIONS=false (ADR-041).
if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
  python -m app.db.migrate
fi

exec "$@"
