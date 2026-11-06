"""Domena dostępności (BK-803): tryby, progi czasu, wynik trasy i izochrony oraz jawne założenia.

Moduł jest niezależny od HTTP i GIS. Odległość w linii prostej, czas trasy po sieci i izochrona to **trzy różne rzeczy**:
izochrona nie jest buforem kołowym — to obszar osiągalny po sieci w budżecie czasu, a brak połączenia daje
``reachable=False`` z ``duration_s=None`` (nigdy czas 0). Wynik zawsze niesie wersję silnika, sieci i profilu, punkt startu
oraz sposób przyciągnięcia (snapping) do sieci.

Dostawca (``docs/data_sources/accessibility_research.md``, 2026-11-05): **sieć dróg i punkty usług z BDOT10k** (GUGiK, dane
otwarte, już zaimportowane lokalnie — ``bdot_roads`` i ``bdot_buildings``). Silnik grafowy jest zweryfikowany na grafie kontrolnym
z barierą, a sieć rzeczywista — na paczce powiatu Kraków. Bez aktywnego wydania BDOT10k w otoczeniu punktu startu wynik to
``no_coverage`` (nigdy „brak usług”); bez potwierdzonego źródła — ``unavailable`` z ``ACCESSIBILITY_CONTRACT_NOT_CONFIRMED``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final, Literal

ACCESSIBILITY_SOURCE_ID: Final[str] = "bdot10k"
RouteMode = Literal["walk", "car"]
MODES: Final[tuple[str, ...]] = ("walk", "car")
MODE_LABELS: Final[dict[str, str]] = {"walk": "pieszo", "car": "samochodem"}
ISOCHRONE_MINUTES: Final[tuple[int, ...]] = (5, 10, 15)
MAX_SNAP_DISTANCE_M: Final[float] = 150.0
ISOCHRONE_BUFFER_M: Final[float] = 25.0
ENGINE_VERSION: Final[str] = "graph-dijkstra/1.0"
# Promień pobieranej sieci wokół punktu startu [m]; izochrona dojazdu sięgająca jego granicy jest oznaczana jako obcięta.
NETWORK_RADIUS_M: Final[float] = 12_000.0
NETWORK_EDGE_MARGIN_M: Final[float] = 400.0

REASON_CONTRACT_NOT_CONFIRMED: Final[str] = "ACCESSIBILITY_CONTRACT_NOT_CONFIRMED"
REASON_NOT_APPLICABLE: Final[str] = "ACCESSIBILITY_NOT_APPLICABLE_NO_PARCEL"
REASON_NO_SNAP: Final[str] = "ACCESSIBILITY_START_NOT_SNAPPABLE"
REASON_NO_ROUTE: Final[str] = "ACCESSIBILITY_NO_ROUTE"
REASON_NO_NETWORK: Final[str] = "ACCESSIBILITY_NO_NETWORK_COVERAGE"
REASON_STOPS_NOT_IMPORTED: Final[str] = "ACCESSIBILITY_STOPS_NOT_IMPORTED"
REASON_PROVIDER_ERROR: Final[str] = "ACCESSIBILITY_PROVIDER_ERROR"
REASON_NOT_RECORDED: Final[str] = "SECTION_NOT_RECORDED"
REASON_UNEXPECTED_ERROR: Final[str] = "UNEXPECTED_ERROR"

ACCESSIBILITY_INTERPRETATION_NOTE: Final[str] = (
    "Czas dojścia lub dojazdu jest modelem trasy po sieci o podanych założeniach (prędkości, klasy dróg, zamknięcia), a nie "
    "odległością w linii prostej ani gwarancją dostępności. Niedostępność dostawcy routingu nie oznacza braku usług ani "
    "braku połączenia."
)

# Założenia prędkości (km/h) per tryb i klasa drogi — jawne, zapisywane w wyniku; klasa spoza tabeli jest niedostępna dla trybu.
# Klucze ``path``/``local``/``main`` dotyczą grafu kontrolnego w testach; klasy BDOT10k (``klasaDrogi``) mają prędkości MODELOWE
# (założenie projektowe, nie atrybut źródła — BDOT10k nie niesie prędkości, kierunkowości ani zamknięć). Pieszo: wszystkie klasy
# poza autostradą i drogą ekspresową (zakaz ruchu pieszych); droga wewnętrzna jest uwzględniona, choć dostęp może być ograniczony.
SPEEDS_KMH: Final[dict[str, dict[str, float]]] = {
    "walk": {
        "path": 4.8, "local": 4.8, "main": 4.8,
        "droga główna ruchu przyśpieszonego": 4.8, "droga główna": 4.8, "droga zbiorcza": 4.8, "droga lokalna": 4.8,
        "droga dojazdowa": 4.8, "droga wewnętrzna": 4.8,
        # Ścieżki piesze BDOT10k (OT_SKRP_L, BK-803): tylko piesi; samochód ich nie widzi (brak wpisu = klasa niedostępna dla trybu).
        "aleja lub pasaż": 4.8, "ścieżka": 4.8, "droga dla rowerów": 4.8,
    },
    "car": {
        "local": 30.0, "main": 50.0,
        "autostrada": 80.0, "droga ekspresowa": 80.0, "droga główna ruchu przyśpieszonego": 50.0, "droga główna": 40.0,
        "droga zbiorcza": 35.0, "droga lokalna": 30.0, "droga dojazdowa": 20.0, "droga wewnętrzna": 15.0,
    },
}
PROFILE_VERSION: Final[str] = "profiles/1.2-bdot10k"  # 1.2: ścieżki piesze (OT_SKRP_L) w sieci pieszej

# Kategorie punktów usług: z funkcji budynków BDOT10k (nazwa/adres placówki nie jest w źródle) i — od BK-803 — przystanki z klasy
# OT_OIKM_P (tylko rodzaj, bez nazwy). Wydanie bez zaimportowanej klasy nie ma kategorii ``stop``, co wynik podaje jawnie.
POI_CATEGORIES: Final[tuple[str, ...]] = ("school", "health", "shop")
STOP_CATEGORY: Final[str] = "stop"  # przystanki z OT_OIKM_P (BK-803) — dostępna tylko dla wydań z zaimportowaną klasą
POI_CATEGORY_LABELS: Final[dict[str, str]] = {
    "school": "szkoły i przedszkola", "health": "opieka zdrowotna", "shop": "handel i usługi", "stop": "przystanki",
}
POI_FUNCTION_PATTERNS: Final[dict[str, str]] = {
    "school": r"przedszkole|szkoła podstawowa|szkoła ponadpodstawowa|szkoła wyższa|żłobek",
    "health": r"szpital|placówka ochrony zdrowia|apteka",
    "shop": r"dom towarowy lub handlowy|obiekt handlowo-usługowy",
}


class RequestBudgetExceeded(Exception):
    """Przekroczono limit zapytań routingu na analizę — dostawca nie jest odpytywany dalej."""


class ProviderUnavailable(Exception):
    """Źródło sieci lub punktów usług nie odpowiada (baza, limit czasu) — to nie jest „brak usług” ani „brak połączenia”."""


@dataclass(frozen=True)
class GraphEdge:
    start: str
    end: str
    length_m: float
    road_class: str
    coords: tuple[tuple[float, float], ...]
    oneway: bool = False
    closed: bool = False
    elevated: bool = False  # odcinek ponad lub pod powierzchnią gruntu: nie łączy się z odcinkami „w poziomie” przez T-skrzyżowanie


@dataclass(frozen=True)
class RoadGraph:
    """Sieć drogowa w EPSG:2180 (easting, northing) z wersją — cache i wyniki wiążą się z tą wersją."""

    nodes: dict[str, tuple[float, float]]
    edges: tuple[GraphEdge, ...]
    version: str


@dataclass(frozen=True)
class Snap:
    """Jawny wynik przyciągnięcia punktu do sieci: węzeł, odległość i punkt źródłowy."""

    node_id: str
    snapped: tuple[float, float]
    distance_m: float
    origin: tuple[float, float]


@dataclass(frozen=True)
class RouteResult:
    """Wynik trasy dostawcy; ``reachable=False`` ma ``duration_s``/``distance_m`` równe ``None`` (nie 0)."""

    mode: str
    duration_s: float | None
    distance_m: float | None
    reachable: bool
    geometry: tuple[tuple[float, float], ...]
    source: str
    version: str
    reason_code: str | None = None


@dataclass(frozen=True)
class IsochroneResult:
    mode: str
    minutes: int
    area_sqm: float
    reachable_nodes: int
    geometry: tuple[tuple[tuple[float, float], ...], ...]  # pierścienie zewnętrzne wielokąta(ów) w EPSG:2180


@dataclass(frozen=True)
class PoiPoint:
    poi_id: str
    category: str
    name: str | None
    x: float
    y: float
    source: str
    version: str
    kind: str | None = None  # podtyp ze źródła (np. „przedszkole”) — BDOT10k nie niesie nazw placówek


@dataclass(frozen=True)
class PoiRoute:
    poi: PoiPoint
    straight_line_m: float
    route: RouteResult


@dataclass(frozen=True)
class ModeResult:
    mode: str
    snap: Snap | None
    isochrones: tuple[IsochroneResult, ...] = ()
    poi_routes: tuple[PoiRoute, ...] = ()
    reason_code: str | None = None
    assumptions: tuple[str, ...] = field(default_factory=tuple)
    truncated_minutes: tuple[int, ...] = ()  # progi, których izochrona sięga granicy pobranej sieci (wynik zaniżony)


def assumptions_for(mode: str, paths_included: bool = False) -> tuple[str, ...]:
    bdot = {cls: speed for cls, speed in SPEEDS_KMH[mode].items() if cls.startswith(("auto", "droga"))}
    speeds = ", ".join(f"{cls} {speed:g} km/h" for cls, speed in bdot.items())
    if mode == "walk":
        speeds = f"{next(iter(bdot.values())):g} km/h na wszystkich klasach dróg poza autostradą i drogą ekspresową"
    return (
        f"tryb {MODE_LABELS[mode]}: prędkości modelowe wg klasy drogi BDOT10k (założenie projektowe, nie atrybut źródła) — {speeds}",
        (
            "sieć: osie jezdni BDOT10k (kategoria istnienia „eksploatowany”) oraz ścieżki piesze i rowerowe (OT_SKRP_L), z węzłami na T-skrzyżowaniach"
            if paths_included and mode == "walk"
            else "sieć: osie jezdni BDOT10k (kategoria istnienia „eksploatowany”)"
            + ("; samochód nie korzysta ze ścieżek pieszych" if paths_included else "; ścieżki piesze i rowerowe (OT_SKRP_L) nie są w tym wydaniu")
        ),
        "czas = długość odcinka / prędkość klasy; bez korków, świateł, skrzyżowań i nachylenia",
        f"punkt startu przyciągany do najbliższego węzła sieci dostępnej dla trybu (maks. {MAX_SNAP_DISTANCE_M:g} m); odcinki dojścia "
        "do sieci (start i cel) liczone w linii prostej z prędkością najwolniejszej klasy trybu",
        "odcinki zamknięte są pomijane; BDOT10k nie niesie jednokierunkowości ani zamknięć, więc nie są modelowane",
        f"izochrona = obszar odcinków osiągalnych po sieci w budżecie czasu, z buforem {ISOCHRONE_BUFFER_M:g} m (nie okrąg); obrys uproszczony o 5 m",
    )
