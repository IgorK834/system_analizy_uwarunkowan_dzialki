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
    CEMETERY_KINDS,
    CEMETERY_LAYER,
    NETWORK_LAYERS,
    NO_EXISTENCE_LAYERS,
    REJECT_NOT_A_SUBSTATION,
    SUBSTATION_AREA_LAYER,
    SUBSTATION_KINDS,
    SUBSTATION_LAYERS,
    PATH_KINDS,
    PATH_LAYER,
    REJECT_NOT_A_CEMETERY,
    REJECT_NOT_A_STOP,
    REJECT_UNKNOWN_KIND,
    STOP_KINDS,
    STOP_LAYER,
    NetworkFeatureRow,
    is_line,
    is_point,
    is_polygon,
)

if TYPE_CHECKING:
    from app.modules.imports.application.bdot10k_import import RepairOutcome

_MAX_LOCAL_ID = 64


_ALLOWED_KINDS = {
    PATH_LAYER: PATH_KINDS,
    STOP_LAYER: STOP_KINDS,
    CEMETERY_LAYER: CEMETERY_KINDS,
    **{layer: SUBSTATION_KINDS for layer in SUBSTATION_LAYERS},
}
_REJECT_REASON = {
    PATH_LAYER: REJECT_UNKNOWN_KIND,
    STOP_LAYER: REJECT_NOT_A_STOP,
    CEMETERY_LAYER: REJECT_NOT_A_CEMETERY,
    **{layer: REJECT_NOT_A_SUBSTATION for layer in SUBSTATION_LAYERS},
}


class LineRepair(Protocol):
    def repair_line(self, wkb: bytes) -> RepairOutcome: ...

    def repair_polygon(self, wkb: bytes) -> RepairOutcome: ...


def prepare_network_layer(
    layer: str, features: Sequence[RawFeature], mapping: Mapping[str, str], geometry: LineRepair, stats: LayerStats
) -> tuple[NetworkFeatureRow, ...]:
    """Wiersze jednej klasy sieci (``OT_SKRP_L``, ``OT_OIKM_P`` albo ``OT_KUSC_A``); ``()`` to potwierdzona pusta klasa."""
    if layer not in NETWORK_LAYERS:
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
        allowed = _ALLOWED_KINDS[layer]
        if kind not in allowed:
            stats.reject(_REJECT_REASON[layer])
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
        elif layer in (CEMETERY_LAYER, SUBSTATION_AREA_LAYER):
            if not is_polygon(wkb):
                stats.reject(REJECT_WRONG_GEOMETRY)
                continue
            repaired = geometry.repair_polygon(wkb)
            if repaired.wkb is None or repaired.area_sqm <= 0:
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
        existence = clean_text(attributes.get(mapping["existence_category"])) if layer not in NO_EXISTENCE_LAYERS else None
        if layer not in NO_EXISTENCE_LAYERS:
            stats.existence[existence or "(brak)"] += 1
        position = clean_text(attributes.get(mapping["road_position"])) if layer == PATH_LAYER else None
        rows.append(NetworkFeatureRow(local_id, layer, kind, position, existence, wkb, version))
    unique = tuple(keep_latest_per_id(rows, stats))
    stats.imported = len(unique)
    return unique
