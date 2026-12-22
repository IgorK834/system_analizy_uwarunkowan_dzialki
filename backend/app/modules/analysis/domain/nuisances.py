"""Czysta domena sekcji „Zagrożenia i uciążliwości” (#319, AU-213, ADR-072).

Sekcja ma sześć podsekcji o rozłącznych statusach (``available | no_match | no_coverage | unavailable | unknown``), każda z własnym
źródłem i kodem przyczyny:

* ``noise`` — strategiczne mapy akustyczne 2017 (Ekoportal MKiŚ, WFS); wynik pochodzi z istniejącej klasy „hałas” sekcji
  ``additional_constraints`` (BK-805) i jest tu tylko odnotowany, bez ponownego odpytywania usługi;
* ``air_quality`` — jakość powietrza (stacje GIOŚ); jak wyżej, z klasy „jakość powietrza” (BK-805). Roczny model stężeń GIOŚ
  (``concentration/getDistributionsOfConcentrationsMap``) ma potwierdzony kontrakt, ale nie jest jeszcze zaimportowany (ADR-072);
* ``asbestos`` — Baza Azbestowa (Ministerstwo Rozwoju i Technologii, usługa WFS GeoAzbest): działki i budynki z wyrobami zawierającymi
  azbest. Geometria pochodzi z ewidencji gruntów i budynków, więc — inaczej niż w źródłach małoskalowych (ADR-064, ADR-069) — odległość
  liczona od obrysu działki jest kadastralna i podawana z dokładnością 1 m. Baza jest zasilana przez gminy: brak wpisu NIE dowodzi braku azbestu;
* ``nuisance_objects``, ``subsidence``, ``water_stagnation`` — bez potwierdzonego kontraktu (``contract_required``), stały status
  ``no_coverage`` z jawnym powodem; nigdy „brak uciążliwości”.

Żaden wynik tego modułu nie jest opinią prawną, ekspertyzą ani zaświadczeniem; brak wpisu nie dowodzi braku zagrożenia.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final, Literal

from shapely.geometry.base import BaseGeometry

ASBESTOS_SOURCE_ID: Final[str] = "bazaazbestowa_wfs"
NOISE_SOURCE_ID: Final[str] = "ekoportal_noise_wfs"
AIR_SOURCE_ID: Final[str] = "gios_api"
NUISANCE_OBJECTS_SOURCE_ID: Final[str] = "bdot10k_nuisance_objects"
SUBSIDENCE_SOURCE_ID: Final[str] = "egms_subsidence"
WATER_STAGNATION_SOURCE_ID: Final[str] = "nmt_water_stagnation"

NuisanceStatus = Literal["available", "no_match", "no_coverage", "unavailable", "unknown"]
AsbestosKind = Literal["parcel_location", "building"]
AsbestosRelation = Literal["on_parcel", "nearby"]

# Warstwy usługi WFS GeoAzbest -> rodzaj obiektu. Rury azbestowo-cementowe (``wyroby_rury``, linie) nie są pobierane (poza zakresem).
ASBESTOS_LAYER_KINDS: Final[dict[str, AsbestosKind]] = {
    "wyroby_dzialki": "parcel_location",
    "budynki_z_azbestem": "building",
}
ASBESTOS_KIND_ORDER: Final[tuple[AsbestosKind, ...]] = ("parcel_location", "building")
# Wpis obejmujący działkę (albo budynek na niej) to ``on_parcel``; nakładanie poniżej tego progu to szum geometrii granicy, a nie wpis.
ON_PARCEL_MIN_OVERLAP_SQM: Final[float] = 1.0
DISTANCE_ROUNDING_STEP_M: Final[float] = 1.0
DISTANCE_REFERENCE: Final[str] = "parcel_polygon_to_record_polygon"

REASON_NO_RECORDS_IN_RADIUS: Final[str] = "NUISANCES_ASBESTOS_NO_RECORDS_IN_RADIUS"
REASON_ASBESTOS_PARTIAL: Final[str] = "NUISANCES_ASBESTOS_PARTIAL"
REASON_ASBESTOS_UNAVAILABLE: Final[str] = "NUISANCES_ASBESTOS_UNAVAILABLE"
REASON_ASBESTOS_CONTRACT_MISMATCH: Final[str] = "NUISANCES_ASBESTOS_CONTRACT_MISMATCH"
REASON_ASBESTOS_SERVICE_ERROR: Final[str] = "NUISANCES_ASBESTOS_SERVICE_ERROR"
REASON_ASBESTOS_SERVICE_TIMEOUT: Final[str] = "NUISANCES_ASBESTOS_SERVICE_TIMEOUT"
REASON_ASBESTOS_TRUNCATED: Final[str] = "NUISANCES_ASBESTOS_RESPONSE_TRUNCATED"
REASON_ASBESTOS_COMMUNE_UNKNOWN: Final[str] = "NUISANCES_ASBESTOS_COMMUNE_UNKNOWN"
REASON_ASBESTOS_COMMUNE_NO_RECORDS: Final[str] = "NUISANCES_ASBESTOS_COMMUNE_NO_RECORDS"
REASON_ASBESTOS_COVERAGE_UNCHECKED: Final[str] = "NUISANCES_ASBESTOS_COVERAGE_UNCHECKED"
REASON_SOURCE_NOT_RUNNABLE: Final[str] = "NUISANCES_SOURCE_NOT_RUNNABLE"
REASON_REFERENCE_NOT_AVAILABLE: Final[str] = "NUISANCES_REFERENCE_NOT_AVAILABLE"
REASON_OBJECTS_CONTRACT_REQUIRED: Final[str] = "NUISANCES_OBJECTS_CONTRACT_REQUIRED"
REASON_SUBSIDENCE_CONTRACT_REQUIRED: Final[str] = "NUISANCES_SUBSIDENCE_CONTRACT_REQUIRED"
REASON_WATER_STAGNATION_CONTRACT_REQUIRED: Final[str] = "NUISANCES_WATER_STAGNATION_CONTRACT_REQUIRED"
REASON_NOT_RECORDED: Final[str] = "SECTION_NOT_RECORDED"
REASON_FEATURE_DISABLED: Final[str] = "FEATURE_DISABLED"
REASON_UNEXPECTED_ERROR: Final[str] = "UNEXPECTED_ERROR"

# Klucze podsekcji w kolejności prezentacji.
SUBSECTION_KEYS: Final[tuple[str, ...]] = ("noise", "air_quality", "asbestos", "nuisance_objects", "subsidence", "water_stagnation")

# Zagadnienia, których sekcja NIE obejmuje (klucze etykiet w ``shared/labels.pl.json``, grupa ``nuisances_not_covered``).
NOT_COVERED: Final[tuple[str, ...]] = ("pipes", "annual_air_model", "noise_local_sources")

NUISANCES_DISCLAIMER: Final[str] = (
    "Sekcja ma charakter informacyjny i nie jest opinią prawną, ekspertyzą ani zaświadczeniem. Hałas i jakość powietrza pochodzą z "
    "klas sekcji „Dodatkowe uwarunkowania” (mapy akustyczne 2017 obejmują tylko główne źródła i aglomeracje; stacje GIOŚ są punktami, a "
    "indeks jest stanem z chwili odczytu). Baza Azbestowa jest zasilana przez gminy: brak wpisu nie dowodzi braku azbestu, a wpis dotyczy "
    "całej działki albo budynku, nie wskazuje miejsca na działce. Obiektów uciążliwych, osiadania terenu i stagnacji wody nie sprawdzono "
    "(brak potwierdzonego kontraktu źródła). Żadna podsekcja nie oznacza braku zagrożenia, gdy nie ma wyniku."
)


@dataclass(frozen=True)
class AsbestosFeature:
    """Wpis Bazy Azbestowej (geometria w EPSG:2180); dane o podmiocie i ilości wyrobu nie są czytane."""

    kind: AsbestosKind
    layer: str
    feature_id: str
    parcel_id: str | None
    urgency_degree: int | None
    urgency_label: str | None
    planned_removal_year: int | None
    removal_year: int | None
    geometry: BaseGeometry


@dataclass(frozen=True)
class AsbestosCandidate:
    feature: AsbestosFeature
    relation: AsbestosRelation
    distance_m: float | None  # None dla ``on_parcel``; poza nią zaokrąglona do 1 m, nigdy 0
    overlap_sqm: float | None
    clipped: BaseGeometry


@dataclass(frozen=True)
class AsbestosSummary:
    count: int
    counts_by_kind: dict[str, int]
    on_parcel_count: int
    nearest_distance_m: float | None
    most_urgent_degree: int | None  # najniższy numer stopnia pilności spośród wpisów na działce


def round_distance_m(distance_m: float) -> float:
    """Odległość poza działką zaokrąglona do 1 m (połówki w górę); nigdy 0."""
    step = DISTANCE_ROUNDING_STEP_M
    return max(step, math.floor(distance_m / step + 0.5) * step)


def measure_asbestos(
    parcel: BaseGeometry, features: list[AsbestosFeature], radius_m: float, parcel_identifier: str | None
) -> list[AsbestosCandidate]:
    """Relacja (``on_parcel`` | ``nearby``), odległość i przycięta geometria każdego wpisu w promieniu; wynik od najbliższego."""
    window = parcel.buffer(radius_m)
    measured: list[tuple[float, float, bool, AsbestosFeature]] = []
    for feature in features:
        if feature.geometry.is_empty:
            continue
        overlap = float(parcel.intersection(feature.geometry).area) if parcel.intersects(feature.geometry) else 0.0
        same_id = bool(parcel_identifier and feature.parcel_id and feature.parcel_id == parcel_identifier)
        on_parcel = same_id or overlap >= ON_PARCEL_MIN_OVERLAP_SQM
        distance = 0.0 if on_parcel else float(parcel.distance(feature.geometry))
        if on_parcel or distance <= radius_m:
            measured.append((distance, overlap, on_parcel, feature))
    # Wpisy na działce idą pierwsze (sąsiednia działka stykająca się obrysem też ma odległość 0 — nie może ich wyprzedzić).
    measured.sort(key=lambda row: (not row[2], row[0], ASBESTOS_KIND_ORDER.index(row[3].kind), row[3].feature_id))
    result: list[AsbestosCandidate] = []
    for distance, overlap, on_parcel, feature in measured:
        result.append(
            AsbestosCandidate(
                feature=feature,
                relation="on_parcel" if on_parcel else "nearby",
                distance_m=None if on_parcel else round_distance_m(distance),
                overlap_sqm=round(overlap, 1) if on_parcel and overlap > 0 else None,
                clipped=feature.geometry.intersection(window),
            )
        )
    return result


def summarize_asbestos(items: list[AsbestosCandidate]) -> AsbestosSummary:
    counts: dict[str, int] = {kind: 0 for kind in ASBESTOS_KIND_ORDER}
    for item in items:
        counts[item.feature.kind] += 1
    on_parcel = [item for item in items if item.relation == "on_parcel"]
    nearby = [item.distance_m for item in items if item.distance_m is not None]
    degrees = [item.feature.urgency_degree for item in on_parcel if item.feature.urgency_degree is not None]
    return AsbestosSummary(
        count=len(items),
        counts_by_kind=counts,
        on_parcel_count=len(on_parcel),
        nearest_distance_m=None if on_parcel else (min(nearby) if nearby else None),
        most_urgent_degree=min(degrees) if degrees else None,
    )
