#!/bin/sh
# Instalator zadań cyklicznych parsera MPZP do crontab bieżącego użytkownika (szablon: deploy/cron/dzialki-mpzp.cron).
# Domyślnie TYLKO pokazuje, co zostałoby wpisane. Zmiana crontab wymaga jawnego --apply; --remove usuwa wcześniej wpisany blok.
#   scripts/install_mpzp_cron.sh [--apply|--remove] [--log-dir /var/log/dzialki]
# Blok jest oznaczony znacznikami BEGIN/END i podmieniany w całości (instalacja jest idempotentna).
set -eu
REPO=$(cd "$(dirname "$0")/.." && pwd)
LOG_DIR="$REPO/logs/cron"
MODE=show
while [ $# -gt 0 ]; do
  case "$1" in
    --apply) MODE=apply ;;
    --remove) MODE=remove ;;
    --log-dir) LOG_DIR="$2"; shift ;;
    *) echo "nieznany argument: $1" >&2; exit 2 ;;
  esac
  shift
done
BEGIN="# BEGIN dzialki-mpzp"
END="# END dzialki-mpzp"
BLOCK=$(printf '%s\n' "$BEGIN"; sed -e "s|@REPO@|$REPO|g" -e "s|@LOG@|$LOG_DIR|g" "$REPO/deploy/cron/dzialki-mpzp.cron"; printf '%s\n' "$END")
CURRENT=$(crontab -l 2>/dev/null || true)
WITHOUT=$(printf '%s\n' "$CURRENT" | awk -v b="$BEGIN" -v e="$END" '$0==b{skip=1;next} $0==e{skip=0;next} !skip')
case "$MODE" in
  show)
    printf '%s\n' "$BLOCK"
    echo "--- (podgląd; nic nie zmieniono — użyj --apply, aby wpisać do crontab)" >&2 ;;
  apply)
    mkdir -p "$LOG_DIR"
    printf '%s\n%s\n' "$WITHOUT" "$BLOCK" | sed '/^$/N;/^\n$/D' | crontab -
    echo "wpisano blok dzialki-mpzp do crontab; logi: $LOG_DIR" ;;
  remove)
    printf '%s\n' "$WITHOUT" | crontab -
    echo "usunięto blok dzialki-mpzp z crontab" ;;
esac
