#!/usr/bin/env bash
# #340: tworzy brakujące pliki sekretów profilu produkcyjnego (docker-compose.prod.yml) w katalogu SECRETS_DIR
# (domyślnie ./secrets). Istniejących plików NIE nadpisuje (rotacja sekretu jest decyzją operatora).
#
#   scripts/prod-secrets-init.sh [katalog]
#
# Pliki: db_password (hasło PostgreSQL), database_url (adres bazy z tym hasłem), access_token_secrets (`kid:sekret`,
# podpisy tokenów dostępu). Ustaw ADMIN_API_KEYS i GEMINI_API_KEY w środowisku albo dodaj pliki i zmienne `*_FILE`.
# Uprawnienia 0444 w katalogu 0700: kontenery działają jako nieuprzywilejowani użytkownicy i muszą móc odczytać
# zamontowany plik; dostęp z hosta ogranicza katalog.
set -euo pipefail

dir="${1:-${SECRETS_DIR:-./secrets}}"
db_user="${POSTGRES_USER:-app}"
db_name="${POSTGRES_DB:-dzialki}"

umask 077
mkdir -p "$dir"
chmod 700 "$dir"

create() {
  local file="$dir/$1" value="$2"
  if [ -e "$file" ]; then
    echo "pominięto (istnieje): $file"
    return
  fi
  printf '%s\n' "$value" >"$file"
  chmod 444 "$file"
  echo "utworzono: $file"
}

# db_password i database_url zawierają to samo hasło: tworzone razem albo wcale.
if [ -e "$dir/db_password" ] || [ -e "$dir/database_url" ]; then
  if [ ! -e "$dir/db_password" ] || [ ! -e "$dir/database_url" ]; then
    echo "BŁĄD: istnieje tylko jeden z plików db_password / database_url w $dir; usuń go albo uzupełnij ręcznie." >&2
    exit 1
  fi
else
  password="$(openssl rand -hex 24)" # szesnastkowe, więc bez kodowania w adresie URL
  create db_password "$password"
  create database_url "postgresql+psycopg2://${db_user}:${password}@db:5432/${db_name}"
fi
create access_token_secrets "k1:$(openssl rand -hex 32)"
