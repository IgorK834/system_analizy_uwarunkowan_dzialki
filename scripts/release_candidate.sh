#!/usr/bin/env bash
# Przygotowanie release candidate (#357, BK-705/706): sprawdza dowody i tworzy raport wydania poza gitem.
#
#   scripts/release_candidate.sh [--out KATALOG] [--log PLIK ...] [--images] [--allow-dirty]
#
# Skrypt NIE tworzy tagu, wydania ani niczego w GitHubie i niczego nie commituje. Na końcu drukuje polecenia,
# które właściciel może wykonać sam (procedura: docs/evidence/RELEASE_PROCEDURE.md). Wymaga tylko Pythona 3.11+ i gita.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT=""
ALLOW_DIRTY=0
BUNDLE_ARGS=()

while [ "$#" -gt 0 ]; do
  case "$1" in
    --out) OUT="${2:?brak wartości dla --out}"; shift 2 ;;
    --log) BUNDLE_ARGS+=(--log "${2:?brak wartości dla --log}"); shift 2 ;;
    --images) BUNDLE_ARGS+=(--images); shift ;;
    --allow-dirty) ALLOW_DIRTY=1; shift ;;
    -h|--help) sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Nieznany argument: $1" >&2; exit 2 ;;
  esac
done

cd "$ROOT"
if [ -z "$OUT" ]; then
  OUT="$(mktemp -d "${TMPDIR:-/tmp}/release-evidence.XXXXXX")"
fi

DIRTY="$(git status --porcelain 2>/dev/null || true)"
if [ -n "$DIRTY" ] && [ "$ALLOW_DIRTY" -ne 1 ]; then
  echo "Drzewo robocze nie jest czyste; raport wydania opisywałby kod, którego nie ma w żadnym commicie." >&2
  echo "Zatwierdź zmiany albo użyj --allow-dirty (raport zapisze pole dirty=true)." >&2
  exit 1
fi

echo "== 1/2 Weryfikacja dowodów (skróty, indeks, przypięte obrazy)"
python3 backend/scripts/evidence_pack.py verify --strict

echo "== 2/2 Raport wydania -> $OUT"
python3 backend/scripts/evidence_pack.py bundle --out "$OUT" ${BUNDLE_ARGS[@]+"${BUNDLE_ARGS[@]}"}

COMMIT="$(git rev-parse HEAD)"
cat <<EOF

Gotowe. Skrypt nie utworzył tagu ani wydania.
  commit:  $COMMIT
  raport:  $OUT/release-evidence.md  (oraz release-evidence.json)

Kroki dla właściciela (po zielonym CI na tym commicie; numer wersji i termin to Twoja decyzja):
  git tag -a <wersja> -m "Release candidate" $COMMIT
  git push origin <wersja>
  gh release create <wersja> --prerelease --notes-file docs/evidence/RELEASE_NOTES_DRAFT.md "$OUT/release-evidence.json" "$OUT/release-evidence.md"
EOF
