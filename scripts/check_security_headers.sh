#!/usr/bin/env bash
# #340 (AU-403): kontrola nagłówków bezpieczeństwa i wystawienia profilu produkcyjnego (docker-compose.prod.yml).
#
#   scripts/check_security_headers.sh [opcje] https://domena[:port]
#
#   --insecure            nie weryfikuj certyfikatu (samopodpisany `tls internal` w CI i próbach lokalnych)
#   --http-url URL        sprawdź przekierowanie HTTP -> HTTPS pod tym adresem
#   --compose "KOMENDA"   polecenie `docker compose ... ` (z -p/-f), dla którego sprawdzane są publikowane porty:
#                         tylko usługa `caddy` może mieć port na hoście (backend, db i frontend — żadnego)
#   --closed-ports "P.."  porty TCP na 127.0.0.1, które muszą odmawiać połączeń (np. "8000 3000 5432")
#
# Kody wyjścia: 0 — wszystko w porządku, bez ostrzeżeń; 1 — błąd albo OSTRZEŻENIE (traktowane jak błąd, żeby CI nie
# przepuszczało osłabienia nagłówków); 2 — zły sposób użycia albo adres nieosiągalny. Linie `NOTE` to udokumentowane,
# akceptowane ograniczenia (nie wpływają na wynik).
set -uo pipefail

insecure=""
http_url=""
compose=""
closed_ports=""
base=""
while [ $# -gt 0 ]; do
  case "$1" in
    --insecure) insecure="-k" ;;
    --http-url) http_url="${2:?brak adresu}"; shift ;;
    --compose) compose="${2:?brak polecenia}"; shift ;;
    --closed-ports) closed_ports="${2:?brak portów}"; shift ;;
    -h | --help) sed -n '2,17p' "$0"; exit 0 ;;
    -*) echo "nieznana opcja: $1" >&2; exit 2 ;;
    *) base="${1%/}" ;;
  esac
  shift
done
[ -n "$base" ] || { echo "podaj adres, np. https://localhost:8443" >&2; exit 2; }

failures=0
warnings=0
noted_inline=""
ok() { echo "OK    $*"; }
fail() { echo "FAIL  $*"; failures=$((failures + 1)); }
warn() { echo "WARN  $*"; warnings=$((warnings + 1)); }
note() { echo "NOTE  $*"; }

# Nagłówki odpowiedzi (nazwy małymi literami) i kod statusu; bez śledzenia przekierowań.
fetch() { # $1 = adres, $2 = plik wyjściowy
  # shellcheck disable=SC2086
  curl -sS $insecure --max-time 30 -o /dev/null -D - "$1" | tr -d '\r' | awk '
    NR == 1 { print "status: " $2; next }
    /^HTTP\// { print "status: " $2; next }
    { i = index($0, ":"); if (i > 0) { print tolower(substr($0, 1, i - 1)) ":" substr($0, i + 1) } }
  ' >"$2"
}
hdr() { # $1 = plik, $2 = nazwa -> wartość ostatniego wystąpienia (po usunięciu spacji z brzegów)
  awk -F: -v n="$2" '$1 == n { sub(/^[^:]*:[ ]*/, ""); v = $0 } END { sub(/[ ]+$/, "", v); print v }' "$1"
}

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

