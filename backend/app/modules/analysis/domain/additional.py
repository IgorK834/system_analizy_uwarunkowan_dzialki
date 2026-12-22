"""Dodatkowe uwarunkowania środowiskowe i terenowe (BK-805): macierz ośmiu klas, statusy i reguły włączenia.

Macierz jest jedynym źródłem prawdy o tym, które klasy są policzalne: każda ma źródło, jednostkę, skalę/czas, kontrakt,
licencję, możliwość obliczenia, status i ograniczenia. Klasa bez potwierdzonego kontraktu ma status ``research`` i jest
wyłączona z wniosków — sekcja nie milczy o niej, tylko jawnie pokazuje ``research`` z powodem. Inne kategorie niż osiem
poniżej wymagają jawnego rozszerzenia macierzy (nie ma wpisu „inne”). Wartość przecięcia wektorowego, wartość rastrowa i wynik
modelu są odrębnymi rodzajami (``value_kind``); WMS jest wyłącznie podglądem i nigdy nie niesie pól obliczeniowych.

Zasady wspólne: brak danych ≠ brak ograniczenia, awaria usługi nie staje się „brak ograniczenia”, ``null`` ≠ 0.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

CategoryKey = Literal["noise", "air_quality", "geology", "hydrogeology", "soils", "forests", "sunlight", "landslides"]
CATEGORY_KEYS: Final[tuple[str, ...]] = (
    "noise", "air_quality", "geology", "hydrogeology", "soils", "forests", "sunlight", "landslides",
)
Enablement = Literal["enabled", "research"]
ValueKind = Literal["vector_intersection", "reference_section", "model", "point_context", "none"]

REASON_RESEARCH_ONLY: Final[str] = "ADDITIONAL_CATEGORY_RESEARCH_ONLY"
REASON_SOURCE_NOT_RUNNABLE: Final[str] = "ADDITIONAL_SOURCE_NOT_RUNNABLE"
REASON_SERVICE_TIMEOUT: Final[str] = "ADDITIONAL_SERVICE_TIMEOUT"
REASON_SERVICE_ERROR: Final[str] = "ADDITIONAL_SERVICE_ERROR"
REASON_CONTRACT_MISMATCH: Final[str] = "ADDITIONAL_CONTRACT_MISMATCH"
REASON_NO_COVERAGE: Final[str] = "ADDITIONAL_NO_COVERAGE"
REASON_NOT_APPLICABLE: Final[str] = "ADDITIONAL_NOT_APPLICABLE"
REASON_REFERENCE_UNAVAILABLE: Final[str] = "ADDITIONAL_REFERENCE_SECTION_UNAVAILABLE"
REASON_RELIEF_UNAVAILABLE: Final[str] = "SUNLIGHT_SLOPE_UNAVAILABLE"
REASON_UNEXPECTED_ERROR: Final[str] = "UNEXPECTED_ERROR"
REASON_NOT_RECORDED: Final[str] = "SECTION_NOT_RECORDED"
MATRIX_VERSION: Final[str] = "additional-matrix/1.2"
REASON_NO_STATION: Final[str] = "ADDITIONAL_NO_STATION_IN_RADIUS"
REASON_PARTIAL_COVERAGE: Final[str] = "ADDITIONAL_PARTIAL_COVERAGE"

ADDITIONAL_INTERPRETATION_NOTE: Final[str] = (
    "Dodatkowe uwarunkowania są informacją pomocniczą, nie ustaleniem prawnym. Klasy ze statusem „research” nie zostały "
    "ocenione — brak oceny nie oznacza braku ograniczenia. Awaria usługi i brak danych są odrębnymi stanami od „brak "
    "przecięcia”. Nasłonecznienie jest modelem o jawnych założeniach, nie pomiarem ani dokumentacją wg przepisów."
)


@dataclass(frozen=True)
class CategorySpec:
    key: str
    label: str
    enablement: Enablement
    value_kind: ValueKind
    source: str
    source_id: str | None
    unit: str
    scale_time: str
    contract: str
    license: str
    computable: str
    limitations: str
    verified_on: str


ADDITIONAL_MATRIX: Final[tuple[CategorySpec, ...]] = (
    CategorySpec(
        "noise", "Hałas", "enabled", "vector_intersection",
        "Ministerstwo Klimatu i Środowiska, Ekoportal: strategiczne mapy akustyczne (dyrektywa 2002/49/WE, runda 2017) — usługa WFS "
        "iip.ekoportal.gov.pl/geoserver/ows: główne drogi, koleje, lotniska oraz aglomeracje >100 tys. (drogi, koleje, lotnictwo, przemysł)",
        "ekoportal_noise_wfs",
        "dB (Lden — wskaźnik dobowy, Lnight — pora nocna), klasy 5-decybelowe; m² i % powierzchni działki", "mapy 2017 r. (cykl 5-letni, kolejna runda nieopublikowana w tej usłudze)",
        "potwierdzony: GetCapabilities, DescribeFeatureType i GetFeature (2026-11-05), EPSG:2180, oś (northing, easting), atrybuty db_low/db_high",
        "metadane usługi: „Brak opłat”, „Brak ograniczeń w publicznym dostępie”; nazwanej licencji nie podano",
        "tak — przecięcie wektorowe działki z poligonami klas hałasu w EPSG:2180",
        "Mapy obejmują tylko główne drogi (>3 mln pojazdów/rok), koleje (>30 tys. pociągów/rok), lotniska (>50 tys. operacji/rok) i aglomeracje >100 tys. — "
        "brak przecięcia NIE oznacza ciszy. To mapa strategiczna (modelowa, z 2017 r.), nie pomiar i nie ocena akustyczna działki.",
        "2026-11-05",
    ),
    CategorySpec(
        "air_quality", "Jakość powietrza", "enabled", "point_context",
        "GIOŚ API v1 (api.gios.gov.pl/pjp-api/v1/rest): lista stacji pomiarowych i bieżący indeks jakości powietrza najbliższych stacji", "gios_api",
        "kategoria indeksu jakości powietrza (Bardzo dobry … Bardzo zły) i wskaźniki NO2/PM10/PM2.5/O3/SO2; odległość stacji [km]",
        "godzinowo, stacje punktowe (stan z chwili odczytu, nie średnia roczna)",
        "potwierdzony: lista stacji (288), indeks jakości powietrza stacji, JSON-LD (2026-11-05)",
        "metadane usługi GIOŚ: dane Państwowego Monitoringu Środowiska; nazwanej licencji nie potwierdzono",
        "tak — jako kontekst: odległość do najbliższych stacji (≤25 km) i ich bieżący indeks; NIE jako wartość stężenia dla działki",
        "Stacja to punkt: indeks nie jest wartością dla działki ani oceną roczną; brak stacji w promieniu nie oznacza czystego powietrza. "
        "Stężenie na działce wymaga modelu przestrzennego (roczna ocena jakości powietrza) bez opublikowanego kanału.",
        "2026-11-05",
    ),
    CategorySpec(
        "geology", "Geologia", "enabled", "vector_intersection",
        "PIG-PIB, Atlas geologiczno-inżynierski (BDGI) — usługa ArcGIS REST geoinz/geoinz_wfs/MapServer (zapytania wektorowe): serie gruntów na 2 m p.p.t., "
        "warunki budowlane, grunty słabe i antropogeniczne, pustki, głębokość wód",
        "pig_geoinz_atlas",
        "klasy opisowe (seria gruntów, kategoria przydatności, warunki budowlane); m² i % powierzchni działki", "atlasy wybranych miast (np. Atlas Krakowa), stan wg dokumentacji atlasu",
        "potwierdzony: opis usługi, zapytanie punktowe i poligonowe (2026-11-05), EPSG:2180; zasięg atlasu z warstwy „Obszar atlasu”",
        "metadane PIG-PIB: brak warunków dostępu i użytkowania; nazwanej licencji nie potwierdzono",
        "tak — przecięcie wektorowe działki z poligonami atlasu, wyłącznie na obszarze atlasu",
        "Atlas obejmuje wybrane miasta; poza nim status to no_coverage (nigdy „brak warunków”). Mapa 1:10 000 nie zastępuje dokumentacji "
        "geologiczno-inżynierskiej ani opinii geotechnicznej.",
        "2026-11-05",
    ),
    CategorySpec(
        "hydrogeology", "Hydrogeologia (GZWP)", "enabled", "vector_intersection",
        "PIG-PIB: Główne Zbiorniki Wód Podziemnych — usługa WFS (hydrogeologia/gzwp/MapServer/WFSServer), 3 warstwy poligonowe",
        "gzwp_wfs",
        "m² i % powierzchni działki; głębokość [m]; rok udokumentowania", "stan udokumentowania wg dokumentacji (rok w atrybucie)",
        "potwierdzony: GetCapabilities, DescribeFeatureType i GetFeature (2026-11-04), EPSG:2180, oś (northing, easting)",
        "metadane PIG-PIB: „Brak warunków dostępu i użytkowania”; nazwanej licencji nie potwierdzono",
        "tak — przecięcie wektorowe działki z poligonami GZWP w EPSG:2180",
        "Przecięcie z GZWP nie jest decyzją ani strefą ochronną; obszary ochronne ustanawia się odrębnie.",
        "2026-11-04",
    ),
    CategorySpec(
        "soils", "Gleby", "research", "none",
        "wybrane źródło docelowe: EGiB (klasoużytki, klasy bonitacyjne) — usługi powiatowe WFS bez opublikowanych wartości (AU-212, egib_powiat_wfs: "
        "contract_required); sprawdzone i odrzucone: KIEG (integracja.gugik.gov.pl) — wyłącznie WMS, GetFeatureInfo objęty zakazem harvestingu; "
        "Geoportal „Mapa glebowo-rolnicza” — WMS, pokrycie częściowe",
        "egib_powiat_wfs",
        "klasa bonitacyjna (I–VI)", "stan ewidencji w dniu odczytu",
        "niepotwierdzony: powiaty publikują kolumny, ale nie wartości (spike SW1, 2026-10-28); KIEG potwierdzony tylko jako WMS (2026-11-05)",
        "ograniczony do zakresu art. 40a ust. 2 pkt 1 Pgik; redystrybucja niepotwierdzona",
        "nie — brak wartości w źródle; BDOT10k nie niesie klas bonitacyjnych; WMS jest wyłącznie podglądem",
        "Odblokowanie: powiat z opublikowanymi wartościami klasoużytków (AU-212) albo umowa/wniosek o dane EGiB; do tego czasu EGiB zwraca unknown, nie „brak klasy”.",
        "2026-11-05",
    ),
    CategorySpec(
        "forests", "Lasy", "enabled", "reference_section",
        "BDOT10k: pokrycie terenu (klasa lasu) i odległość do lasu — istniejąca sekcja land_cover (ADR-028)", "bdot10k",
        "m², %, m (odległość)", "wydanie BDOT10k przypięte do analizy",
        "potwierdzony: lokalny import BDOT10k (ADR-029), sekcja land_cover",
        "BDOT10k: dane otwarte (katalog źródeł: bdot10k)",
        "tak — wartości z sekcji land_cover tej samej analizy, bez ponownego zapytania",
        "Las w BDOT10k to klasa pokrycia, nie status prawny lasu (ewidencja lasów, Lasy Państwowe) i nie granica własnościowa.",
        "2026-10-13",
    ),
    CategorySpec(
        "sunlight", "Nasłonecznienie (model)", "enabled", "model",
        "model astronomiczny (przybliżenie NOAA) z szerokością geograficzną działki; spadek i ekspozycja z sekcji NMT", None,
        "h (długość dnia), ° (wysokość Słońca), stosunek względny (bez jednostki)", "dni charakterystyczne: równonoce i przesilenia",
        "nie dotyczy (model wewnętrzny); wejście NMT: sekcja terrain tej samej analizy",
        "nie dotyczy",
        "tak — z jawnymi założeniami: bezchmurnie, wiązka bezpośrednia, bez zacienienia przez otoczenie",
        "Nie uwzględnia zabudowy, roślinności ani rzeźby otoczenia; nie jest dokumentacją nasłonecznienia wg przepisów.",
        "2026-11-04",
    ),
    CategorySpec(
        "landslides", "Osuwiska", "enabled", "reference_section",
        "PIG-PIB, SOPO10k (System Osłony Przeciwosuwiskowej): operacja identify usługi geozagrozenia/sopo_obszary (EPSG:2180) i warstwa stanu prac "
        "sopo_stan — istniejąca sekcja landslides (#315, ADR-064); zbiór dane.gov.pl nr 1297 (CC BY 4.0)",
        "sopo_rest",
        "m (odległość od obrysu działki do strefy, tylko poza pasem tolerancji ±10 m, zaokrąglona do 10 m), położenie w pasie tolerancji, klasa aktywności", "stan opracowania gminy (aktualność terenowa per gmina)",
        "potwierdzony: identify i warstwa stanu prac (2026-12-20); query, WFS i FeatureServer niedostępne",
        "dane SOPO są utworem (prawo autorskie): każde wykorzystanie wymaga zacytowania autorów; redystrybucja dopuszczona w pracy niekomercyjnej (decyzja właściciela projektu 2026-12-21, bez potwierdzenia właściciela danych)",
        "tak — położenie (pasmo ±10 m) i odległość co 10 m względem wektora stref (identify) liczone w EPSG:2180; wartości w sekcji landslides tej samej analizy, bez ponownego zapytania",
        "Skala 1:10 000: wynik orientacyjny, nie ocena stateczności zbocza. Opis usługi uznaje za niewskazane analizy łączone z danymi o dużo "
        "większej dokładności (np. EGiB), więc nie podajemy pola ani udziału przecięcia, a położenie jest pasmem ±10 m (decyzja właściciela "
        "2026-12-21, ADR-064). Brak stref w promieniu nie dowodzi braku osuwiska.",
        "2026-12-20",
    ),
)
MATRIX_BY_KEY: Final[dict[str, CategorySpec]] = {item.key: item for item in ADDITIONAL_MATRIX}
ENABLED_KEYS: Final[tuple[str, ...]] = tuple(item.key for item in ADDITIONAL_MATRIX if item.enablement == "enabled")

HYDROGEOLOGY_SOURCE_ID: Final[str] = "gzwp_wfs"

NOISE_SOURCE_ID: Final[str] = "ekoportal_noise_wfs"
GEOLOGY_SOURCE_ID: Final[str] = "pig_geoinz_atlas"
AIR_QUALITY_SOURCE_ID: Final[str] = "gios_api"
NOISE_MAP_YEAR: Final[int] = 2017
AIR_STATION_RADIUS_KM: Final[float] = 25.0
AIR_STATION_COUNT: Final[int] = 3


@dataclass(frozen=True)
class NoiseLayer:
    """Warstwa poligonowa strategicznej mapy akustycznej: rodzaj źródła hałasu, wskaźnik i zakres mapowania."""

    type_name: str
    source_kind: str
    source_label: str
    indicator: str  # Lden | Lnight
    scope: str  # main (główne drogi/koleje/lotniska) | agglomeration


NOISE_LAYERS: Final[tuple[NoiseLayer, ...]] = (
    NoiseLayer("DF4_8_MRoad2017Lden:PL_a_Mroad_Lden", "road", "główna droga", "Lden", "main"),
    NoiseLayer("DF4_8_MRoad2017Lnight:PL_a_Mroad_Lnight", "road", "główna droga", "Lnight", "main"),
    NoiseLayer("DF4_8_MRail2017Lden:PL_a_Mrail_2017_Lden", "rail", "główna linia kolejowa", "Lden", "main"),
    NoiseLayer("DF4_8_MRail2017Lnight:PL_a_Mrail_2017_Lnight", "rail", "główna linia kolejowa", "Lnight", "main"),
    NoiseLayer("DF4_8_Mair2017:PL_a_Mair_Maps2017_Lden", "air", "główne lotnisko", "Lden", "main"),
    NoiseLayer("DF4_8_Mair2017:PL_Mair_Maps2017_Lnight", "air", "główne lotnisko", "Lnight", "main"),
    NoiseLayer("DF4_8_AggRoad2017Lden:PL_a_AggRoad2017_Lden_polygon", "agg_road", "aglomeracja — ruch drogowy", "Lden", "agglomeration"),
    NoiseLayer("DF4_8_AggRoad2017Lnight:PL_a_AggRoad2017_Lnight_Polygon", "agg_road", "aglomeracja — ruch drogowy", "Lnight", "agglomeration"),
    NoiseLayer("DF4_8_AggRail2017Lden:PL_a_AggRail2017_Lden_Polygon", "agg_rail", "aglomeracja — ruch kolejowy", "Lden", "agglomeration"),
    NoiseLayer("DF4_8_AggRail2017Lnight:PL_a_AggRail2017_Lnight_Polygon", "agg_rail", "aglomeracja — ruch kolejowy", "Lnight", "agglomeration"),
    NoiseLayer("DF4_8_AggAir2017Lden:PL_a_Aggair2017_Lden", "agg_air", "aglomeracja — ruch lotniczy", "Lden", "agglomeration"),
    NoiseLayer("DF4_8_AggAir2017Lnight:PL_a_Aggair2017_Lnight", "agg_air", "aglomeracja — ruch lotniczy", "Lnight", "agglomeration"),
    NoiseLayer("DF4_8_AggInd2017Lden:PL_a_AggInd2017_Lden_Polygon", "agg_industry", "aglomeracja — przemysł", "Lden", "agglomeration"),
    NoiseLayer("DF4_8_AggInd2017Lnight:PL_a_AggInd2017_Lnight_Polygon", "agg_industry", "aglomeracja — przemysł", "Lnight", "agglomeration"),
)


@dataclass(frozen=True)
class AtlasLayer:
    """Warstwa atlasu geologiczno-inżynierskiego (REST ``MapServer/<id>``) z listą atrybutów dozwolonych do wyniku."""

    layer_id: int
    key: str
    label: str
    fields: tuple[tuple[str, str], ...]  # (pole źródła, etykieta)


ATLAS_COVERAGE_LAYER: Final[int] = 20
ATLAS_LAYERS: Final[tuple[AtlasLayer, ...]] = (
    AtlasLayer(6, "soil_series", "Serie gruntów na głębokości 2 m p.p.t.", (("ATLAS", "atlas"), ("NAZWA", "seria gruntów"), ("NAZWA_SERII", "symbol serii"), ("OPIS_WLS_GR", "przydatność"))),
    AtlasLayer(14, "building_conditions", "Warunki budowlane (2 m p.p.t.)", (
        ("WARUNKI_BUD", "warunki budowlane"), ("WARUNKI_GW", "warunki gruntowo-wodne"), ("WODA_WB", "głębokość wody"), ("SPADEK_WB", "spadek terenu"),
        ("OSUW_WB", "zagrożenie osuwiskiem"), ("R_MAS_WB", "ruchy masowe"), ("PODTOP_WB", "podtopienia"), ("POWODZ_WB", "powódź"), ("T_GRN_WB", "teren górniczy"),
    )),
    AtlasLayer(17, "weak_soils", "Przypuszczalny obszar gruntów słabych", (("OBECNOSC", "występowanie"), ("MIAZSZ", "miąższość"))),
    AtlasLayer(16, "anthropogenic", "Przypuszczalny obszar gruntów antropogenicznych", ()),
    AtlasLayer(19, "voids", "Przypuszczalny obszar pustek w górotworze", (("OBECNOSC", "występowanie"),)),
    AtlasLayer(12, "groundwater_depth", "Głębokość do pierwszego zwierciadła wód gruntowych", (("VALUE_OPIS", "głębokość [m]"),)),
)
