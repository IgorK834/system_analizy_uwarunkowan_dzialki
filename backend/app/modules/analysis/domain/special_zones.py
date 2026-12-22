"""Czysta domena stref ochronnych i ograniczeń specjalnych (#322, AU-216, ADR-069).

Sekcja ma cztery podwarstwy o rozłącznych statusach, każda z innego źródła i o innej dokładności:

* ``cpk`` — obszary Portu Polska (CPK) z usługi WFS GUGiK: prawo pierwokupu i zakazy inwestycyjne, zakazy inwestycyjne, prawo
  wykonywania badań oraz plany rezerwacji terenu. Geometria pochodzi z załączników rozporządzenia/zarządzeń; skala załączników nie jest
  opublikowana w usłudze, więc obowiązuje ostrożna zasada z ADR-064 (patrz niżej);
* ``cemeteries`` — cmentarze dla ludzi z BDOT10k (``OT_KUSC_A``, lokalne wydanie powiatu); BDOT10k jest bazą o szczegółowości mapy
  1:10 000, a progi ustawowe (50 m, 300 m) są niewiele większe od jej tolerancji położenia;
* ``spa`` — uzdrowiska i obszary ochrony uzdrowiskowej z rejestru Ministra Zdrowia: rejestr jest wykazem **gmin**, bez granic stref
  A, B, C, więc wynik dotyczy gminy, a położenie działki względem stref pozostaje nieustalone (``null``, nie „poza strefą”);
* ``closed_areas`` — tereny zamknięte: oficjalna warstwa Geoportalu została wycofana w 2022 r., dlatego podwarstwa jest jawnie poza
  pokryciem (``no_coverage``), a nie „brak terenu zamkniętego”.

Zasada właściciela z 2026-12-21 (ADR-064 pkt 8): obrysu działki z EGiB (cm–dm) nie zestawiamy z mapą o skali 1:10 000 lub mniejszej
tak, jakby była precyzyjna. Dlatego (a) nie liczymy pola ani udziału przecięcia, (b) relacja jest pasmem tolerancji
``POSITIONAL_TOLERANCE_M`` (``within_or_near`` / ``outside``), (c) odległość podajemy tylko poza pasem i zaokrągloną do 10 m, nigdy 0,
(d) próg ustawowy cmentarza daje trzy stany (``within`` / ``threshold_band`` / ``beyond``), a nie twierdzenie „49,3 m < 50 m”.
Żaden wynik tego modułu nie jest opinią prawną, decyzją ani zaświadczeniem; brak wpisu nie dowodzi braku ograniczenia.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final, Literal

from shapely.geometry.base import BaseGeometry

CPK_SOURCE_ID: Final[str] = "cpk_wfs"
CEMETERY_SOURCE_ID: Final[str] = "bdot10k"
SPA_SOURCE_ID: Final[str] = "mz_spa_register"
CLOSED_AREAS_SOURCE_ID: Final[str] = "closed_areas_geoportal"

ZoneStatus = Literal["available", "no_match", "no_coverage", "unavailable", "unknown"]
ZoneRelation = Literal["within_or_near", "outside"]
CpkKind = Literal["pre_emption", "investment_ban", "survey_right", "reservation_plan"]
ThresholdState = Literal["within", "threshold_band", "beyond"]
SpaKind = Literal["spa", "spa_protection_area"]

# Tolerancja położenia (ADR-064 pkt 8): 1 mm na mapie 1:10 000 to 10 m w terenie.
POSITIONAL_TOLERANCE_M: Final[float] = 10.0
DISTANCE_ROUNDING_STEP_M: Final[float] = 10.0
DISTANCE_REFERENCE: Final[str] = "parcel_polygon_to_zone_boundary"

# Progi odległości od cmentarza (OnGeo: bufor 50 m i obecność w 300 m); wartości z przepisów o cmentarzach i zakładach żywienia/studniach
# przytaczamy jako progi informacyjne — sekcja nie ocenia dopuszczalności zabudowy.
CEMETERY_NEAR_THRESHOLD_M: Final[float] = 50.0
CEMETERY_PRESENCE_THRESHOLD_M: Final[float] = 300.0
CEMETERY_THRESHOLDS_M: Final[tuple[float, float]] = (CEMETERY_NEAR_THRESHOLD_M, CEMETERY_PRESENCE_THRESHOLD_M)

# Warstwy usługi WFS CPK -> rodzaj; ``Zakazy_inwestycyjne_sz`` łączy zakazy inwestycyjne ze szczególnymi zasadami nabywania nieruchomości
# (prawo pierwokupu), ``Zakazy_inwestycyjne`` to same zakazy.
CPK_LAYER_KINDS: Final[dict[str, CpkKind]] = {
    "Zakazy_inwestycyjne_sz": "pre_emption",
    "Zakazy_inwestycyjne": "investment_ban",
    "Prawo_wykonywania_badan": "survey_right",
    "Plany_Rezerwacji_Terenu": "reservation_plan",
}
CPK_KIND_ORDER: Final[tuple[CpkKind, ...]] = ("pre_emption", "investment_ban", "survey_right", "reservation_plan")

REASON_NO_FEATURES_IN_RADIUS: Final[str] = "SPECIAL_ZONES_NO_FEATURES_IN_RADIUS"
REASON_CPK_UNAVAILABLE: Final[str] = "SPECIAL_ZONES_CPK_UNAVAILABLE"
REASON_CPK_PARTIAL: Final[str] = "SPECIAL_ZONES_CPK_PARTIAL"
REASON_CPK_CONTRACT_MISMATCH: Final[str] = "SPECIAL_ZONES_CPK_CONTRACT_MISMATCH"
REASON_CPK_SERVICE_ERROR: Final[str] = "SPECIAL_ZONES_CPK_SERVICE_ERROR"
REASON_CPK_SERVICE_TIMEOUT: Final[str] = "SPECIAL_ZONES_CPK_SERVICE_TIMEOUT"
REASON_CPK_TRUNCATED: Final[str] = "SPECIAL_ZONES_CPK_RESPONSE_TRUNCATED"
REASON_SOURCE_NOT_RUNNABLE: Final[str] = "SPECIAL_ZONES_SOURCE_NOT_RUNNABLE"
REASON_CEMETERIES_NO_RELEASE: Final[str] = "SPECIAL_ZONES_CEMETERIES_NO_BDOT_RELEASE"
REASON_CEMETERIES_OUTSIDE_COVERAGE: Final[str] = "SPECIAL_ZONES_CEMETERIES_OUTSIDE_COVERAGE"
REASON_CEMETERIES_CLASS_NOT_IMPORTED: Final[str] = "SPECIAL_ZONES_CEMETERIES_CLASS_NOT_IMPORTED"
REASON_CEMETERIES_PARTIAL_COVERAGE: Final[str] = "SPECIAL_ZONES_CEMETERIES_PARTIAL_COVERAGE"
REASON_CEMETERIES_UNAVAILABLE: Final[str] = "SPECIAL_ZONES_CEMETERIES_UNAVAILABLE"
REASON_SPA_COMMUNE_UNKNOWN: Final[str] = "SPECIAL_ZONES_SPA_COMMUNE_UNKNOWN"
REASON_SPA_REGISTER_UNAVAILABLE: Final[str] = "SPECIAL_ZONES_SPA_REGISTER_UNAVAILABLE"
REASON_SPA_ZONES_NOT_LOCATED: Final[str] = "SPECIAL_ZONES_SPA_ZONES_NOT_LOCATED"
REASON_CLOSED_AREAS_NO_PUBLIC_SOURCE: Final[str] = "SPECIAL_ZONES_CLOSED_AREAS_NO_PUBLIC_SOURCE"
REASON_NOT_RECORDED: Final[str] = "SECTION_NOT_RECORDED"
REASON_FEATURE_DISABLED: Final[str] = "FEATURE_DISABLED"
REASON_UNEXPECTED_ERROR: Final[str] = "UNEXPECTED_ERROR"

# Zagadnienia, których sekcja NIE obejmuje (klucze etykiet w ``shared/labels.pl.json``, grupa ``special_zones_not_covered``).
NOT_COVERED: Final[tuple[str, ...]] = (
    "closed_areas",
    "spa_zone_boundaries",
    "aviation_zones",
    "cemetery_sanitary_zones_from_plans",
    "water_intake_protection_zones",
)

SPECIAL_ZONES_DISCLAIMER: Final[str] = (
    "Sekcja ma charakter informacyjny i nie jest opinią prawną, decyzją ani zaświadczeniem. Granice obszarów CPK pochodzą z załączników "
    "aktów prawnych (skala załączników nie jest podana w usłudze), a cmentarze z BDOT10k (szczegółowość mapy 1:10 000); obrys działki z EGiB jest "
    "wielokrotnie dokładniejszy, więc położenie jest pasmem tolerancji ±10 m, odległości są zaokrąglone do 10 m, a pola ani udziału przecięcia "
    "nie podajemy. Rejestr uzdrowisk Ministra Zdrowia wskazuje gminy, nie granice stref A, B i C. Terenów zamkniętych nie sprawdzono (oficjalna "
    "warstwa Geoportalu została wycofana). Brak wpisu w którejkolwiek podwarstwie nie dowodzi braku ograniczenia."
)


# --- dane źródłowe ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class CpkFeature:
    """Obiekt warstwy CPK (geometria w EPSG:2180)."""

    kind: CpkKind
    layer: str
    feature_id: str
    title: str | None
    legal_basis: str | None
    annex: str | None
    geometry: BaseGeometry


@dataclass(frozen=True)
class CemeteryFeature:
    """Cmentarz z BDOT10k (``OT_KUSC_A``); nazwa (tekst wolny) nie jest przechowywana."""

    feature_id: str
    kind: str
    geometry: BaseGeometry


@dataclass(frozen=True)
class SpaEntry:
    """Wpis rejestru uzdrowisk albo obszarów ochrony uzdrowiskowej; granice stref nie są częścią rejestru."""

    kind: SpaKind
    name: str
    commune_name: str | None
    county: str | None
    voivodeship: str | None
    legal_basis: str | None
    zone_a_ha: float | None
    zone_b_ha: float | None
    zone_c_ha: float | None
    total_ha: float | None


# --- wyniki pomiaru --------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class CpkCandidate:
    feature: CpkFeature
    relation: ZoneRelation
    distance_m: float | None  # None w pasie tolerancji; poza nim zaokrąglona do 10 m, nigdy 0
    clipped: BaseGeometry


@dataclass(frozen=True)
class CemeteryCandidate:
    feature: CemeteryFeature
    relation: ZoneRelation
    distance_m: float | None
    near_state: ThresholdState  # względem 50 m
    presence_state: ThresholdState  # względem 300 m
    clipped: BaseGeometry


@dataclass(frozen=True)
class CpkSummary:
    count: int
    counts_by_kind: dict[str, int]
    within_or_near_count: int
    nearest_distance_m: float | None
    pre_emption_within_or_near: bool


@dataclass(frozen=True)
class CemeterySummary:
    count: int
    within_or_near_count: int
    nearest_distance_m: float | None
    near_state: ThresholdState | None  # najgorszy (najbliższy) stan względem 50 m
    presence_state: ThresholdState | None


def round_distance_m(distance_m: float) -> float:
    """Odległość poza pasem tolerancji, zaokrąglona do najbliższych 10 m (połówki w górę); nigdy 0."""
    step = DISTANCE_ROUNDING_STEP_M
    return max(step, math.floor(distance_m / step + 0.5) * step)


def threshold_state(distance_m: float, threshold_m: float) -> ThresholdState:
    """Stan względem progu ustawowego przy niepewności położenia ±``POSITIONAL_TOLERANCE_M``.

    ``within`` — nawet po odjęciu tolerancji obiekt leży w progu; ``beyond`` — nawet po dodaniu tolerancji leży poza nim;
    ``threshold_band`` — wynik zależy od niepewności mapy i wymaga pomiaru geodezyjnego, a nie odczytu z tej sekcji.
    """
    if distance_m <= threshold_m - POSITIONAL_TOLERANCE_M:
        return "within"
    if distance_m > threshold_m + POSITIONAL_TOLERANCE_M:
        return "beyond"
    return "threshold_band"


_STATE_RANK: Final[dict[str, int]] = {"within": 0, "threshold_band": 1, "beyond": 2}


def measure_cpk(parcel: BaseGeometry, features: list[CpkFeature], radius_m: float) -> list[CpkCandidate]:
    """Relacja pasmowa i (poza pasem) zaokrąglona odległość każdego obszaru w promieniu; wynik od najbliższego."""
    window = parcel.buffer(radius_m)
    measured: list[tuple[float, CpkFeature]] = []
    for feature in features:
        if feature.geometry.is_empty:
            continue
        distance = float(parcel.distance(feature.geometry))
        if distance <= radius_m:
            measured.append((distance, feature))
    measured.sort(key=lambda pair: (pair[0], CPK_KIND_ORDER.index(pair[1].kind), pair[1].feature_id))
    result: list[CpkCandidate] = []
    for distance, feature in measured:
        near = distance <= POSITIONAL_TOLERANCE_M
        result.append(
            CpkCandidate(
                feature=feature,
                relation="within_or_near" if near else "outside",
                distance_m=None if near else round_distance_m(distance),
                clipped=feature.geometry.intersection(window),
            )
        )
    return result


def measure_cemeteries(parcel: BaseGeometry, features: list[CemeteryFeature], radius_m: float) -> list[CemeteryCandidate]:
    """Pasmo, odległość i stany względem progów 50 i 300 m dla cmentarzy w promieniu (+ tolerancja); od najbliższego."""
    reach = radius_m + POSITIONAL_TOLERANCE_M
    window = parcel.buffer(reach)
    measured: list[tuple[float, CemeteryFeature]] = []
    for feature in features:
        if feature.geometry.is_empty:
            continue
        distance = float(parcel.distance(feature.geometry))
        if distance <= reach:
            measured.append((distance, feature))
    measured.sort(key=lambda pair: (pair[0], pair[1].feature_id))
    result: list[CemeteryCandidate] = []
    for distance, feature in measured:
        near = distance <= POSITIONAL_TOLERANCE_M
        result.append(
            CemeteryCandidate(
                feature=feature,
                relation="within_or_near" if near else "outside",
                distance_m=None if near else round_distance_m(distance),
                near_state=threshold_state(distance, CEMETERY_NEAR_THRESHOLD_M),
                presence_state=threshold_state(distance, CEMETERY_PRESENCE_THRESHOLD_M),
                clipped=feature.geometry.intersection(window),
            )
        )
    return result


def summarize_cpk(items: list[CpkCandidate]) -> CpkSummary:
    counts: dict[str, int] = {kind: 0 for kind in CPK_KIND_ORDER}
    for item in items:
        counts[item.feature.kind] += 1
    outside = [item.distance_m for item in items if item.distance_m is not None]
    return CpkSummary(
        count=len(items),
        counts_by_kind=counts,
        within_or_near_count=sum(1 for item in items if item.relation == "within_or_near"),
        nearest_distance_m=min(outside) if outside and not any(i.relation == "within_or_near" for i in items) else None,
        pre_emption_within_or_near=any(i.feature.kind == "pre_emption" and i.relation == "within_or_near" for i in items),
    )


def _closest_state(states: list[ThresholdState]) -> ThresholdState:
    """Najbliższy próg (within < threshold_band < beyond) spośród cmentarzy."""
    result = states[0]
    for state in states[1:]:
        if _STATE_RANK[state] < _STATE_RANK[result]:
            result = state
    return result


def summarize_cemeteries(items: list[CemeteryCandidate]) -> CemeterySummary:
    if not items:
        return CemeterySummary(0, 0, None, None, None)
    in_band = [item for item in items if item.relation == "within_or_near"]
    outside = [item.distance_m for item in items if item.distance_m is not None]
    return CemeterySummary(
        count=len(items),
        within_or_near_count=len(in_band),
        nearest_distance_m=None if in_band else (min(outside) if outside else None),
        near_state=_closest_state([item.near_state for item in items]),
        presence_state=_closest_state([item.presence_state for item in items]),
    )