check_response() { # $1 = ścieżka, $2 = oczekiwany status (puste = dowolny)
  local path="$1" expect="$2" file="$tmp/h" status hsts csp rp
  if ! fetch "$base$path" "$file" || [ ! -s "$file" ]; then
    echo "FAIL  $path: brak odpowiedzi z $base" >&2
    exit 2
  fi
  status="$(hdr "$file" status)"
  if [ -n "$expect" ]; then
    [ "$status" = "$expect" ] && ok "$path -> $status" || fail "$path -> $status (oczekiwano $expect)"
  fi

  hsts="$(hdr "$file" strict-transport-security)"
  if [ -z "$hsts" ]; then
    fail "$path: brak Strict-Transport-Security"
  else
    age="$(printf '%s' "$hsts" | sed -n 's/.*max-age=\([0-9]*\).*/\1/p')"
    if [ -z "$age" ] || [ "$age" -lt 15552000 ]; then
      fail "$path: HSTS max-age=${age:-?} < 15552000 (6 miesięcy)"
    elif ! printf '%s' "$hsts" | grep -qi includesubdomains; then
      warn "$path: HSTS bez includeSubDomains"
    elif ! printf '%s' "$hsts" | grep -qi preload; then
      warn "$path: HSTS bez preload (decyzja właściciela 2026-12-19)"
    else
      ok "$path: HSTS $hsts"
    fi
  fi

  [ "$(hdr "$file" x-content-type-options | tr 'A-Z' 'a-z')" = "nosniff" ] \
    && ok "$path: X-Content-Type-Options nosniff" || fail "$path: brak X-Content-Type-Options: nosniff"

  rp="$(hdr "$file" referrer-policy | tr 'A-Z' 'a-z')"
  case "$rp" in
    "") fail "$path: brak Referrer-Policy" ;;
    no-referrer | same-origin | strict-origin | strict-origin-when-cross-origin | origin | origin-when-cross-origin)
      ok "$path: Referrer-Policy $rp" ;;
    *) fail "$path: Referrer-Policy $rp ujawnia pełny adres" ;;
  esac

  case "$(hdr "$file" x-frame-options | tr 'a-z' 'A-Z')" in
    DENY | SAMEORIGIN) ok "$path: X-Frame-Options" ;;
    *) warn "$path: brak X-Frame-Options DENY/SAMEORIGIN (starsze przeglądarki)" ;;
  esac

  [ -n "$(hdr "$file" permissions-policy)" ] && ok "$path: Permissions-Policy" || warn "$path: brak Permissions-Policy"
  [ -n "$(hdr "$file" cross-origin-opener-policy)" ] \
    && ok "$path: Cross-Origin-Opener-Policy" || warn "$path: brak Cross-Origin-Opener-Policy"

  csp="$(hdr "$file" content-security-policy)"
  if [ -z "$csp" ]; then
    fail "$path: brak Content-Security-Policy"
  else
    for need in "default-src" "object-src 'none'" "base-uri" "frame-ancestors 'none'" "form-action"; do
      printf '%s' "$csp" | grep -qF "$need" || fail "$path: CSP bez '$need'"
    done
    printf '%s' "$csp" | grep -qF "unsafe-eval" && fail "$path: CSP zawiera 'unsafe-eval'"
    # Dopuszczone źródła: bez wildcardów i bez nieszyfrowanego http:.
    if printf '%s' "$csp" | grep -Eq "(^|[ ;])\*([ ;]|$)|[ ]http:([ ;]|$)|[ ]https:([ ;]|$)|http://"; then
      fail "$path: CSP dopuszcza źródło wildcard/http:/https:"
    fi
    # #343: profil produkcyjny nie ma żadnych źródeł zewnętrznych (kafle podkładu idą przez proxy backendu), więc w CSP
    # nie może być żadnego hosta (https://host, host:port, *.domena) — w szczególności tile.openstreetmap.org.
    external="$(printf '%s' "$csp" | grep -Eo "https://[^ ;]+|wss?://[^ ;]+|[a-z0-9-]+(\.[a-z0-9-]+)+(:[0-9]+)?(/[^ ;]*)?" | sort -u | tr '\n' ' ')"
    if [ -n "$external" ]; then
      fail "$path: CSP dopuszcza zewnętrzne źródła: $external"
    fi
    if printf '%s' "$csp" | tr ';' '\n' | grep -E "^ *script-src" | grep -qF "unsafe-inline"; then
      if [ -z "$noted_inline" ]; then
        note "script-src 'unsafe-inline' (skrypty rozruchowe Next.js bez nonce; akceptowane, docs/operations/deployment.md)"
        noted_inline=1
      fi
    fi
  fi

  server="$(hdr "$file" server)"
  if printf '%s' "$server" | grep -Eq '[0-9]'; then warn "$path: nagłówek Server ujawnia wersję ($server)"; fi
  [ -z "$server" ] || note "$path: Server: $server"
  [ -z "$(hdr "$file" x-powered-by)" ] && ok "$path: bez X-Powered-By" || warn "$path: X-Powered-By ujawnia technologię"
}

echo "== Nagłówki: $base"
check_response "/" 200
check_response "/health/ready" 200
check_response "/api/v1/nie-istnieje" 404
check_response "/nie-istnieje" 404

echo "== Dokumentacja API wyłączona"
for path in /docs /redoc /openapi.json /docs/oauth2-redirect; do
  check_response "$path" 404
done

if [ -n "$http_url" ]; then
  echo "== HTTP -> HTTPS: $http_url"
  # shellcheck disable=SC2086
  code="$(curl -sS --max-time 30 -o /dev/null -w '%{http_code} %{redirect_url}' "$http_url/")"
  case "$code" in
    30[1278]\ https://*) ok "przekierowanie: $code" ;;
    *) fail "HTTP nie przekierowuje na HTTPS: $code" ;;
  esac
fi

if [ -n "$compose" ]; then
  echo "== Porty publikowane na hoście ($compose)"
  # shellcheck disable=SC2086
  published="$($compose ps --format json 2>/dev/null | python3 -c '
import json, sys
text = sys.stdin.read().strip()
rows = [json.loads(line) for line in text.splitlines() if line.strip()] if text.startswith("{") else json.loads(text or "[]")
for row in rows:
    for port in row.get("Publishers") or []:
        if port.get("PublishedPort"):
            print(row.get("Service", "?"), port["PublishedPort"])
')"
  if [ -z "$published" ]; then
    fail "nie odczytano żadnych opublikowanych portów (stos nie działa?)"
  else
    echo "$published" | sed 's/^/      /'
    other="$(echo "$published" | awk '$1 != "caddy"')"
    [ -z "$other" ] && ok "porty na hoście ma wyłącznie caddy" || fail "porty na hoście poza caddy: $(echo "$other" | tr '\n' ';')"
  fi
fi

if [ -n "$compose" ]; then
  echo "== Dokumentacja backendu wprost (z sieci Docker, z pominięciem proxy)"
  for path in /docs /redoc /openapi.json; do
    # shellcheck disable=SC2086
    code="$($compose exec -T backend python -c "
import urllib.error, urllib.request
try:
    print(urllib.request.urlopen('http://localhost:8000$path', timeout=5).status)
except urllib.error.HTTPError as error:
    print(error.code)
" 2>/dev/null)"
    [ "$code" = "404" ] && ok "backend $path -> 404" || fail "backend $path -> ${code:-brak odpowiedzi} (oczekiwano 404)"
  done
fi

for port in $closed_ports; do
  if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
    fail "127.0.0.1:$port przyjmuje połączenia (powinien być zamknięty)"
  else
    ok "127.0.0.1:$port zamknięty"
  fi
done

echo "== Wynik: błędy=$failures ostrzeżenia=$warnings"
[ "$failures" -eq 0 ] && [ "$warnings" -eq 0 ]
