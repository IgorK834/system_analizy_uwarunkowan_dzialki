"""Orkiestracja zasilenia demo: import POG, indeks adresowy i weryfikacja przez publiczne API.

Wejście/wyjście (podproces, HTTP, zegar) jest wstrzykiwane, więc logika — kolejność kroków, idempotencja, interpretacja
kodów wyjścia i kryteria „gotowe” — jest testowana bez sieci i bez bazy. Reguły wspólne projektu: brak danych nie jest
„brakiem ograniczenia”, a niepełny import nigdy nie kończy się kodem 0.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.demo_seed.plan import (
    EXIT_FAILED,
    EXIT_INCOMPLETE,
    EXIT_OK,
    DemoCommune,
    merge_address_scopes,
    terc_arguments,
)

ADDRESS_SOURCE_ID = "prg_address_dictionary"
POG_COMMAND = ("python", "-m", "app.modules.imports", "pog-national")
ADDRESS_COMMAND = ("python", "-m", "app.modules.location.infrastructure.dictionary_import")
SAMPLE_PAGE = 20
TOP_RESULTS = 5


@dataclass(frozen=True)
class CommandResult:
    exit_code: int
    stdout: str


CommandRunner = Callable[[Sequence[str]], CommandResult]
Emit = Callable[[str], None]


class ApiClient(Protocol):
    def get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """Zwraca ciało JSON odpowiedzi 200; w przeciwnym razie zgłasza ``ApiError``."""


class ApiError(RuntimeError):
    """Odpowiedź API inna niż 200 albo błąd transportu."""


@dataclass
class StepResult:
    name: str
    status: str  # ok | skipped | incomplete | failed
    seconds: float = 0.0
    detail: dict[str, Any] = field(default_factory=dict)

    def as_payload(self) -> dict[str, Any]:
        return {"status": self.status, "seconds": round(self.seconds, 1), **self.detail}


@dataclass
class Check:
    name: str
    ok: bool
    detail: str

    def as_payload(self) -> dict[str, Any]:
        return {"name": self.name, "ok": self.ok, "detail": self.detail}


@dataclass(frozen=True)
class SeedOptions:
    skip_pog: bool = False
    skip_address: bool = False
    verify_only: bool = False


def parse_last_json(stdout: str) -> dict[str, Any]:
    """Ostatnia linia stdout będąca obiektem JSON (polecenia importu drukują dokładnie jedną)."""
    for line in reversed([item.strip() for item in stdout.splitlines() if item.strip()]):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return {}


def seed_pog(communes: Sequence[DemoCommune], run: CommandRunner, emit: Emit, clock: Callable[[], float]) -> StepResult:
    """Import POG dla wskazanych gmin; polecenie jest przyrostowe (akt bez zmian w RU nie jest pobierany ponownie)."""
    emit(f"[demo] POG: import {len(communes)} gmin ({', '.join(c.name for c in communes)})")
    started = clock()
    result = run([*POG_COMMAND, *terc_arguments(communes)])
    payload = parse_last_json(result.stdout)
    detail = {
        "exit_code": result.exit_code,
        "import_status": payload.get("status"),
        "plan": payload.get("plan"),
        "counts": payload.get("counts"),
        "failure_codes": payload.get("failure_codes"),
        "error": payload.get("error"),
    }
    if result.exit_code == 0:
        status = "ok"
    elif result.exit_code == EXIT_INCOMPLETE:
        status = "incomplete"
    else:
        status = "failed"
    elapsed = clock() - started
    emit(f"[demo] POG: {status} w {elapsed:.0f} s (kod wyjścia {result.exit_code})")
    return StepResult("pog", status, elapsed, detail)


def seed_addresses(
    communes: Sequence[DemoCommune], run: CommandRunner, api: ApiClient, emit: Emit, clock: Callable[[], float]
) -> StepResult:
    """Indeks adresowy ograniczony do TERYT gmin demo, bez zawężania istniejącego wydania."""
    started = clock()
    wanted = [commune.teryt for commune in communes]
    try:
        status = api.get_json("/api/v1/search/addresses/status")
    except ApiError as exc:
        return StepResult("address", "failed", clock() - started, {"error": f"status indeksu: {exc}"})
    existing = [str(scope) for scope in status.get("scopes", [])] if status.get("ready") else []
    scopes, missing = merge_address_scopes(existing, wanted)
    if existing and not missing:
        emit(f"[demo] adresy: aktywne wydanie już obejmuje gminy demo (zakresy {', '.join(existing)}) — pomijam")
        return StepResult("address", "skipped", clock() - started, {"reason": "already_covered", "scopes": existing})
    if existing:
        emit(f"[demo] adresy: dodaję zakresy {', '.join(missing)} do istniejących ({', '.join(existing)})")
    else:
        emit(f"[demo] adresy: import słownika dla zakresów {', '.join(scopes)}")
    arguments: list[str] = []
    for scope in scopes:
        arguments += ["--scope", scope]
    result = run([*ADDRESS_COMMAND, "sync", "--mode", "full", *arguments])
    payload = parse_last_json(result.stdout)
    elapsed = clock() - started
    detail = {"exit_code": result.exit_code, "scopes": scopes, **{k: payload[k] for k in payload if k != "status"}}
    detail["release_status"] = payload.get("status")
    if result.exit_code == 0 and payload.get("status") in {"published", "unchanged"}:
        emit(f"[demo] adresy: {payload.get('status')} w {elapsed:.0f} s")
        return StepResult("address", "ok", elapsed, detail)
    emit(f"[demo] adresy: BŁĄD po {elapsed:.0f} s (kod wyjścia {result.exit_code})")
    return StepResult("address", "failed", elapsed, detail)


def _norm(value: str | None) -> str:
    return (value or "").casefold().strip()


def check_pog(commune: DemoCommune, api: ApiClient, state: dict[str, Any]) -> Check:
    name = f"pog:{commune.terc}"
    try:
        lookup = api.get_json(f"/api/v1/coverage/pog/commune/{commune.terc}")
        coverage = api.get_json("/api/v1/coverage/pog", {"q": commune.name})
    except ApiError as exc:
        return Check(name, False, f"API pokrycia POG: {exc}")
    if lookup.get("status") != "imported":
        return Check(name, False, f"stan gminy: {lookup.get('status')} ({lookup.get('detail')})")
    acts = [
        act
        for item in coverage.get("communes", [])
        if item.get("terc") == commune.terc
        for act in item.get("imported_acts", [])
    ]
    zones = sum(int(act.get("zone_count") or 0) for act in acts)
    if not acts or zones == 0:
        return Check(name, False, "gmina zaimportowana, ale bez stref POG w tabelach mapy")
    areas = [area for area in state.get("coverage_areas", []) if str(area.get("teryt") or "").startswith(commune.terc)]
    if not areas:
        return Check(name, False, "stan mapy POG nie zawiera obszaru gminy")
    return Check(name, True, f"available: {len(acts)} akt(y), {zones} stref, obszar na mapie")


def check_address_index(communes: Sequence[DemoCommune], api: ApiClient) -> Check:
    try:
        status = api.get_json("/api/v1/search/addresses/status")
    except ApiError as exc:
        return Check("address:index", False, f"status indeksu: {exc}")
    if not status.get("ready"):
        return Check("address:index", False, "indeks adresowy nie jest gotowy")
    scopes = [str(scope) for scope in status.get("scopes", [])]
    missing = [c.teryt for c in communes if not any(c.teryt.startswith(scope) for scope in scopes)]
    if missing:
        return Check("address:index", False, f"aktywne wydanie nie obejmuje: {', '.join(missing)}")
    return Check("address:index", True, f"{status.get('entry_count')} wpisów, wydanie {status.get('version_label')}")


def _search(api: ApiClient, query: str, **params: Any) -> list[dict[str, Any]]:
    body = api.get_json("/api/v1/search/addresses", {"q": query, "limit": params.pop("limit", 10), **params})
    return list(body.get("results", []))


def _sample_address(commune: DemoCommune, api: ApiClient) -> dict[str, str] | None:
    for item in _search(api, commune.city, types="house_number", limit=SAMPLE_PAGE):
        parts = item.get("address_parts") or {}
        if _norm(parts.get("city")) == _norm(commune.city) and parts.get("street") and parts.get("house_number"):
            return {"city": parts["city"], "street": parts["street"], "number": parts["house_number"]}
    return None


def _matches(results: Sequence[dict[str, Any]], sample: dict[str, str]) -> bool:
    for item in list(results)[:TOP_RESULTS]:
        parts = item.get("address_parts") or {}
        if (
            (item.get("source") or {}).get("source_id") == ADDRESS_SOURCE_ID
            and _norm(parts.get("city")) == _norm(sample["city"])
            and _norm(parts.get("street")) == _norm(sample["street"])
            and _norm(parts.get("house_number")) == _norm(sample["number"])
        ):
            return True
    return False


def check_address_formats(commune: DemoCommune, api: ApiClient) -> list[Check]:
    """Podpowiedzi „Miasto, Ulica N” i „Ulica N Miasto” z lokalnego indeksu (nie z awaryjnego UUG)."""
    try:
        sample = _sample_address(commune, api)
    except ApiError as exc:
        return [Check(f"address:{commune.teryt}", False, f"wyszukiwarka adresów: {exc}")]
    if sample is None:
        return [Check(f"address:{commune.teryt}", False, f"brak adresów z ulicą i numerem w indeksie dla gminy {commune.name}")]
    queries = {
        "miasto-ulica-numer": f"{sample['city']}, {sample['street']} {sample['number']}",
        "ulica-numer-miasto": f"{sample['street']} {sample['number']} {sample['city']}",
    }
    checks: list[Check] = []
    for label, query in queries.items():
        name = f"address:{commune.teryt}:{label}"
        try:
            found = _matches(_search(api, query), sample)
        except ApiError as exc:
            checks.append(Check(name, False, f"„{query}”: {exc}"))
            continue
        checks.append(Check(name, found, f"„{query}”: {'jest w pierwszych ' + str(TOP_RESULTS) + ' wynikach' if found else 'brak w wynikach z lokalnego indeksu'}"))
    return checks


def verify(communes: Sequence[DemoCommune], api: ApiClient, emit: Emit) -> list[Check]:
    checks: list[Check] = []
    try:
        state = api.get_json("/api/v1/map/pog/state")
    except ApiError as exc:
        state = {}
        checks.append(Check("pog:state", False, f"stan mapy POG: {exc}"))
    else:
        ready = bool(state.get("map_ready"))
        checks.append(Check("pog:state", ready, f"stan #{state.get('state_id')}, map_ready={ready}, akty: {state.get('act_count')}"))
    for commune in communes:
        checks.append(check_pog(commune, api, state))
    checks.append(check_address_index(communes, api))
    for commune in communes:
        checks.extend(check_address_formats(commune, api))
    for check in checks:
        emit(f"[demo] {'OK ' if check.ok else 'BŁĄD'} {check.name}: {check.detail}")
    return checks


def wait_for_api(api: ApiClient, emit: Emit, *, attempts: int = 30, delay: float = 2.0, sleep: Callable[[float], None] = time.sleep) -> bool:
    for attempt in range(attempts):
        try:
            api.get_json("/health/ready")
            return True
        except ApiError:
            if attempt == 0:
                emit("[demo] czekam na API backendu…")
            sleep(delay)
    return False


def run_demo_seed(
    communes: Sequence[DemoCommune],
    options: SeedOptions,
    *,
    run_command: CommandRunner,
    api: ApiClient,
    emit: Emit,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[int, dict[str, Any]]:
    """Wykonuje kroki i zwraca ``(kod wyjścia, podsumowanie JSON)``."""
    started = clock()
    steps: list[StepResult] = []
    if not wait_for_api(api, emit, sleep=sleep):
        message = "API backendu nie odpowiada (sprawdź DEMO_API_BASE_URL i usługę backend)"
        return EXIT_FAILED, {"status": "failed", "error": message, "exit_code": EXIT_FAILED}
    if not options.verify_only and not options.skip_pog:
        steps.append(seed_pog(communes, run_command, emit, clock))
    if not options.verify_only and not options.skip_address:
        steps.append(seed_addresses(communes, run_command, api, emit, clock))
    verify_started = clock()
    checks = verify(communes, api, emit)
    failed_step = any(step.status == "failed" for step in steps)
    incomplete = any(step.status == "incomplete" for step in steps)
    failed_check = any(not check.ok for check in checks)
    # Kod 3 (niepełny import) tłumaczy brak danych i pozwala ponowić to samo polecenie; niespełnione kryterium przy
    # kompletnych krokach to błąd (kod 1), a kod 0 wymaga zarówno kroków, jak i wszystkich kontroli.
    if failed_step:
        code = EXIT_FAILED
    elif incomplete:
        code = EXIT_INCOMPLETE
    else:
        code = EXIT_FAILED if failed_check else EXIT_OK
    summary: dict[str, Any] = {
        "status": "ready" if code == 0 else ("incomplete" if code == EXIT_INCOMPLETE else "failed"),
        "communes": [commune.terc for commune in communes],
        "steps": {step.name: step.as_payload() for step in steps},
        "verification": {"seconds": round(clock() - verify_started, 1), "checks": [check.as_payload() for check in checks]},
        "total_seconds": round(clock() - started, 1),
        "exit_code": code,
    }
    emit(f"[demo] {'GOTOWE' if code == 0 else 'NIEPEŁNE' if code == EXIT_INCOMPLETE else 'BŁĄD'} w {summary['total_seconds']} s")
    return code, summary
