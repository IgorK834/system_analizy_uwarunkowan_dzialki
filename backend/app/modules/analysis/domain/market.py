"""Domena kontekstu rynku nieruchomości z RCN (BK-802): obserwacje transakcji, filtry, deduplikacja i statystyki.

Moduł jest niezależny od HTTP, Pydantic i GIS. Wynik opisuje **obserwacje z okresu i próby**, a nie wycenę wskazanej
działki: mediana, kwartyle i zakres cen jednostkowych dla transakcji z jawnego okna czasu, promienia i rodzaju
nieruchomości, z liczebnością próby i okresem. Próba mniejsza niż ``MIN_SAMPLE_SIZE`` nie daje żadnych statystyk —
zamiast pozornej wyceny podaje powód.

Zasady (zmierzone na rzeczywistych odpowiedziach usługi RCN GUGiK, 2026-11-04):

* **Deduplikacja.** Jedna transakcja występuje w usłudze wielokrotnie: raz na każdą działkę/budynek/lokal wchodzący w
  skład jednej nieruchomości (zmierzono 11 działek jednej nieruchomości 1,07 ha z tą samą ceną 61,5 mln zł) oraz w kilku
  wersjach (``TRAN_WERSJA_ID``). Obserwacją jest para (transakcja, nieruchomość): zostaje najnowsza wersja
  transakcji, a wiersze o tej samej sygnaturze nieruchomości są jedną obserwacją.
* **Jednostki — jedna jednostka wyniku: m².** Usługa RCN agreguje źródła powiatowe i nie deklaruje jednostki powierzchni
  gruntu: bywa hektar (``0,0893`` = 893 m²) albo metr kwadratowy (zmierzono: Kraków i Pisz — ha, Legnica — m²). Jednostka
  *źródła* jest więc tylko krokiem wejściowym — katalog źródeł (``field_units``) podaje wartość domyślną, a ``infer_area_unit``
  ustala ją dla odpowiedzi z geometrii obiektów; niejednoznaczność oznacza błąd kontraktu (bez cen). Zaraz po tym kroku
  **każda powierzchnia w obserwacjach, mianowniku ceny i wyniku jest w m²** (``AREA_UNIT``); w wyniku jednostka źródła
  zostaje wyłącznie jako ślad pochodzenia (``MarketAnalysis.source_unit``), nigdy jako jednostka wartości.
* **Mianownik ceny za m².** Cena jednostkowa powstaje tylko dla pełnego prawa (udział ``1/1``) i tylko z powierzchni
  właściwej dla rodzaju: powierzchnia gruntu nieruchomości (grunt), użytkowa (lokal, budynek). Udział ułamkowy, brak
  powierzchni, brak ceny nieruchomości, lokal z pomieszczeniami przynależnymi (cena obejmuje także je) i nieprawidłowe
  liczby dają obserwację policzoną, ale wykluczoną z cen jednostkowych — z kodem przyczyny.
* **Rodzaj transakcji.** Do cen wchodzi wyłącznie wolny rynek; sprzedaż bezprzetargowa, przetargowa, egzekucyjna, na cel
  publiczny i z bonifikatą są liczone osobno i nie mieszają się z rynkiem.
* **Waluta.** RCN podaje ceny brutto w złotych bez atrybutu waluty; wynik zawsze niesie ``PLN`` i ``brutto``.
* Wartość ``null`` (brak) nie jest zerem: brak ceny lub powierzchni nigdy nie trafia do statystyk jako 0.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from fractions import Fraction
from typing import Final, Literal

MARKET_SOURCE_ID: Final[str] = "rcn_wfs"
MIN_SAMPLE_SIZE: Final[int] = 5
CURRENCY: Final[str] = "PLN"
PRICE_BASIS: Final[str] = "brutto"
PRICE_UNIT_LABEL: Final[str] = "PLN/m²"
QUANTILE_METHOD: Final[str] = "interpolacja liniowa (typ 7, jak numpy.percentile)"
# Jedyna jednostka powierzchni w wyniku; ``AREA_UNIT_FACTORS`` to przeliczniki jednostek ŹRÓDŁA na m² (krok wejściowy).
AREA_UNIT: Final[str] = "m2"
AREA_UNIT_LABEL: Final[str] = "m²"
AREA_UNIT_FACTORS: Final[dict[str, float]] = {"m2": 1.0, "ha": 10_000.0}
# Dopuszczalna rozbieżność powierzchni ewidencyjnej względem geometrii obiektu przy kontroli jednostki.
UNIT_CHECK_RATIO_MIN: Final[float] = 0.6
UNIT_CHECK_RATIO_MAX: Final[float] = 1.6
# Odsetek obserwacji niezgodnych z kontrolą jednostki, od którego uznajemy, że kontrakt się zmienił.
UNIT_CHECK_FAILURE_SHARE: Final[float] = 0.5

PropertyKind = Literal["land_unbuilt", "land_built", "unit", "building"]
PROPERTY_KINDS: Final[tuple[str, ...]] = ("land_unbuilt", "land_built", "unit", "building")
PROPERTY_KIND_LABELS: Final[dict[str, str]] = {
    "land_unbuilt": "grunt niezabudowany",
    "land_built": "grunt zabudowany (cena obejmuje budynki)",
    "unit": "lokal",
    "building": "budynek",
}
# Atrybut powierzchni (mianownik), którego jednostkę musi potwierdzać katalog źródeł (``field_units``) — bez tego brak statystyk.
UNIT_FIELD_BY_KIND: Final[dict[str, str]] = {
    "land_unbuilt": "NIER_POW_GRUNTU",
    "land_built": "NIER_POW_GRUNTU",
    "unit": "LOK_POW_UZYT",
    "building": "BUD_POW_UZYT",
}
# Mianownik ceny jednostkowej per rodzaj — jawnie nazwany, by statystyki różnych rodzajów nie były mieszane.
DENOMINATOR_LABELS: Final[dict[str, str]] = {
    "land_unbuilt": "powierzchnia gruntu nieruchomości",
    "land_built": "powierzchnia gruntu nieruchomości (cena zawiera zabudowę)",
    "unit": "powierzchnia użytkowa lokalu",
    "building": "powierzchnia użytkowa budynku",
}

NIER_BY_KIND: Final[dict[str, str]] = {
    "land_unbuilt": "nieruchomoscGruntowaNiezabudowana",
    "land_built": "nieruchomoscGruntowaZabudowana",
    "unit": "nieruchomoscLokalowa",
    "building": "nieruchomoscBudynkowa",
}
LAYER_BY_KIND: Final[dict[str, str]] = {
    "land_unbuilt": "dzialki",
    "land_built": "dzialki",
    "unit": "lokale",
    "building": "budynki",
}
OWNERSHIP_RIGHTS: Final[frozenset[str]] = frozenset(
    {"wlasnoscNieruchomosciGruntowej", "wlasnoscLokaluWrazZPrawemZwiazanym", "wlasnoscBudynkuWrazZPrawemZwiazanym"}
)
FREE_MARKET: Final[str] = "wolnyRynek"
TRANSACTION_TYPE_LABELS: Final[dict[str, str]] = {
    "wolnyRynek": "wolny rynek",
    "sprzedazBezprzetargowa": "sprzedaż bezprzetargowa",
    "sprzedazPrzetargowa": "sprzedaż przetargowa",
    "sprzedazWPostepowaniuEgzekucyjnym": "sprzedaż w postępowaniu egzekucyjnym",
    "sprzedazNaCelPubliczny": "sprzedaż na cel publiczny",
    "sprzedazZBonifikata": "sprzedaż z bonifikatą",
}

# Kody przyczyn.
REASON_SAMPLE_TOO_SMALL: Final[str] = "MARKET_SAMPLE_TOO_SMALL"
REASON_NO_TRANSACTIONS: Final[str] = "MARKET_NO_TRANSACTIONS_IN_SCOPE"
REASON_NO_COVERAGE: Final[str] = "MARKET_NO_COVERAGE"
REASON_NOT_FREE_MARKET: Final[str] = "MARKET_NOT_FREE_MARKET"
REASON_PARTIAL_SHARE: Final[str] = "MARKET_PARTIAL_SHARE"
REASON_NO_AREA: Final[str] = "MARKET_NO_DENOMINATOR_AREA"
REASON_NO_PRICE: Final[str] = "MARKET_NO_PROPERTY_PRICE"
REASON_NOT_OWNERSHIP: Final[str] = "MARKET_RIGHT_NOT_OWNERSHIP"
REASON_APPURTENANT: Final[str] = "MARKET_UNIT_WITH_APPURTENANT_PREMISES"
REASON_UNIT_MISMATCH: Final[str] = "MARKET_AREA_UNIT_MISMATCH"
REASON_RESULT_LIMIT: Final[str] = "MARKET_RESULT_LIMIT_EXCEEDED"
REASON_TIMEOUT: Final[str] = "MARKET_SERVICE_TIMEOUT"
REASON_SERVICE_ERROR: Final[str] = "MARKET_SERVICE_ERROR"
REASON_CONTRACT_MISMATCH: Final[str] = "MARKET_CONTRACT_MISMATCH"
REASON_CONTRACT_REQUIRED: Final[str] = "MARKET_CONTRACT_REQUIRED"
REASON_NOT_APPLICABLE: Final[str] = "MARKET_NOT_APPLICABLE_NO_PARCEL"
REASON_UNEXPECTED_ERROR: Final[str] = "UNEXPECTED_ERROR"
REASON_NOT_RECORDED: Final[str] = "SECTION_NOT_RECORDED"

MARKET_INTERPRETATION_NOTE: Final[str] = (
    "Obserwacje transakcji z Rejestru Cen Nieruchomości z podanego okresu, promienia i rodzaju nieruchomości. "
    "To statystyka próby, nie wycena wskazanej działki: ceny zależą m.in. od położenia, stanu prawnego i zabudowy, "
    "a rejestr może być niepełny lub opóźniony. Wynik nie jest oceną inwestycyjną."
)
MARKET_PERSONAL_DATA_POLICY: Final[str] = (
    "Z rejestru odczytywane są wyłącznie atrybuty nieosobowe z listy dozwolonej. Strony transakcji, twórca i numer "
    "dokumentu, opis nieruchomości i adresy nie są zapisywane ani udostępniane."
)

# Atrybuty warstw RCN, które wolno odczytać; wszystko inne (strony, notariusz, opisy, adresy) jest odrzucane w parserze.
ALLOWED_ATTRIBUTES: Final[frozenset[str]] = frozenset(
    {
        "TERYT", "TRAN_LOKALNY_ID_IIP", "TRAN_WERSJA_ID", "TRAN_RODZAJ_TRANS", "TRAN_RODZAJ_RYNKU", "TRAN_CENA_BRUTTO",
        "DOK_DATA", "NIER_RODZAJ", "NIER_PRAWO", "NIER_UDZIAL", "NIER_POW_GRUNTU", "NIER_CENA_BRUTTO",
        "DZI_ID_DZIALKI", "DZI_POW_EWID", "LOK_POW_UZYT", "LOK_POW_PRZYN", "LOK_CENA_BRUTTO", "BUD_POW_UZYT",
        "BUD_CENA_BRUTTO",
    }
)
# Atrybuty osobowe lub opisowe znane z kontraktu — nigdy nie trafiają do wyniku (lista obronna dla testu własności).
PERSONAL_ATTRIBUTES: Final[tuple[str, ...]] = (
    "TRAN_SPRZEDAJACY", "TRAN_KUPUJACY", "DOK_OZNACZENIE", "DOK_TWORCA", "NIER_OPIS", "DZI_ADRES", "BUD_ADRES",
    "LOK_ADRES", "DZI_INFO", "BUD_INFO", "LOK_INFO", "TRAN_OZNACZENIE_TRANS",
)

_SHARE = re.compile(r"^\s*(\d+)\s*/\s*(\d+)\s*$")
_NUMBER = re.compile(r"^\d+(?:[.,]\d+)?$")


@dataclass(frozen=True)
class MarketQuery:
    """Jawne parametry zapytania — zapisywane w wyniku, by statystyka była odtwarzalna."""

    kind: str
    radius_m: float
    window_months: int
    reference_date: date

    @property
    def window_start(self) -> date:
        """Początek okna: ``window_months`` miesięcy kalendarzowych wstecz od daty odniesienia (włącznie)."""
        month_index = self.reference_date.year * 12 + (self.reference_date.month - 1) - self.window_months
        year, month = divmod(month_index, 12)
        day = min(self.reference_date.day, _days_in_month(year, month + 1))
        return date(year, month + 1, day)


def _days_in_month(year: int, month: int) -> int:
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    return (nxt - timedelta(days=1)).day


@dataclass(frozen=True)
class RcnRecord:
    """Wiersz warstwy RCN po odfiltrowaniu atrybutów spoza listy dozwolonej; ``distance_m`` liczy adapter z geometrii."""

    transaction_id: str
    version: str | None
    transaction_type: str | None
    market_type: str | None
    document_date: date | None
    nier_kind: str | None
    right: str | None
    share_raw: str | None
    land_area_raw: str | None
    property_price_raw: str | None
    transaction_price_raw: str | None
    parcel_identifier: str | None
    parcel_area_raw: str | None
    unit_area_raw: str | None
    appurtenant_area_raw: str | None
    layer_price_raw: str | None
    building_area_raw: str | None
    geometry_area_sqm: float | None
    distance_m: float | None
    ignored_attributes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Observation:
    """Jedna transakcja-nieruchomość po deduplikacji, z ceną jednostkową albo kodem wykluczenia."""

    transaction_id: str
    document_date: date
    transaction_type: str
    distance_m: float
    property_price: float | None
    area_sqm: float | None
    unit_price: float | None
    exclusion_code: str | None


@dataclass(frozen=True)
class PriceStatistics:
    """Statystyki cen jednostkowych próby; ``None`` w całości, gdy próba jest za mała."""

    median: float
    q1: float
    q3: float
    minimum: float
    maximum: float


@dataclass(frozen=True)
class GroupResult:
    kind: str
    label: str
    denominator: str
    transaction_count: int
    free_market_count: int
    priced_count: int
    excluded: dict[str, int]
    non_market: dict[str, int]
    period_start: date | None
    period_end: date | None
    statistics: PriceStatistics | None
    hidden_reason: str | None
    min_sample_size: int = MIN_SAMPLE_SIZE
    # Mediana powierzchni mianownika próby cen [m²]; jak statystyki cen — ukryta przy próbie mniejszej niż ``min_sample_size``.
    median_area_sqm: float | None = None


@dataclass(frozen=True)
class MarketAnalysis:
    query: MarketQuery
    groups: tuple[GroupResult, ...]
    raw_rows: int
    duplicates_collapsed: int
    old_versions_dropped: int
    outside_scope: dict[str, int] = field(default_factory=dict)
    unit_check_failures: int = 0
    unit_check_total: int = 0
    source_unit: str = "ha"  # jednostka powierzchni w ODPOWIEDZI usługi (ślad pochodzenia); wartości wyniku są w m²
    unit_inferred: bool = False
    unit_unresolved: bool = False

    @property
    def unit_contract_broken(self) -> bool:
        """Jednostki nie da się ustalić (wiersze niezgodne z geometrią w żadnej jednostce) — nie liczymy cen."""
        return self.unit_unresolved


def parse_decimal(raw: str | None) -> float | None:
    """Liczba nieujemna z zapisu tekstowego; pusty, nieliczbowy i nieskończony zapis to ``None`` (nie zero)."""
    if raw is None:
        return None
    text = " ".join(raw.split())
    if not text or not _NUMBER.fullmatch(text):
        return None
    value = float(text.replace(",", "."))
    return value if math.isfinite(value) else None


def parse_share(raw: str | None) -> Fraction | None:
    match = _SHARE.fullmatch(raw or "")
    if not match or int(match.group(2)) == 0:
        return None
    return Fraction(int(match.group(1)), int(match.group(2)))


def quantile(sorted_values: list[float], fraction: float) -> float:
    """Kwantyl metodą interpolacji liniowej (typ 7) dla posortowanej, niepustej listy."""
    if not sorted_values:
        raise ValueError("Kwantyl wymaga niepustej próby.")
    position = (len(sorted_values) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return sorted_values[lower]
    return sorted_values[lower] + (sorted_values[upper] - sorted_values[lower]) * (position - lower)


def price_statistics(values: list[float]) -> PriceStatistics:
    ordered = sorted(values)
    return PriceStatistics(
        median=quantile(ordered, 0.5),
        q1=quantile(ordered, 0.25),
        q3=quantile(ordered, 0.75),
        minimum=ordered[0],
        maximum=ordered[-1],
    )


def check_area_unit(record: RcnRecord, unit: str) -> bool | None:
    """Kontrola jednostki: powierzchnia ewidencyjna działki × współczynnik ≈ pole geometrii obiektu.

    ``None`` — nie da się sprawdzić (brak powierzchni albo geometrii); ``False`` — rozbieżność (np. usługa zaczęła
    podawać m² zamiast ha). Tylko warstwa działek niesie powierzchnię ewidencyjną porównywalną z geometrią.
    """
    factor = AREA_UNIT_FACTORS.get(unit)
    area = parse_decimal(record.parcel_area_raw)
    if factor is None or area is None or area <= 0 or not record.geometry_area_sqm or record.geometry_area_sqm <= 0:
        return None
    ratio = area * factor / record.geometry_area_sqm
    return UNIT_CHECK_RATIO_MIN <= ratio <= UNIT_CHECK_RATIO_MAX


@dataclass(frozen=True)
class UnitInference:
    """Jednostka powierzchni gruntu ustalona z geometrii obiektów odpowiedzi (``None`` — brak jednoznacznej jednostki)."""

    unit: str | None
    checks: int
    support: dict[str, float]


UNIT_INFERENCE_MIN_SHARE: Final[float] = 0.8


def infer_area_unit(records: list[RcnRecord]) -> UnitInference:
    """Ustala jednostkę powierzchni ewidencyjnej porównując ją z polem geometrii obiektu (``ha`` albo ``m2``).

    RCN agreguje źródła powiatowe i jednostka bywa różna (zmierzono 2026-11-04: Kraków i Pisz — hektary, Legnica — metry
    kwadratowe), więc stała z katalogu nie wystarcza. Jednostka jest przyjęta tylko wtedy, gdy DOKŁADNIE jedna z nich zgadza się
    z geometrią w co najmniej ``UNIT_INFERENCE_MIN_SHARE`` sprawdzalnych wierszy; brak sprawdzalnych wierszy daje ``checks=0``.
    """
    support: dict[str, float] = {}
    checks = 0
    for unit in AREA_UNIT_FACTORS:
        verdicts = [v for r in records if (v := check_area_unit(r, unit)) is not None]
        checks = max(checks, len(verdicts))
        support[unit] = sum(verdicts) / len(verdicts) if verdicts else 0.0
    fitting = [u for u, share in support.items() if share >= UNIT_INFERENCE_MIN_SHARE]
    return UnitInference(fitting[0] if len(fitting) == 1 else None, checks, support)


def _property_signature(record: RcnRecord) -> tuple[str | None, ...]:
    return (
        record.transaction_id, record.nier_kind, record.right, record.share_raw, record.land_area_raw,
        record.property_price_raw, record.layer_price_raw, record.unit_area_raw, record.building_area_raw,
    )


def _in_scope(record: RcnRecord, query: MarketQuery, outside: dict[str, int]) -> bool:
    if record.document_date is None:
        outside["NO_DOCUMENT_DATE"] += 1
        return False
    if record.document_date > query.reference_date:
        outside["FUTURE_DATE"] += 1
        return False
    if record.document_date < query.window_start:
        outside["BEFORE_WINDOW"] += 1
        return False
    if record.distance_m is None or record.distance_m > query.radius_m:
        outside["OUTSIDE_RADIUS"] += 1
        return False
    if record.nier_kind != NIER_BY_KIND[query.kind]:
        outside["OTHER_PROPERTY_KIND"] += 1
        return False
    return True


def _price_and_area(record: RcnRecord, kind: str, area_unit: str) -> tuple[float | None, float | None, str | None]:
    """(cena nieruchomości, powierzchnia [m²], kod wykluczenia z ceny jednostkowej)."""
    price = parse_decimal(record.layer_price_raw if kind in {"unit", "building"} and record.layer_price_raw else record.property_price_raw)
    factor = AREA_UNIT_FACTORS[area_unit]
    if kind in {"land_unbuilt", "land_built"}:
        raw_area = record.land_area_raw
    elif kind == "unit":
        raw_area = record.unit_area_raw
    else:
        raw_area = record.building_area_raw
    area_value = parse_decimal(raw_area)
    area = area_value * factor if area_value is not None else None
    if record.right not in OWNERSHIP_RIGHTS:
        return price, area, REASON_NOT_OWNERSHIP
    share = parse_share(record.share_raw)
    if share is None or share != 1:
        return price, area, REASON_PARTIAL_SHARE
    if price is None or price <= 0:
        return price, area, REASON_NO_PRICE
    if kind == "unit" and (parse_decimal(record.appurtenant_area_raw) or 0) > 0:
        return price, area, REASON_APPURTENANT
    if area is None or area <= 0:
        return price, area, REASON_NO_AREA
    return price, area, None


def analyze_records(records: list[RcnRecord], query: MarketQuery, *, area_unit: str = "ha") -> MarketAnalysis:
    """Filtruje, deduplikuje i liczy statystyki jednego rodzaju nieruchomości w jawnym oknie i promieniu."""
    if query.kind not in PROPERTY_KINDS:
        raise ValueError(f"Nieznany rodzaj nieruchomości: {query.kind}")
    if area_unit not in AREA_UNIT_FACTORS:
        raise ValueError(f"Nieznana jednostka powierzchni: {area_unit}")
    outside: dict[str, int] = defaultdict(int)
    declared_unit = area_unit
    inferred = unresolved = False
    if query.kind in {"land_unbuilt", "land_built"}:
        inference = infer_area_unit(records)
        if inference.unit is not None:
            inferred = inference.unit != declared_unit
            area_unit = inference.unit
        elif inference.checks > 0:
            unresolved = True
    unit_total = unit_failures = 0
    for record in records:
        verdict = check_area_unit(record, area_unit)
        if verdict is not None:
            unit_total += 1
            unit_failures += 0 if verdict else 1

    latest: dict[str, str] = {}
    for record in records:
        if record.version and record.version > latest.get(record.transaction_id, ""):
            latest[record.transaction_id] = record.version
    current = [r for r in records if not r.version or r.version == latest.get(r.transaction_id, r.version)]
    old_versions = len(records) - len(current)

    scoped = [r for r in current if _in_scope(r, query, outside)]
    unique: dict[tuple[str | None, ...], RcnRecord] = {}
    for record in scoped:
        key = _property_signature(record)
        kept = unique.get(key)
        if kept is None or (record.distance_m or 0) < (kept.distance_m or 0):
            unique[key] = record
    duplicates = len(scoped) - len(unique)

    observations = [_observation(record, query.kind, area_unit) for record in unique.values()]
    return MarketAnalysis(
        query=query,
        groups=(_group(query.kind, observations),),
        raw_rows=len(records),
        duplicates_collapsed=duplicates,
        old_versions_dropped=old_versions,
        outside_scope=dict(outside),
        unit_check_failures=unit_failures,
        unit_check_total=unit_total,
        source_unit=area_unit,
        unit_inferred=inferred,
        unit_unresolved=unresolved,
    )


def _observation(record: RcnRecord, kind: str, area_unit: str) -> Observation:
    price, area, exclusion = _price_and_area(record, kind, area_unit)
    transaction_type = record.transaction_type or "unknown"
    if exclusion is None and transaction_type != FREE_MARKET:
        exclusion = REASON_NOT_FREE_MARKET
    unit_price = price / area if exclusion is None and price is not None and area else None
    if record.document_date is None or record.distance_m is None:  # zabezpieczenie: filtr zakresu tego nie przepuszcza
        raise ValueError("Obserwacja wymaga daty dokumentu i odległości.")
    return Observation(
        record.transaction_id, record.document_date, transaction_type, record.distance_m, price, area, unit_price, exclusion
    )


def _group(kind: str, observations: list[Observation]) -> GroupResult:
    free = [o for o in observations if o.transaction_type == FREE_MARKET]
    non_market: dict[str, int] = defaultdict(int)
    for item in observations:
        if item.transaction_type != FREE_MARKET:
            non_market[item.transaction_type] += 1
    excluded: dict[str, int] = defaultdict(int)
    for item in free:
        if item.exclusion_code:
            excluded[item.exclusion_code] += 1
    priced = [o for o in free if o.unit_price is not None]
    dates = [o.document_date for o in observations]
    statistics: PriceStatistics | None = None
    median_area: float | None = None
    hidden: str | None = None
    if len(priced) >= MIN_SAMPLE_SIZE:
        statistics = price_statistics([o.unit_price for o in priced if o.unit_price is not None])
        median_area = quantile(sorted(o.area_sqm for o in priced if o.area_sqm is not None), 0.5)
    elif not observations:
        hidden = REASON_NO_TRANSACTIONS
    else:
        hidden = REASON_SAMPLE_TOO_SMALL
    return GroupResult(
        kind=kind,
        label=PROPERTY_KIND_LABELS[kind],
        denominator=DENOMINATOR_LABELS[kind],
        transaction_count=len(observations),
        free_market_count=len(free),
        priced_count=len(priced),
        excluded=dict(excluded),
        non_market=dict(non_market),
        period_start=min(dates) if dates else None,
        period_end=max(dates) if dates else None,
        statistics=statistics,
        hidden_reason=hidden,
        median_area_sqm=median_area,
    )
