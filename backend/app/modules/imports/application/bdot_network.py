"""Normalizacja ścieżek pieszych i przystanków BDOT10k (BK-803): kontrakt rodzajów, geometria, powody odrzuceń.

Brak identyfikatora, zła klasa geometrii i duplikat to odrzucenie z powodem (jak w pozostałych klasach), nieznany rodzaj ścieżki także;
obiekt ``OT_OIKM_P`` niebędący przystankiem (lądowisko) jest pomijany z powodem ``not_a_stop``. Nazwy przystanków nie są czytane.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Protocol

from app.modules.imports.domain.bdot10k import (
    REJECT_EMPTY_AFTER_REPAIR,
    REJECT_ID_TOO_LONG,
    REJECT_MISSING_ID,
    REJECT_NO_GEOMETRY,
    REJECT_WRONG_GEOMETRY,
    LayerStats,
    RawFeature,
    clean_text,
    keep_latest_per_id,
    parse_version,
)
from app.modules.imports.domain.bdot_network import (
    PATH_KINDS,
    PATH_LAYER,
    REJECT_NOT_A_STOP,
    REJECT_UNKNOWN_KIND,
    STOP_KINDS,
    STOP_LAYER,
    NetworkFeatureRow,
    is_line,
    is_point,
)

if TYPE_CHECKING:
    from app.modules.imports.application.bdot10k_import import RepairOutcome

_MAX_LOCAL_ID = 64


class LineRepair(Protocol):
    def repair_line(self, wkb: bytes) -> RepairOutcome: ...


def prepare_network_layer(
    layer: str, features: Sequence[RawFeature], mapping: Mapping[str, str], geometry: LineRepair, stats: LayerStats
) -> tuple[NetworkFeatureRow, ...]:
    """Wiersze jednej klasy sieci (``OT_SKRP_L`` albo ``OT_OIKM_P``); ``()`` to potwierdzona pusta klasa."""
    if layer not in (PATH_LAYER, STOP_LAYER):
        raise ValueError(f"Nieznana klasa sieci: {layer}")
    rows: list[NetworkFeatureRow] = []
    for feature in features:
        stats.read += 1
        attributes = feature.attributes
        local_id = clean_text(attributes.get(mapping["local_id"]))
        if not local_id:
            stats.reject(REJECT_MISSING_ID)
            continue
        if len(local_id) > _MAX_LOCAL_ID:
            stats.reject(REJECT_ID_TOO_LONG)
            continue
        kind = clean_text(attributes.get("rodzaj"))
        allowed = PATH_KINDS if layer == PATH_LAYER else STOP_KINDS
        if kind not in allowed:
            stats.reject(REJECT_UNKNOWN_KIND if layer == PATH_LAYER else REJECT_NOT_A_STOP)
            continue
        if feature.geometry_wkb is None:
            stats.reject(REJECT_NO_GEOMETRY)
            continue
        wkb = feature.geometry_wkb
        if layer == PATH_LAYER:
            if not is_line(wkb):
                stats.reject(REJECT_WRONG_GEOMETRY)
                continue
            repaired = geometry.repair_line(wkb)
            if repaired.wkb is None:
                stats.reject(repaired.reject_reason or REJECT_EMPTY_AFTER_REPAIR)
                continue
            stats.repaired += int(repaired.repaired)
            wkb = repaired.wkb
        elif not is_point(wkb):
            stats.reject(REJECT_WRONG_GEOMETRY)
            continue
        version = parse_version(attributes.get(mapping["feature_version"]))
        if version and (stats.latest_version is None or version > stats.latest_version):
            stats.latest_version = version
        existence = clean_text(attributes.get(mapping["existence_category"]))
        stats.existence[existence or "(brak)"] += 1
        position = clean_text(attributes.get(mapping["road_position"])) if layer == PATH_LAYER else None
        rows.append(NetworkFeatureRow(local_id, layer, kind, position, existence, wkb, version))
    unique = tuple(keep_latest_per_id(rows, stats))
    stats.imported = len(unique)
    return unique
