#!/bin/sh
set -eu

# Schemat bazy jest częścią kontraktu uruchomieniowego aplikacji. Domyślnie (RUN_MIGRATIONS=true) kontener nie
# zgłasza gotowości, dopóki wszystkie migracje nie zostaną zastosowane — pod blokadą doradczą PostgreSQL
# (`app.db.migrate`), więc równoległy start kilku kontenerów nie uruchamia dwóch migracji naraz.
# Wdrożenia z wieloma replikami uruchamiają migracje raz, w osobnej usłudze `migrate` (docker-compose.yml), a
# pozostałym kontenerom ustawiają RUN_MIGRATIONS=false (ADR-041).
if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
  python -m app.db.migrate
fi

exec "$@"
