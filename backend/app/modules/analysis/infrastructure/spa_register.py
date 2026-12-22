"""Migawka rejestru uzdrowisk i obszarów ochrony uzdrowiskowej Ministra Zdrowia (#322, AU-216).

Plik ``app/data/spa_register.json`` powstaje ze skryptu ``scripts/build_spa_register.py`` (bez sieci w czasie analizy). Rejestr jest wykazem
gmin; granice stref A, B, C nie są jego częścią, więc wyszukiwanie dotyczy wyłącznie gminy (6 cyfr TERYT: województwo, powiat, gmina).
"""

from __future__ import annotations

import json
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.modules.analysis.application.special_zones import SpaLookup
from app.modules.analysis.domain.special_zones import SpaEntry

DEFAULT_PATH = Path(__file__).resolve().parents[3] / "data" / "spa_register.json"


def _zone_ha(zones: list[dict[str, Any]], prefix: str) -> float | None:
    values = [float(item["ha"]) for item in zones if str(item["zone"]).upper().startswith(prefix) and item.get("ha") is not None]
    return round(sum(values), 4) if values else None


class JsonSpaRegister:
    """Implementacja ``SpaRegisterPort`` na migawce JSON."""

    def __init__(self, path: Path | None = None) -> None:
        payload = json.loads((path or DEFAULT_PATH).read_text(encoding="utf-8"))
        self._version = str(payload["register_version"])
        self._data_as_of = date.fromisoformat(payload["data_as_of"])
        self._url = str(payload["register_page"])
        self._by_commune: dict[str, list[SpaEntry]] = {}
        for raw in payload["entries"]:
            zones = raw.get("zones_ha") or []
            entry = SpaEntry(
                kind=raw["kind"], name=raw["name"], commune_name=raw.get("commune_name"), county=raw.get("county"),
                voivodeship=raw.get("voivodeship"), legal_basis=raw.get("legal_basis"), zone_a_ha=_zone_ha(zones, "A"),
                zone_b_ha=_zone_ha(zones, "B"), zone_c_ha=_zone_ha(zones, "C"), total_ha=raw.get("total_ha"),
            )
            for code in raw["commune_teryt6"]:
                self._by_commune.setdefault(str(code), []).append(entry)

    @property
    def entries_count(self) -> int:
        return len({id(entry) for entries in self._by_commune.values() for entry in entries})

    def lookup(self, commune_teryt6: str) -> SpaLookup:
        return SpaLookup(
            entries=tuple(self._by_commune.get(commune_teryt6, ())), register_version=self._version,
            data_as_of=self._data_as_of, source_url=self._url,
        )


@lru_cache(maxsize=1)
def default_register() -> JsonSpaRegister:
    return JsonSpaRegister()
