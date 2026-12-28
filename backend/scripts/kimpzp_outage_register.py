"""Rejestr awarii usług KIMPZP per gmina, zasilany wynikiem tygodniowego live smoke (Task 28.9, #378).

Wejście: raport JSON ``live_smoke_corpus.py`` (``kind=live-smoke``, ``schema_version`` 1.x) i poprzedni rejestr.
Wyjście: nowy rejestr (JSON) oraz podsumowanie Markdown (``GITHUB_STEP_SUMMARY``) z listą gmin, których awaria
trwa dłużej niż 14 dni — kandydatów do zgłoszenia, które wysyła właściciel (``docs/operations/kimpzp-outages.md``).

Zasady:

* gmina = TERC (6 cyfr TERYT + cyfra rodzaju gminy z identyfikatora działki, np. ``146510_8.…`` -> ``1465108``);
* awaria gminy w przebiegu = którakolwiek działka tej gminy ma kod awarii usługi KIMPZP (``FAILURE_CODES``) albo
  status rozpoznania ``unavailable``/``unknown``; ``KIMPZP_NO_RESULT_UNVERIFIED`` (Warszawa: „brak wyniku” usługi
  zbiorczej) jest awarią, nie „brakiem planu”;
* udany odczyt = status ``available``/``no_match`` bez kodu awarii u żadnej działki gminy — zeruje licznik;
* awaria samej usługi krajowej (``KIMPZP_NATIONAL_SERVICE_ERROR`` bez kodu wskazującego usługę gminną) nic nie zmienia: nie jest
  awarią gminy ani udanym odczytem;
* działka bez odpowiedzi (5xx, transport, 4xx) i status ``no_coverage`` nic nie zmieniają (awaria zbioru smoke
  to nie „brak awarii” ani „brak planu”);
* rejestr przechowuje wyłącznie fakty nieosobowe: TERC, kody, daty, liczniki — bez treści odpowiedzi usług;
* błąd skryptu (uszkodzony rejestr, pusty wynik, zmiana schematu) nigdy nie daje „brak awarii”: podsumowanie
  mówi wprost „rejestr niedostępny”, rejestru wynikowego się nie zapisuje, kod wyjścia != 0; skrypt nie wpływa
  na kod wyjścia samego smoke (osobny krok workflow).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any, Final

REGISTER_KIND: Final[str] = "kimpzp-outage-register"
REGISTER_SCHEMA_VERSION: Final[str] = "1.0"
SMOKE_KIND: Final[str] = "live-smoke"
SMOKE_SCHEMA_MAJOR: Final[str] = "1"
REPORT_THRESHOLD_DAYS: Final[int] = 14

EXIT_OK: Final[int] = 0
EXIT_ERROR: Final[int] = 2

# Kody kanału ``kimpzp`` oznaczające awarię usługi (nie „brak planu”), od najważniejszego.
FAILURE_CODES: Final[tuple[str, ...]] = (
    "KIMPZP_SERVICE_ERROR",
    "KIMPZP_NO_RESULT_UNVERIFIED",
    "KIMPZP_PARTIAL_SERVICE_ERROR",
    "KIMPZP_UNRECOGNIZED_RESPONSE",
    "KIMPZP_EMPTY_RESPONSE",
    "MPZP_DISCOVERY_UNAVAILABLE",
)
NATIONAL_FAILURE_CODE: Final[str] = "KIMPZP_NATIONAL_SERVICE_ERROR"
# Kody, które mówią coś o odpowiedzi usługi gminnej — obok awarii krajowej nadal świadczą o awarii gminy.
_MUNICIPAL_EVIDENCE_CODES: Final[frozenset[str]] = frozenset(
    {"KIMPZP_MUNICIPAL_SERVICE_ERROR", "KIMPZP_NO_RESULT_UNVERIFIED", "KIMPZP_UNRECOGNIZED_RESPONSE", "KIMPZP_EMPTY_RESPONSE"}
)
FALLBACK_UNAVAILABLE_CODE: Final[str] = "KIMPZP_STATUS_UNAVAILABLE"
FALLBACK_UNKNOWN_CODE: Final[str] = "KIMPZP_STATUS_UNKNOWN"
_READ_OK_STATUSES: Final[frozenset[str]] = frozenset({"available", "no_match"})

_PARCEL_TERC = re.compile(r"^(\d{6})_(\d)\.")
_CASE_TERC = re.compile(r"(?:^|-)(\d{6})-(\d)-")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class RegisterError(Exception):
    """Błąd wejścia lub rejestru; w CLI zamieniany na jawne podsumowanie „rejestr niedostępny”."""


# ---------------------------------------------------------------- daty i rejestr


def _parse_date(value: object, what: str) -> date:
    if not isinstance(value, str) or not _ISO_DATE.match(value):
        raise RegisterError(f"{what}: oczekiwano daty RRRR-MM-DD, jest {value!r}.")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise RegisterError(f"{what}: nieprawidłowa data {value!r}.") from exc


def empty_register() -> dict[str, Any]:
    return {
        "kind": REGISTER_KIND,
        "schema_version": REGISTER_SCHEMA_VERSION,
        "threshold_days": REPORT_THRESHOLD_DAYS,
        "last_run": None,
        "gminas": {},
    }


def validate_register(data: object) -> dict[str, Any]:
    """Ścisła walidacja rejestru; każde odstępstwo to ``RegisterError`` (nigdy ciche „puste”)."""
    if not isinstance(data, dict):
        raise RegisterError("Rejestr nie jest obiektem JSON.")
    if data.get("kind") != REGISTER_KIND:
        raise RegisterError(f"Rejestr: nieznany 'kind' {data.get('kind')!r}.")
    version = data.get("schema_version")
    if not isinstance(version, str) or version.split(".")[0] != REGISTER_SCHEMA_VERSION.split(".")[0]:
        raise RegisterError(f"Rejestr: nieobsługiwana schema_version {version!r}.")
    last_run = data.get("last_run")
    if last_run is not None:
        if not isinstance(last_run, dict):
            raise RegisterError("Rejestr: 'last_run' nie jest obiektem.")
        _parse_date(last_run.get("run_date"), "Rejestr: last_run.run_date")
        run_id = last_run.get("run_id")
        if run_id is not None and not isinstance(run_id, str):
            raise RegisterError("Rejestr: last_run.run_id nie jest tekstem.")
    gminas = data.get("gminas")
    if not isinstance(gminas, dict):
        raise RegisterError("Rejestr: 'gminas' nie jest obiektem.")
    for terc, entry in gminas.items():
        if not re.fullmatch(r"\d{7}", str(terc)):
            raise RegisterError(f"Rejestr: nieprawidłowy TERC {terc!r}.")
        if not isinstance(entry, dict):
            raise RegisterError(f"Rejestr: wpis {terc} nie jest obiektem.")
        runs = entry.get("consecutive_runs")
        if not isinstance(runs, int) or isinstance(runs, bool) or runs < 0:
            raise RegisterError(f"Rejestr: wpis {terc}: consecutive_runs musi być liczbą >= 0.")
        if not isinstance(entry.get("code"), str) or not entry["code"]:
            raise RegisterError(f"Rejestr: wpis {terc}: brak kodu awarii.")
        codes = entry.get("codes")
        if not isinstance(codes, list) or not all(isinstance(c, str) for c in codes):
            raise RegisterError(f"Rejestr: wpis {terc}: 'codes' musi być listą tekstów.")
        _parse_date(entry.get("last_seen"), f"Rejestr: wpis {terc}: last_seen")
        if runs > 0:
            _parse_date(entry.get("first_seen"), f"Rejestr: wpis {terc}: first_seen")
        elif entry.get("first_seen") is not None:
            raise RegisterError(f"Rejestr: wpis {terc}: zerowy licznik wymaga first_seen=null.")
        if entry.get("last_success") is not None:
            _parse_date(entry["last_success"], f"Rejestr: wpis {terc}: last_success")
    return data


def load_register(path: Path, *, init: bool = False) -> dict[str, Any]:
    if not path.exists():
        if init:
            return empty_register()
        raise RegisterError(f"Brak pliku rejestru {path} (nowy rejestr tworzy się jawnie flagą --init).")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RegisterError(f"Nie można odczytać rejestru {path}: {exc}") from exc
    return validate_register(data)


# ---------------------------------------------------------------- obserwacje z raportu smoke


def terc_of_case(case: Mapping[str, Any]) -> str | None:
    """TERC (7 cyfr) z identyfikatora działki, a w razie braku z ``case_id`` (``real-009-246101-1-…``)."""
    parcel = case.get("parcel_identifier")
    if isinstance(parcel, str) and (match := _PARCEL_TERC.match(parcel)):
        return match.group(1) + match.group(2)
    case_id = case.get("case_id")
    if isinstance(case_id, str) and (match := _CASE_TERC.search(case_id)):
        return match.group(1) + match.group(2)
    return None


def _kimpzp_codes(case: Mapping[str, Any]) -> set[str]:
    codes: set[str] = set()
    channels = case.get("mpzp_channel_codes")
    if isinstance(channels, list):
        for item in channels:
            if isinstance(item, str) and item.startswith("kimpzp:"):
                codes.add(item.split(":", 1)[1])
    warnings = case.get("warning_codes")  # starsze raporty nie mają mpzp_channel_codes
    if isinstance(warnings, list):
        codes.update(c for c in warnings if isinstance(c, str) and c in FAILURE_CODES)
    return codes & set(FAILURE_CODES)


def _only_national_failure(case: Mapping[str, Any]) -> bool:
    channels = case.get("mpzp_channel_codes")
    if not isinstance(channels, list):
        return False
    codes = {item.split(":", 1)[1] for item in channels if isinstance(item, str) and item.startswith("kimpzp:")}
    return NATIONAL_FAILURE_CODE in codes and not codes & _MUNICIPAL_EVIDENCE_CODES


def classify_case(case: Mapping[str, Any]) -> tuple[str, set[str]]:
    """``failed`` | ``ok`` | ``unobserved`` (+ kody awarii) dla jednej działki."""
    status = case.get("http_status")
    if not isinstance(status, int) or status >= 400 or case.get("body_valid") is False:
        return "unobserved", set()  # brak odpowiedzi/błąd analizy to awaria zbioru smoke, nie stan KIMPZP
    if _only_national_failure(case):
        return "unobserved", set()
    discovery = case.get("mpzp_discovery_status")
    codes = _kimpzp_codes(case)
    if codes:
        return "failed", codes
    if discovery == "unavailable":
        return "failed", {FALLBACK_UNAVAILABLE_CODE}
    if discovery == "unknown":
        return "failed", {FALLBACK_UNKNOWN_CODE}
    if discovery in _READ_OK_STATUSES:
        return "ok", set()
    return "unobserved", set()  # no_coverage, brak pola


def primary_code(codes: Sequence[str]) -> str:
    for code in FAILURE_CODES:
        if code in codes:
            return code
    return sorted(codes)[0]


def extract_observations(smoke: object) -> tuple[date, dict[str, dict[str, Any]], dict[str, int]]:
    """(data przebiegu, TERC -> {state, codes}, statystyki). Zmiana schematu/pusty wynik -> ``RegisterError``."""
    if not isinstance(smoke, dict):
        raise RegisterError("Raport smoke nie jest obiektem JSON.")
    if smoke.get("kind") != SMOKE_KIND:
        raise RegisterError(f"Raport smoke: nieoczekiwany 'kind' {smoke.get('kind')!r} (zmiana schematu?).")
    version = smoke.get("schema_version")
    if not isinstance(version, str) or version.split(".")[0] != SMOKE_SCHEMA_MAJOR:
        raise RegisterError(f"Raport smoke: nieobsługiwana schema_version {version!r} (zmiana schematu?).")
    metadata = smoke.get("metadata")
    if not isinstance(metadata, dict):
        raise RegisterError("Raport smoke: brak 'metadata'.")
    run_date = _parse_date(metadata.get("run_date"), "Raport smoke: metadata.run_date")
    cases = smoke.get("cases")
    if not isinstance(cases, list) or not cases:
        raise RegisterError("Raport smoke: pusta lista 'cases' (pusty wynik).")
    dict_cases = [case for case in cases if isinstance(case, dict)]
    if len(dict_cases) != len(cases) or not any("mpzp_discovery_status" in case for case in dict_cases):
        raise RegisterError("Raport smoke: brak pola 'mpzp_discovery_status' w działkach (zmiana schematu?).")

    per_gmina: dict[str, dict[str, Any]] = {}
    stats = {"cases": len(dict_cases), "unobserved_cases": 0, "unparsed_cases": 0}
    for case in dict_cases:
        state, codes = classify_case(case)
        if state == "unobserved":
            stats["unobserved_cases"] += 1
        terc = terc_of_case(case)
        if terc is None:
            stats["unparsed_cases"] += 1
            continue
        slot = per_gmina.setdefault(terc, {"state": "unobserved", "codes": set()})
        if state == "failed":
            slot["state"] = "failed"  # awaria jednej działki gminy wystarcza (nie maskujemy jej sukcesem innej)
            slot["codes"] |= codes
        elif state == "ok" and slot["state"] == "unobserved":
            slot["state"] = "ok"
    observed = {t: {"state": s["state"], "codes": sorted(s["codes"])} for t, s in per_gmina.items() if s["state"] != "unobserved"}
    if not observed:
        raise RegisterError("Raport smoke: żadna gmina nie ma obserwacji KIMPZP (brak odpowiedzi lub pusty wynik).")
    return run_date, observed, stats


# ---------------------------------------------------------------- aktualizacja


def apply_run(
    register: Mapping[str, Any],
    run_date: date,
    observations: Mapping[str, Mapping[str, Any]],
    *,
    run_id: str | None = None,
) -> tuple[dict[str, Any], bool]:
    """Nowy rejestr po przebiegu. Drugi element: ``False`` gdy ten ``run_id`` był już zastosowany (idempotencja)."""
    validate_register(register)
    result = json.loads(json.dumps(register))
    last = result["last_run"]
    if last is not None:
        if run_id and last.get("run_id") == run_id:
            return result, False
        if run_date < date.fromisoformat(last["run_date"]):
            raise RegisterError(
                f"Przebieg z {run_date} jest starszy niż ostatni zastosowany ({last['run_date']}) — kolejność przebiegów."
            )
    stamp = run_date.isoformat()
    gminas = result["gminas"]
    for terc, observation in observations.items():
        entry = gminas.get(terc)
        if observation["state"] == "failed":
            codes = sorted(observation["codes"])
            streak = entry is not None and entry["consecutive_runs"] > 0
            gminas[terc] = {
                "code": primary_code(codes),
                "codes": codes,
                "first_seen": entry["first_seen"] if streak else stamp,
                "last_seen": stamp,
                "consecutive_runs": entry["consecutive_runs"] + 1 if streak else 1,
                "last_success": entry.get("last_success") if entry else None,
            }
        elif observation["state"] == "ok" and entry is not None:
            entry["consecutive_runs"] = 0
            entry["first_seen"] = None
            entry["last_success"] = stamp
    result["last_run"] = {"run_id": run_id, "run_date": stamp, "observed_gminas": len(observations)}
    return result, True


def outage_days(entry: Mapping[str, Any], as_of: date) -> int:
    return (as_of - date.fromisoformat(entry["first_seen"])).days


def report_candidates(register: Mapping[str, Any], as_of: date, threshold_days: int = REPORT_THRESHOLD_DAYS) -> list[str]:
    """TERC gmin z trwającą awarią dłuższą niż ``threshold_days`` (ściśle: 14 dni = jeszcze nie, 15 = tak)."""
    return sorted(
        terc
        for terc, entry in register["gminas"].items()
        if entry["consecutive_runs"] > 0 and outage_days(entry, as_of) > threshold_days
    )


# ---------------------------------------------------------------- raport


def render_summary(
    register: Mapping[str, Any],
    as_of: date,
    *,
    stats: Mapping[str, int] | None = None,
    already_applied: bool = False,
) -> str:
    active = {t: e for t, e in register["gminas"].items() if e["consecutive_runs"] > 0}
    candidates = report_candidates(register, as_of)
    lines = [f"## Rejestr awarii usług KIMPZP (stan na {as_of.isoformat()})", ""]
    if already_applied:
        lines += ["Ten przebieg był już zastosowany w rejestrze — bez zmian.", ""]
    last = register.get("last_run") or {}
    lines.append(
        f"Gmin z trwającą awarią: **{len(active)}**; do zgłoszenia (awaria > {REPORT_THRESHOLD_DAYS} dni): "
        f"**{len(candidates)}**. Gmin z obserwacją w tym przebiegu: {last.get('observed_gminas', '?')}."
    )
    if stats and (stats.get("unobserved_cases") or stats.get("unparsed_cases")):
        lines.append(
            f"Działki bez użytecznej odpowiedzi (nie zmieniają rejestru): {stats.get('unobserved_cases', 0)}; "
            f"bez rozpoznanego TERC: {stats.get('unparsed_cases', 0)}."
        )
    lines.append("")
    if candidates:
        lines += [f"### Kandydaci do zgłoszenia (awaria > {REPORT_THRESHOLD_DAYS} dni)", ""]
        lines += ["| TERC | Kod awarii | Pierwsze wystąpienie | Dni | Kolejne przebiegi |", "|---|---|---|---:|---:|"]
        for terc in candidates:
            entry = register["gminas"][terc]
            lines.append(
                f"| {terc} | `{entry['code']}` | {entry['first_seen']} | {outage_days(entry, as_of)} | {entry['consecutive_runs']} |"
            )
        lines += ["", "Zgłoszenie wysyła właściciel według `docs/operations/kimpzp-outages.md` (automat niczego nie wysyła).", ""]
    else:
        lines += [f"Żadna gmina nie przekroczyła progu {REPORT_THRESHOLD_DAYS} dni.", ""]
    if active:
        lines += ["### Wszystkie trwające awarie", ""]
        lines += ["| TERC | Kod | Pierwsze | Ostatnie | Dni | Kolejne przebiegi |", "|---|---|---|---|---:|---:|"]
        for terc in sorted(active):
            entry = active[terc]
            lines.append(
                f"| {terc} | `{entry['code']}` | {entry['first_seen']} | {entry['last_seen']} | "
                f"{outage_days(entry, as_of)} | {entry['consecutive_runs']} |"
            )
        lines.append("")
    return "\n".join(lines) + "\n"


def render_error(message: str) -> str:
    return (
        "## Rejestr awarii usług KIMPZP: NIEDOSTĘPNY\n\n"
        f"Rejestr nie został zaktualizowany: {message}\n\n"
        "**Stan awarii KIMPZP w tym przebiegu jest nieznany — to NIE oznacza braku awarii.** "
        "Wynik live smoke powyżej pozostaje w mocy; poprzedni rejestr nie został zmieniony.\n"
    )


# ---------------------------------------------------------------- CLI


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def dump_register(register: Mapping[str, Any]) -> str:
    return json.dumps(register, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Rejestr awarii usług KIMPZP z wyniku live smoke (Task 28.9).")
    parser.add_argument("--smoke-json", type=Path, required=True, help="Raport JSON z live_smoke_corpus.py.")
    parser.add_argument("--register-in", type=Path, required=True, help="Poprzedni rejestr.")
    parser.add_argument("--register-out", type=Path, required=True, help="Nowy rejestr (zapisywany tylko po sukcesie).")
    parser.add_argument("--summary-out", type=Path, required=True, help="Podsumowanie Markdown (także przy błędzie).")
    parser.add_argument("--run-id", default=None, help="Identyfikator przebiegu (idempotencja; GitHub: run_id).")
    parser.add_argument("--init", action="store_true", help="Utwórz pusty rejestr, gdy --register-in nie istnieje.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        register = load_register(args.register_in, init=args.init)
        try:
            smoke = json.loads(args.smoke_json.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise RegisterError(f"Nie można odczytać raportu smoke {args.smoke_json}: {exc}") from exc
        run_date, observations, stats = extract_observations(smoke)
        updated, applied = apply_run(register, run_date, observations, run_id=args.run_id)
        summary = render_summary(updated, run_date, stats=stats, already_applied=not applied)
        _atomic_write(args.register_out, dump_register(updated))
        _atomic_write(args.summary_out, summary)
    except RegisterError as exc:
        message = str(exc)
    except Exception as exc:  # noqa: BLE001 - żaden wyjątek nie może zostać zinterpretowany jako „brak awarii”
        message = f"nieoczekiwany błąd {type(exc).__name__}: {exc}"
    else:
        print(summary)
        return EXIT_OK
    try:
        _atomic_write(args.summary_out, render_error(message))
    except OSError:
        pass
    print(f"kimpzp outage register: {message}", file=sys.stderr)
    return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
