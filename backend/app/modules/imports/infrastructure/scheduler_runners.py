"""Adaptery partycji harmonogramu (BK-806): import gminy POG przez istniejący potok krajowy (ADR-026)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.core.settings import settings
from app.modules.imports.application.national_import import NationalImportOptions, NationalProgress
from app.modules.imports.application.scheduler import PartitionFailure, PartitionOutcome, RunControl
from app.db.session import SessionLocal
from app.modules.imports.composition import (
    Bdot10kDownloadError,
    Bdot10kReadError,
    Bdot10kValidationError,
    build_permit_file_source,
    run_bdot10k_command,
    run_permits_command,
    run_pog_national_command,
)
from app.modules.imports.domain.scheduler import PartitionKey

POG_SOURCE = "pog_app"
BDOT_SOURCE = "bdot10k"
BDOT_HOST = "opendata.geoportal.gov.pl"
BDOT_ESTIMATED_BYTES = 90 * 1024 * 1024  # zmierzone: paczki powiatów 5–89 MB (Kraków 35 MB, Warszawa 89 MB)
GUNB_HOST = "wyszukiwarka.gunb.gov.pl"
GUNB_ESTIMATED_BYTES = 40 * 1024 * 1024  # zmierzone 2026-11-05: ZIP województwa 14–36 MB, zgłoszenia 26 MB
RU_HOST = "rejestr-urbanistyczny.gov.pl"  # host Rejestru Urbanistycznego z katalogu źródeł (pog_app, ru_contracts.md)
DEFAULT_ESTIMATED_BYTES = 64 * 1024 * 1024  # pomiar 2026-10-13: 3,0 GB GML / ok. 2 500 gmin = ~1,2 MB średnio, z zapasem na duże gminy


class PogPartitionRunner:
    """Importuje jedną gminę (TERC) potokiem ``run_pog_national_command``; wznowienie obsługuje checkpoint tego potoku.

    Wynik liczy skrót z podsumowania importu (statusy aktów i stan rejestru po przebiegu): identyczny wynik dwóch przebiegów
    oznacza brak zmian i nie jest publikowany ponownie. Awaria aktu z kodem wady danych (``qa_*``, ``gml_*``) blokuje partycję.
    """

    def __init__(self, *, with_csw: bool = True) -> None:
        self._with_csw = with_csw
        self.host = RU_HOST

    def estimated_bytes(self, key: PartitionKey) -> int:
        return DEFAULT_ESTIMATED_BYTES

    def run(self, key: PartitionKey, control: RunControl) -> PartitionOutcome:
        result = run_pog_national_command(
            NationalImportOptions(
                terc=(key.teryt,), concurrency=1, memory_budget_bytes=settings.pog_national_memory_budget_bytes,
                max_consecutive_failures=None, max_withdraw_fraction=1.0,
            ),
            source_id=POG_SOURCE,
            with_csw=self._with_csw,
            progress=NationalProgress(),
        )
        payload: dict[str, Any] = result.as_payload(failures_limit=5)
        counts: dict[str, int] = payload.get("counts", {})
        failures = payload.get("failure_codes", {})
        if failures or payload.get("exit_code") not in (0, None):
            code = sorted(failures)[0] if failures else f"import_exit_{payload.get('exit_code')}"
            raise PartitionFailure(code)
        control.checkpoint({"last_status": payload.get("status"), "counts": counts})
        digest = hashlib.sha256(
            json.dumps({"counts": counts, "state": payload.get("registry_state_after")}, sort_keys=True, default=str).encode()
        ).hexdigest()
        plan: dict[str, Any] = payload.get("plan") or {}
        timing: dict[str, Any] = payload.get("timing") or {}
        # Liczność partycji to akty w gminie: przetworzone w tym przebiegu oraz niezmienione (nie pobierane ponownie).
        items = int(sum(counts.values())) + int(plan.get("unchanged") or 0)
        # Bajty z pomiaru potoku; budżet pobierania liczy rzeczywiste pobranie, a przebieg bez zmian pobiera 0 B.
        return PartitionOutcome(digest, items, int(timing.get("bytes_downloaded") or 0), 0)


class GunbPartitionRunner:
    """Importuje jeden plik pozwoleń GUNB (partycja = klucz pliku, np. ``woj-12``) przez ``run_permits_command``.

    Digest to SHA-256 pliku, więc niezmieniony plik nie jest publikowany ponownie; przebieg bez zmian pobiera 0 B (``HEAD``).
    Kody ``contract_*`` (zmieniony układ kolumn, zły ZIP) są wadą danych i blokują partycję do zmiany pliku.
    """

    def __init__(self) -> None:
        self.host = GUNB_HOST
        self._source = build_permit_file_source()

    def estimated_bytes(self, key: PartitionKey) -> int:
        return GUNB_ESTIMATED_BYTES

    def run(self, key: PartitionKey, control: RunControl) -> PartitionOutcome:
        (result,) = run_permits_command([key.teryt], source=self._source)
        if result.status == "failed":
            raise PartitionFailure(result.reason or "download_error")
        control.checkpoint({"last_status": result.status, "rows_stored": result.rows_stored})
        return PartitionOutcome(result.sha256 or "", result.rows_stored, result.bytes_downloaded, 0)


class BdotPartitionRunner:
    """Importuje paczkę powiatu BDOT10k (partycja = TERYT powiatu, np. ``1261``) przez ``run_bdot10k_command``.

    Digest to SHA-256 paczki: ta sama paczka nie jest publikowana ponownie (wydanie jest rozpoznawane po SHA), ale jest pobierana — adresy
    paczek nie mają ``HEAD`` z walidatorami, więc częstotliwość odświeżania (``import_refresh_hours_bdot``, domyślnie 30 dni) jest
    zarazem budżetem pobierania. Wady paczki (``Bdot10kValidationError``/``Bdot10kReadError``) blokują partycję do zmiany pliku.
    """

    def __init__(self) -> None:
        self.host = BDOT_HOST

    def estimated_bytes(self, key: PartitionKey) -> int:
        return BDOT_ESTIMATED_BYTES

    def run(self, key: PartitionKey, control: RunControl) -> PartitionOutcome:
        try:
            with SessionLocal() as session:
                outcome = run_bdot10k_command(session, source_id=BDOT_SOURCE, dry_run=False, powiat=key.teryt)
        except Bdot10kValidationError as exc:
            raise PartitionFailure("qa_bdot10k_package", str(exc)) from exc
        except Bdot10kReadError as exc:
            raise PartitionFailure("gml_bdot10k_read", str(exc)) from exc
        except Bdot10kDownloadError as exc:
            raise PartitionFailure("download_error", str(exc)) from exc
        stats = outcome.stats
        control.checkpoint({"last_status": outcome.status, "created": int(stats.get("created", 0))})
        items = int(stats.get("roads_imported", 0)) + int(stats.get("buildings_imported", 0))
        return PartitionOutcome(str(stats.get("package_sha256", "")), items, int(stats.get("package_bytes", 0)), 0)
