import ipaddress
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.core.access_keys import parse_token_secrets


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg2://app:app@db:5432/dzialki"
    backend_cors_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:3000",
        "http://frontend:3000",
    ]
    app_title: str = "System analizy działki"
    app_version: str = "1.0.0"
    # Domyślne techniczne odsunięcie od granicy działki w metrach. To NIE jest linia
    # zabudowy z MPZP — to przybliżenie wynikające z przepisów o minimalnej odległości
    # od granicy, które może zostać nadpisane przez konkretne ustalenia planistyczne.
    default_technical_setback_m: float = 4.0
    # BK-306: dawny placeholder WFS KIUT/GESUT (odpowiadał HTTP 401) usunięto.
    # Adres wektorowego źródła sieci jest wyłącznie kontraktem katalogu
    # (source_id ``kiut_gesut``, zasób ``networks``); bez potwierdzonego
    # kontraktu guard nie wysyła żadnego żądania.
    # BK-305: kontekst drogowy z lokalnego wydania BDOT10k (PostGIS). Promienie
    # rosnącego wyszukiwania kandydatów są jawną konfiguracją; ostatni jest
    # maksymalnym zasięgiem. Brak kandydata w limicie NIE dowodzi braku drogi.
    land_cover_enabled: bool = True
    forest_search_radius_m: float = Field(default=5000, gt=0, le=20000)
    land_cover_statement_timeout_ms: int = Field(default=10000, ge=100, le=120000)
    land_cover_candidate_limit: int = Field(default=20000, ge=1, le=100000)
    road_context_enabled: bool = True
    road_context_search_radii_m: tuple[float, ...] = (25.0, 50.0, 100.0, 250.0, 500.0)
    road_context_candidate_limit: int = 25
    road_context_statement_timeout_ms: int = 3_000
    road_context_timeout_seconds: float = 10.0
    # BK-304: zabudowa sąsiednia z lokalnego wydania BDOT10k. Bufory (od obrysu działki) są jawną konfiguracją;
    # statystyki są kumulatywne (pierścień buffer(działka, r) − działka). Lista budynków w tabeli i na mapie jest
    # ograniczona do najbliższego promienia i do ``building_context_listed_limit`` obiektów.
    building_context_enabled: bool = True
    building_context_buffers_m: tuple[float, ...] = (50.0, 100.0, 200.0)
    building_context_listed_limit: int = 100
    building_context_candidate_limit: int = 20_000
    building_context_statement_timeout_ms: int = 5_000
    building_context_timeout_seconds: float = 15.0
    # #391 (Task 24.14): linie energetyczne z lokalnego wydania BDOT10k (OT_SULN_L). Promień wyszukiwania od obrysu działki
    # jest jawną konfiguracją (wartość domyślna do potwierdzenia przez właściciela); brak linii w promieniu nie dowodzi braku linii.
    power_lines_enabled: bool = True
    power_lines_radius_m: float = Field(default=200.0, gt=0, le=2000)
    power_lines_candidate_limit: int = Field(default=100, ge=1, le=2000)
    # #313: promień szukania najbliższej podstacji (BDOT10k OT_KUPG_A/P); wartość domyślna do potwierdzenia przez właściciela.
    power_lines_substation_radius_m: float = Field(default=5000.0, gt=0, le=20_000)
    power_lines_statement_timeout_ms: int = Field(default=3_000, ge=100, le=60_000)
    # #315 (AU-209): osuwiska i ruchy masowe z SOPO10k PIG-PIB (ArcGIS REST identify). Promień 500 m to udokumentowana wartość
    # domyślna projektu (do potwierdzenia przez właściciela); brak stref w promieniu nie dowodzi braku osuwiska.
    landslides_enabled: bool = True
    landslides_radius_m: float = Field(default=500.0, ge=50, le=5000)
    landslides_candidate_limit: int = Field(default=200, ge=1, le=2000)
    landslides_timeout_seconds: float = Field(default=45.0, gt=0, le=300)
    landslides_max_response_bytes: int = Field(default=8 * 1024 * 1024, ge=1024)
    # #320 (AU-214): geologia i wody podziemne z PIG-PIB (ArcGIS REST query: PmgiP300K, CBDH, CBDG). Promień 200 m wynika z zakresu
    # „obiekty hydrogeologiczne w 200 m” (parytet z OnGeo; do potwierdzenia przez właściciela).
    geology_enabled: bool = True
    geology_radius_m: float = Field(default=200.0, ge=50, le=2000)
    geology_candidate_limit: int = Field(default=100, ge=1, le=1000)
    geology_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    geology_max_response_bytes: int = Field(default=8 * 1024 * 1024, ge=1024)
    # Stronicowanie obciętej odpowiedzi PIG-PIB (osobno dla każdej warstwy): strony, rekordy i łączny czas. Po przekroczeniu
    # część kończy się jako niepełna. Łączny limit bajtów warstwy to czterokrotność ``geology_max_response_bytes``.
    geology_max_pages: int = Field(default=5, ge=1, le=50)
    geology_max_records: int = Field(default=5_000, ge=1, le=50_000)
    geology_paging_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    # #322 (AU-216): strefy ochronne i ograniczenia specjalne. Promień CPK (500 m) i cmentarzy (300 m: próg obecności z OnGeo) są
    # jawną konfiguracją (wartości do potwierdzenia przez właściciela); brak obiektu nie dowodzi braku ograniczenia (ADR-069).
    special_zones_enabled: bool = True
    special_zones_cpk_radius_m: float = Field(default=500.0, ge=50, le=5000)
    special_zones_cemetery_radius_m: float = Field(default=300.0, ge=50, le=2000)
    special_zones_candidate_limit: int = Field(default=50, ge=1, le=500)
    special_zones_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    special_zones_max_response_bytes: int = Field(default=8 * 1024 * 1024, ge=1024)
    special_zones_statement_timeout_ms: int = Field(default=3_000, ge=100, le=60_000)
    # #319 (AU-213): zagrożenia i uciążliwości. Promień wyszukiwania wpisów Bazy Azbestowej (100 m) jest jawną konfiguracją (wartość do
    # potwierdzenia przez właściciela); brak wpisu nie dowodzi braku azbestu (ADR-072).
    nuisances_enabled: bool = True
    nuisances_asbestos_radius_m: float = Field(default=100.0, ge=10, le=2000)
    nuisances_candidate_limit: int = Field(default=50, ge=1, le=500)
    nuisances_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    nuisances_max_response_bytes: int = Field(default=8 * 1024 * 1024, ge=1024)
    # #314 (Task 23.8): zabytki i ochrona archeologiczna z usług NID (Pomniki Historii i Światowe Dziedzictwo: WFS z geometrią;
    # rejestr zabytków nieruchomych i archeologicznych: WMS GetFeatureInfo bez geometrii). Promień od obrysu działki jest jawną
    # konfiguracją (wartość domyślna do potwierdzenia przez właściciela); brak obiektu nie dowodzi braku ochrony (ADR-063).
    heritage_enabled: bool = True
    heritage_radius_m: float = Field(default=500.0, gt=0, le=5000)
    heritage_wfs_base_url: str = "https://usluga.zabytek.gov.pl"
    heritage_timeout_seconds: float = Field(default=30.0, gt=0, le=120)
    heritage_max_response_bytes: int = Field(default=16 * 1024 * 1024, ge=1024)
    heritage_layer_cache_ttl_seconds: float = Field(default=6 * 3600.0, ge=0)
    heritage_probe_max_points: int = Field(default=12, ge=1, le=64)
    # #321 (AU-215): gleby z Mapy glebowo-rolniczej GUGiK (WMS Geoportalu, GetFeatureInfo w punktach działki; ADR-074).
    soils_enabled: bool = True
    soils_timeout_seconds: float = Field(default=30.0, gt=0, le=120)
    soils_max_response_bytes: int = Field(default=1024 * 1024, ge=1024)
    soils_probe_max_points: int = Field(default=9, ge=1, le=25)
    # Import paczek powiatowych BDOT10k (Task 23.1): limit rozmiaru ZIP i czas pobierania.
    bdot10k_max_package_bytes: int = 512 * 1024 * 1024
    bdot10k_download_timeout_seconds: float = 300.0
    # Usługa pobierania INSPIRE Map Zagrożenia i Ryzyka Powodziowego (MZP/MRP)
    # prowadzona przez PGW Wody Polskie. Kontrakt (WFS 2.0.0, typeNames
    # nz-core:HazardArea, wymagane srsName w formie URN) potwierdzono realnym
    # GetCapabilities i GetFeature 2026-07-30 — patrz app/services/isok.py oraz
    # tests/fixtures/source_contracts/isok_getcapabilities.xml.
    # Poprzedni adres wms.isok.gov.pl był placeholderem i jego nazwa domenowa
    # nie rozwiązuje się już w DNS.
    isok_wfs_base_url: str = (
        "https://wody.isok.gov.pl/wss/INSPIRE/INSPIRE_NZ_HY_MZPMRP_WFS"
    )
    # WMS jest wyłącznie referencyjnym linkiem do ręcznej weryfikacji wizualnej.
    # Analiza rastra WMS NIE jest zaimplementowana — fetch_flood_risks korzysta
    # tylko z WFS. Zobacz docstring fetch_flood_risks w app/services/isok.py.
    isok_wms_fallback_url: str = (
        "https://wody.isok.gov.pl/wss/INSPIRE/INSPIRE_NZ_HY_MZPMRP_WMS"
    )
    # Usługa pobierania WFS Generalnej Dyrekcji Ochrony Środowiska (formy ochrony
    # przyrody). Kontrakt (WFS 2.0.0, nazwy warstw GDOS:*, EPSG:2180, brak opłat
    # i ograniczeń dostępu) potwierdzono realnym GetCapabilities,
    # DescribeFeatureType i GetFeature 2026-07-30 — patrz app/services/gdos.py
    # oraz tests/fixtures/source_contracts/gdos_getcapabilities.xml.
    gdos_wfs_base_url: str = "https://sdi.gdos.gov.pl/wfs"
    # Usługa NMT GUGiK (rzeźba terenu). Zapytania REST GET bez autoryzacji;
    # współrzędne w PUWG92 (EPSG:2180). Kontrakt GetMinMaxByPolygon potwierdzono
    # realnym zapytaniem 2026-07-30 — patrz app/services/nmt.py oraz
    # tests/fixtures/source_contracts/nmt_getminmaxbypolygon.txt.
    nmt_base_url: str = "https://services.gugik.gov.pl/nmt/"
    # Pochodne rastra NMT (BK-302): spadek, ekspozycja, profil. Endpoint WCS i
    # identyfikator pokrycia są kontraktem katalogu (source_id ``nmt_wcs``);
    # tutaj są wyłącznie limity bezpieczeństwa jednego zapytania. 1 mln pikseli
    # przy natywnym pikselu 1 m to ok. 100 ha okna (działka + bufor kernela).
    # Większe okno jest pobierane w częściach (każda w limitach jednego zapytania) i składane na dysku. Limit
    # łączny 10 mln pikseli (ok. 1000 ha) obejmuje 10 przypadków korpusu 2.0 (1,0–7,9 mln); plik okna ma wtedy
    # 80 MB, a pliki pośrednie łącznie do ok. 320 MB. Części mają bok 700 px: 24 części wystarczają dla okien korpusu
    # (najwięcej 20), ale nie dla każdego kształtu o 10 mln pikseli (kwadrat wymaga 25). 2 równoległe
    # zapytania oszczędzają publiczną usługę, a 90 s to ten sam łączny termin co przy wysokościach w częściach.
    terrain_relief_enabled: bool = True
    terrain_raster_max_pixels: int = 1_000_000
    terrain_raster_max_bytes: int = 8 * 1024 * 1024
    terrain_raster_timeout_seconds: float = 20.0
    terrain_raster_max_total_pixels: int = 10_000_000
    terrain_raster_max_tiles: int = 24
    terrain_raster_total_deadline_seconds: float = 90.0
    terrain_raster_concurrency: int = 2
    # Widok 3D (BK-801): kafle wysokościowe Terrarium budowane z REST NMT GUGiK (``GetHByPointList``) wyłącznie dla gmin
    # korpusu (``app/data/terrain_demo_region.json``) i powiększeń 9–13. ``terrain_tiles_release`` przypina magazyn kafli do
    # wydania danych: zmiana wartości zakłada nowy, pusty magazyn (stare kafle nie są serwowane jako nowe wydanie).
    terrain_tiles_enabled: bool = True
    terrain_tiles_release: str = "gugik-nmt-rest-2026-11"
    terrain_tiles_cache_dir: str = ""
    terrain_tiles_timeout_seconds: float = 15.0
    terrain_tiles_fetch_budget_per_minute: int = 30
    # Kontekst rynku nieruchomości z RCN (BK-802): jawne okno czasu, promień i rodzaj nieruchomości. Źródło ``rcn_wfs`` musi być
    # ``production`` w katalogu — bez tego sekcja nie wykonuje żadnego żądania. ``market_max_features`` chroni usługę publiczną:
    # przekroczenie limitu to ``unavailable`` (a nie statystyka z uciętej próby).
    market_context_enabled: bool = True
    market_radius_m: float = 1000.0
    market_window_months: int = 24
    market_property_kinds: tuple[str, ...] = ("land_unbuilt",)
    market_timeout_seconds: float = 30.0
    market_max_features: int = 3000
    market_max_response_bytes: int = 2 * 1024 * 1024
    # Dodatkowe uwarunkowania (BK-805): hydrogeologia (przecięcie z GZWP, źródło ``gzwp_wfs``), lasy (z sekcji land_cover) i model
    # nasłonecznienia. Klasy bez potwierdzonego kontraktu są ``research`` niezależnie od tych przełączników.
    additional_constraints_enabled: bool = True
    permits_context_enabled: bool = True  # BK-804: pozwolenia z zaimportowanych plików GUNB
    accessibility_context_enabled: bool = True  # BK-803: izochrony i trasy po sieci BDOT10k (lokalne wydania, bez pobierania)
    additional_hydrogeology_timeout_seconds: float = 30.0
    additional_hydrogeology_max_response_bytes: int = 4 * 1024 * 1024
    # Hałas (mapy akustyczne 2017, Ekoportal WFS — wolna usługa: pojedyncza warstwa 1–35 s, poligony do kilku MB), geologia (atlas PIG-PIB, REST)
    # i jakość powietrza (API GIOŚ). Przekroczenie limitu czasu warstwy to ``unavailable`` dla tej warstwy, nigdy „brak przecięcia”.
    additional_noise_timeout_seconds: float = 45.0
    additional_noise_deadline_seconds: float = 40.0  # wspólny termin obu faz (Lden 75%, potem Lnight); po nim warstwa jest „nie sprawdzona”
    additional_noise_max_response_bytes: int = 8 * 1024 * 1024
    additional_geology_timeout_seconds: float = 30.0
    additional_geology_max_response_bytes: int = 4 * 1024 * 1024
    additional_air_timeout_seconds: float = 20.0
    additional_air_max_response_bytes: int = 1024 * 1024
    # Harmonogram importu krajowego (BK-806, ADR-033): dzierżawa partycji, backoff, limity na host i budżet pobierania; alerty tylko
    # przy zmianie stanu/progu. ``import_alert_webhook_url`` (opcjonalny kanał) nigdy nie trafia do logów — loguje się wyłącznie host.
    import_scheduler_lease_seconds: int = 900
    import_scheduler_refresh_hours: int = 24  # domyślnie (POG); pozostałe źródła mają własne okresy poniżej
    # Okres odświeżania per źródło (BK-806, rekomendacja): pliki GUNB zmieniają się codziennie, ale przebieg bez zmian to tylko HEAD (0 B);
    # paczki BDOT10k zmieniają się rzadko, a każdy przebieg je pobiera — stąd miesiąc.
    import_refresh_hours_gunb: int = 24
    import_refresh_hours_bdot: int = 720
    import_scheduler_cycle_partitions: int = 10
    import_scheduler_backoff_base_seconds: float = 60.0
    import_scheduler_backoff_max_seconds: float = 6 * 3600.0
    import_budget_bytes_per_window: int = 8 * 1024**3
    import_budget_window_seconds: float = 3600.0
    import_budget_requests_per_host_per_minute: int = 60
    import_alert_webhook_url: str = ""
    import_alert_reminder_hours: int = 24
    import_alert_failing_partitions: int = 3
    import_alert_consecutive_failures: int = 3
    import_alert_stale_hours: int = 48
    import_alert_min_coverage_pct: float = 90.0
    # Oficjalny endpoint prezentacyjny WMS Krajowej Integracji MPZP. Discovery
    # używa queryable warstwy ``plany_granice`` i kontraktu GetFeatureInfo
    # opublikowanego w bieżącym GetCapabilities usługi.
    kimpzp_wms_base_url: str = (
        "https://mapy.geoportal.gov.pl/wss/ext/"
        "KrajowaIntegracjaMiejscowychPlanowZagospodarowaniaPrzestrzennego"
    )
    # Kanał ``mpzp_ru`` (AU-101): akty MPZP z Rejestru Urbanistycznego (WFS ``app-mpzp``) przecinane z
    # granicą działki. Adres i typy obiektów to kontrakt katalogu (source_id ``mpzp_ru``); tutaj są
    # wyłącznie wyłącznik i limity bezpieczeństwa jednego zapytania.
    ru_mpzp_acts_enabled: bool = True
    ru_mpzp_timeout_seconds: float = 30.0
    ru_mpzp_max_response_bytes: int = 8 * 1024 * 1024
    # Symbole stref z otwartych usług planów miasta (ADR-076); które gminy — decyduje katalog (``mpzp_symbols_*``).
    municipal_zone_symbols_enabled: bool = True
    municipal_zone_symbols_timeout_seconds: float = 20.0
    municipal_zone_symbols_max_response_bytes: int = 5 * 1024 * 1024
    # Pobieranie dokumentu przez nieudokumentowane API repozytorium RU (adresy ``/repository/<uuid>``, ADR-077).
    # Wyłączone, dopóki właściciel go nie zaakceptuje; wtedy wynik podaje tylko adres strony do otwarcia ręcznie.
    ru_repository_download_enabled: bool = False
    # Szukanie uchwały po numerze w wykazie RU, gdy KIMPZP nie podaje linku (Task 28.10, ADR-070). Wykaz gminy i pliki GML
    # aktów są czytane z publicznego API RU (zasób ``ru_published`` źródła ``mpzp_ru``) z tym samym odstępem żądań co
    # import krajowy (``ru_published_min_interval_seconds``). Jedno szukanie pobiera najwyżej ``..._max_downloads`` plików
    # GML w budżecie czasu ``..._budget_seconds``; wynik częściowego przeglądu jest ``unknown`` (nigdy „brak aktu”), a
    # pobrane dokumenty zostają w pamięci procesu (``..._cache_ttl_seconds``), więc kolejne szukanie dochodzi dalej.
    ru_resolution_lookup_enabled: bool = True
    ru_resolution_lookup_max_downloads: int = Field(default=12, ge=1, le=60)
    ru_resolution_lookup_budget_seconds: float = Field(default=45.0, ge=1.0, le=600.0)
    ru_resolution_lookup_cache_ttl_seconds: int = Field(default=6 * 3600, ge=60, le=7 * 24 * 3600)
    ru_resolution_lookup_max_gml_bytes: int = Field(default=48 * 1024 * 1024, ge=1024 * 1024)
    # Indeks offline aktów MPZP (MP-06, ADR-037). Wyłączony domyślnie: analiza czyta z indeksu dopiero po świadomym
    # włączeniu (``MPZP_INDEX_ENABLED``), a akt spoza indeksu nadal idzie torem w żądaniu i trafia do kolejki.
    mpzp_index_enabled: bool = False
    # Polityka publikacji (decyzja właściciela D-1): ``true`` — wartości ``needs_review`` są pokazywane z oznaczeniem
    # „wymaga przeglądu”; ``false`` — ukryte do czasu przeglądu (wtedy para jest pokazana jako nieustalona).
    mpzp_index_show_needs_review: bool = True
    # Discovery POG w Rejestrze Urbanistycznym (AU-105, ADR-023): cztery zapytania WFS ``app-pog`` z ``bbox`` kafla
    # zamiast pętli „punkt × ~48 warstw WMS”. Adres i typy obiektów to kontrakt katalogu (``pog_app``, zasób
    # ``ru_wfs``); tutaj są wyłącznie wyłącznik, budżet żądań HTTP na analizę i parametry cache zapytań.
    ru_pog_discovery_enabled: bool = True
    ru_pog_timeout_seconds: float = 20.0
    ru_pog_max_response_bytes: int = 16 * 1024 * 1024
    ru_pog_request_budget: int = 6
    ru_pog_tile_size_m: float = 50.0
    ru_pog_cache_ttl_seconds: int = 24 * 3600
    ru_pog_cache_negative_ttl_seconds: int = 60
    ru_pog_cache_max_entries: int = 1024
    # Warstwy używane przez serwerowy proxy kafelków. Frontend nie przekazuje
    # nazw warstw ani adresu upstreamu, dzięki czemu endpoint nie staje się
    # otwartym proxy SSRF.
    kimpzp_wms_layers: str = (
        "plany_granice,raster,wektor-str,wektor-lzb,wektor-lin,"
        "wektor-pow,wektor-pkt,granice"
    )
    # Konfiguracja prezentacyjnych źródeł WMS jest współdzielona przez proxy
    # kafelków i endpoint metadanych dla frontendu. Alternatywny plik pozwala
    # nadpisać cały rejestr bez wystawiania dowolnego URL-a w publicznym API.
    wms_preview_sources_path: str = str(
        Path(__file__).with_name("wms_preview_sources.json")
    )
    map_tile_cache_dir: str = "/tmp/dzialki-map-tile-cache"
    map_tile_cache_ttl_seconds: int = 86_400
    map_tile_stale_ttl_seconds: int = 604_800
    map_tile_browser_ttl_seconds: int = 3_600
    map_tile_cache_max_bytes: int = 5 * 1024 * 1024 * 1024
    map_tile_upstream_connect_timeout_seconds: float = 2.0
    map_tile_upstream_read_timeout_seconds: float = 8.0
    map_tile_upstream_max_concurrency: int = 8
    map_tile_min_zoom: int = 11
    map_tile_max_zoom: int = 18
    # Podkład ortofotomapy (AU-305): kafle JPEG z WMTS Geoportalu przez ten sam proxy i katalog cache co WMS.
    # Zdjęcia aktualizuje się raz do roku (usługa deklaruje ``max-age`` 30 dni), więc kafel jest świeży tydzień,
    # a przy awarii usługi podawany do 30 dni; osobny limit rozmiaru nie pozwala ortofotomapie wypchnąć kafli MPZP.
    orto_tile_cache_ttl_seconds: int = 604_800
    orto_tile_stale_ttl_seconds: int = 2_592_000
    orto_tile_browser_ttl_seconds: int = 86_400
    orto_tile_cache_max_bytes: int = 2 * 1024 * 1024 * 1024
    # Podkład mapy „Mapa” (#343, ADR-047): kafle rastrowe z własnego proxy z cache (``/api/v1/map/tiles/osm/…``), żeby
    # przeglądarki nie łączyły się z ``tile.openstreetmap.org`` (polityka OSM). Adres upstreamu jest zaufaną konfiguracją
    # (HTTPS, szablon ``{z}/{x}/{y}``, opcjonalnie ``{key}``): domyślnie OSM, na produkcji komercyjny/własny dostawca.
    # Klucz dostawcy jest wyłącznie w środowisku backendu (``BASEMAP_UPSTREAM_API_KEY`` albo plik ``..._FILE``), nigdy w repozytorium.
    basemap_upstream_url_template: str = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
    basemap_upstream_api_key: str = ""
    basemap_upstream_api_key_file: str = ""
    # Polityka OSM wymaga ``User-Agent`` identyfikującego aplikację (bez danych osobowych); ``BASEMAP_CONTACT_URL`` to
    # publiczny adres projektu (strona/repozytorium), nie adres e-mail osoby.
    basemap_user_agent: str = "dzialki-basemap-tile-proxy"
    basemap_contact_url: str = ""
    basemap_min_zoom: int = Field(default=0, ge=0, le=22)
    basemap_max_zoom: int = Field(default=19, ge=0, le=22)
    # Czas ważności kafla wynika z ``Cache-Control: max-age`` upstreamu, ograniczony do przedziału [min, max]; po
    # wygaśnięciu kafel jest odświeżany warunkowo (``If-None-Match``). Przy awarii upstreamu podawany jest przeterminowany
    # kafel do ``stale_if_error`` (upstream ``stale-if-error`` jeśli jest, w tym limicie).
    basemap_cache_min_ttl_seconds: int = Field(default=3_600, ge=0)
    basemap_cache_max_ttl_seconds: int = Field(default=604_800, ge=60)
    basemap_stale_if_error_seconds: int = Field(default=604_800, ge=0)
    basemap_browser_ttl_seconds: int = Field(default=86_400, ge=0)
    # Polityka OSM: nie więcej niż 2 równoległe pobrania i brak masowego pobierania — kafle tylko na żądanie przeglądarki
    # (brak prefetchu), a łączny budżet pobrań z upstreamu na minutę ogranicza ruch przy zimnym cache.
    basemap_upstream_max_concurrency: int = Field(default=2, ge=1, le=16)
    basemap_upstream_max_per_minute: int = Field(default=300, ge=1)
    basemap_upstream_timeout_seconds: float = Field(default=8.0, gt=0, le=60)
    # Wektorowe kafle POG (BK-401) z lokalnego, wersjonowanego wydania PostGIS.
    # URL kafla jest przypięty do ``release_id``, więc przeglądarka może je
    # trzymać długo; limity chronią bazę przed kaflem całego kraju.
    pog_tile_source_id: str = "pog_app"
    pog_tile_min_zoom: int = 0
    pog_tile_max_zoom: int = 18
    pog_tile_max_features: int = 20_000
    pog_tile_max_bytes: int = 4 * 1024 * 1024
    pog_tile_cache_max_bytes: int = 64 * 1024 * 1024
    pog_tile_browser_ttl_seconds: int = 3_600
    pog_tile_statement_timeout_ms: int = 5_000
    # Wspólny artefakt prezentacji POG (BK-403): paleta, progi, etykiety. Pusta
    # wartość = wykrycie ``/app/shared`` w obrazie albo ``<repo>/shared`` lokalnie.
    pog_presentation_path: str = ""
    # Mapy raportu PDF (BK-503, ADR-010) są renderowane lokalnie z zamrożonego
    # snapshotu — generowanie PDF nigdy nie pobiera WMS/OSM/KIUT. Tryb tematyczny
    # mapy POG jest zamrażany przy zapisie analizy (jeden z pięciu tematów
    # ``shared/pog-presentation.json``). Podkład jest opcjonalnym, zapisanym
    # artefaktem PNG z metadanymi i SHA-256 w podanym katalogu (bez sieci);
    # pusta wartość = neutralne tło.
    report_map_pog_theme: Literal[
        "zones", "intensity", "building_coverage", "height", "biologically_active"
    ] = "zones"
    report_map_basemap_artifact_dir: str = ""
    # #334 (D-01): podkład ortofoto do map raportu jest pobierany przez ``WmsTileProxy`` przy ZAPISIE analizy
    # (nigdy przy generowaniu PDF), zszywany i przeliczany do EPSG:2180; bajty PNG leżą w ``analyses.report_basemap_png``.
    # Domyślnie wyłączony (testy i środowiska bez sieci); docker-compose.yml włącza go dla usługi ``backend``.
    report_map_basemap_enabled: bool = False
    report_map_basemap_timeout_seconds: float = Field(default=20.0, gt=0.0)
    report_map_basemap_max_tiles: int = Field(default=16, ge=1, le=64)
    # Pakiet audytowy analizy (BK-505, ADR-011): jawne limity liczby plików i
    # rozmiaru (po dekompresji). Przekroczenie kończy się odpowiedzią 413, a nie
    # okrojonym pakietem.
    audit_export_max_files: int = Field(default=200, ge=1)
    audit_export_max_file_bytes: int = Field(default=32 * 1024 * 1024, ge=1024)
    audit_export_max_total_bytes: int = Field(default=64 * 1024 * 1024, ge=1024)
    # Limity zasobów OCR i ciężkiego parsowania PDF (AU-408). Zadanie dokumentowe działa w procesie
    # potomnym z limitem czasu zegarowego, CPU i pamięci (RLIMIT_AS/RLIMIT_CPU, tylko Linux), limitem
    # stron i pikseli rasteryzacji oraz z ograniczoną współbieżnością (per proces aplikacji). Po
    # przekroczeniu limitu wynik dokumentu jest ``partial`` z kodem ``DOCUMENT_TOO_EXPENSIVE`` —
    # brak odczytanego tekstu nigdy nie oznacza braku ograniczeń.
    ocr_max_pages: int = Field(default=120, ge=1, le=2000)
    ocr_timeout_s: float = Field(default=120.0, gt=0, le=900)
    ocr_cpu_s: int = Field(default=90, ge=1, le=900)
    ocr_memory_mb: int = Field(default=1536, ge=128, le=16384)
    ocr_max_concurrency: int = Field(default=2, ge=1, le=16)
    ocr_queue_timeout_s: float = Field(default=60.0, gt=0, le=900)
    # Globalny limit OCR między procesami aplikacji (#381, D-10): ``OCR_MAX_CONCURRENCY`` slotów jako sesyjne
    # blokady doradcze PostgreSQL. Baza niedostępna = degradacja do semafora lokalnego (z ostrzeżeniem).
    ocr_global_limit_enabled: bool = True
    ocr_max_page_pixels: int = Field(default=40_000_000, ge=1_000_000)
    # Ekstrakcja warstwy tekstowej PDF: dokument większy niż próg idzie do procesu potomnego z tymi
    # samymi limitami; mniejszy jest czytany w wątku (limit stron obowiązuje w obu przypadkach).
    pdf_text_child_threshold_bytes: int = Field(default=4 * 1024 * 1024, ge=0)
    pdf_text_max_pages: int = Field(default=600, ge=1, le=5000)
    # Ekstrakcja parametrów MPZP modelem językowym (PV3-10, ADR-012). WYŁĄCZONA domyślnie:
    # bez ``MPZP_LLM_ENABLED=true`` adapter nie jest tworzony i aplikacja nie otwiera żadnego
    # połączenia z dostawcą modelu. Wynik modelu jest wyłącznie kandydatem do ręcznej weryfikacji.
    # Do modelu trafia tylko tekst publicznego aktu planistycznego i symbole stref — nigdy
    # identyfikator działki, analizy ani użytkownika. Adres dostawcy jest stałą adaptera (nie
    # konfiguracją), żeby klucz nie mógł zostać skierowany pod obcy host.
    mpzp_llm_enabled: bool = False
    # ``gemini`` — Gemini Developer API (REST); ``fake`` — odtwarzanie zapisanych odpowiedzi
    # z ``mpzp_llm_replay_dir`` (bez sieci i bez klucza).
    mpzp_llm_provider: Literal["gemini", "fake"] = "gemini"
    # Identyfikator modelu z ADR-012; wartość nie jest zgadywana — potwierdza ją ``models.list``.
    mpzp_llm_model: str = Field(default="gemini-3.8-flash", pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
    # Klucz projektu płatnego (warstwa bezpłatna jest wykluczona w ADR-012). Wyłącznie ze zmiennej
    # środowiskowej ``GEMINI_API_KEY``; ``SecretStr`` ukrywa go w ``repr`` i zrzutach ustawień.
    gemini_api_key: SecretStr | None = None
    mpzp_llm_replay_dir: str = ""
    mpzp_llm_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    mpzp_llm_connect_timeout_seconds: float = Field(default=5.0, gt=0, le=60)
    mpzp_llm_max_output_tokens: int = Field(default=8192, ge=256, le=65_536)
    # Temperatura jest stała: ekstrakcja ma być jak najbardziej powtarzalna (ADR-012).
    mpzp_llm_temperature: float = Field(default=0.0, ge=0.0, le=0.0)
    mpzp_llm_thinking_level: Literal["low", "medium", "high"] = "low"
    mpzp_llm_max_request_bytes: int = Field(default=200_000, ge=1_024)
    mpzp_llm_max_response_bytes: int = Field(default=1_048_576, ge=1_024)
    mpzp_llm_max_retries: int = Field(default=2, ge=0, le=5)
    mpzp_llm_retry_base_delay_seconds: float = Field(default=1.0, ge=0, le=30)
    mpzp_llm_retry_max_delay_seconds: float = Field(default=20.0, ge=0, le=120)
    mpzp_llm_max_retry_after_seconds: float = Field(default=30.0, ge=0, le=300)
    mpzp_llm_breaker_failure_threshold: int = Field(default=5, ge=1, le=100)
    mpzp_llm_breaker_cooldown_seconds: float = Field(default=60.0, ge=0, le=3_600)
    # Podział dużych bloków strefy (PV3-11): limit znaków tekstu jednego żądania, nakładka
    # kontekstu między częściami i górny limit liczby żądań na blok.
    mpzp_llm_block_char_limit: int = Field(default=6_000, ge=1_000, le=60_000)
    mpzp_llm_chunk_overlap_chars: int = Field(default=400, ge=0, le=5_000)
    mpzp_llm_max_chunks_per_block: int = Field(default=6, ge=1, le=50)
    # Tryb parsera MPZP (PV3-14): ``legacy`` (domyślny, zachowanie sprzed PV3-14), ``v3`` (rdzeń
    # deterministyczny na blokach stref), ``hybrid_shadow`` (odpowiedź = ``v3``; model liczony i
    # porównywany w tle, bez wpływu na odpowiedź i zapis), ``hybrid`` (``v3`` + zweryfikowani kandydaci
    # modelu ze statusem ``ai_candidate``). Domyślny tryb zmienia się dopiero po bramce jakości z
    # Task 20.17 (ADR-012). Tryby z modelem wymagają też ``MPZP_LLM_ENABLED=true``.
    mpzp_parser_mode: Literal["legacy", "v3", "hybrid_shadow", "hybrid"] = "legacy"
    # Budżet jednej analizy (ADR-012, progi wejściowe Task 20.15): żądanie ponad budżet nie jest
    # wysyłane, a wynik pozostaje deterministyczny z ostrzeżeniem ``MPZP_LLM_UNAVAILABLE``.
    mpzp_llm_max_requests_per_analysis: int = Field(default=6, ge=0, le=100)
    mpzp_llm_max_input_tokens_per_analysis: int = Field(default=12_000, ge=0, le=1_000_000)
    # Próg pewności zakresu bloku (bramka G7 i wybór par do modelu w trybie ``hybrid``).
    mpzp_llm_scope_confidence_threshold: float = Field(default=0.6, ge=0.0, le=1.0)
    # Cache i provenance wywołań (PV3-13): zapis wyłącznie wyjścia modelu i skrótów wejścia w
    # ``mpzp_llm_extractions``; zapisy starsze niż retencja nie są trafieniem i są usuwane poleceniem
    # ``python -m app.modules.planning purge-llm-cache``.
    mpzp_llm_cache_enabled: bool = True
    mpzp_llm_cache_retention_days: int = Field(default=180, ge=1, le=3_650)
    # Cena za 1 mln tokenów do szacowania kosztu (ADR-012: cena od 2027-01-01, nie promocyjna).
    mpzp_llm_price_input_usd_per_mtok: float = Field(default=1.50, ge=0)
    mpzp_llm_price_output_usd_per_mtok: float = Field(default=7.50, ge=0)
    # Limity i bezpieczna degradacja (PV3-15, progi z ADR-012, limity doby/miesiąca zaakceptowane przez właściciela 2026-10-05).
    # Na żądanie: tokeny wejścia (ADR-012: 4000); na dokument: tokeny wejścia; czas: ile ścieżka modelu może
    # dodać do analizy (od pierwszego żądania) i termin całej analizy (od jej startu, propagowany).
    mpzp_llm_max_input_tokens_per_request: int = Field(default=4_000, ge=1, le=1_000_000)
    mpzp_llm_max_input_tokens_per_document: int = Field(default=12_000, ge=0, le=1_000_000)
    mpzp_llm_time_budget_seconds: float = Field(default=30.0, gt=0, le=600)
    mpzp_llm_analysis_deadline_seconds: float = Field(default=90.0, gt=0, le=3_600)
    # Twarde limity między analizami (rejestr ``mpzp_llm_usage``, doba i miesiąc w UTC): tokeny wejścia +
    # wyjścia i koszt szacowany wg ceny od 2027. Pusta wartość = brak limitu (nie 0).
    mpzp_llm_daily_token_limit: int | None = Field(default=2_000_000, ge=0)
    mpzp_llm_daily_cost_limit_usd: float | None = Field(default=5.0, ge=0)
    mpzp_llm_monthly_token_limit: int | None = Field(default=40_000_000, ge=0)
    mpzp_llm_monthly_cost_limit_usd: float | None = Field(default=100.0, ge=0)
    # Współbieżność i częstotliwość w JEDNYM procesie (przy N procesach efektywnie N × wartość).
    mpzp_llm_max_concurrency: int = Field(default=4, ge=1, le=64)
    mpzp_llm_concurrency_wait_seconds: float = Field(default=2.0, ge=0, le=60)
    mpzp_llm_max_requests_per_minute: int = Field(default=60, ge=1, le=10_000)
    # Kill switch (PV3-16): istnienie tego pliku natychmiast wyłącza ścieżkę modelu (bez restartu i bez
    # wdrożenia kodu); pusta wartość = brak przełącznika plikowego. ``MPZP_LLM_ENABLED=false`` też wyłącza.
    mpzp_llm_kill_switch_file: str = "/var/lib/dzialki/llm-disabled"
    # Monitoring i przypięcie wersji (PV3-19, ADR-012 aneks PV3-18–20). ``mpzp_llm_prompt_version`` to
    # deklaracja operatora: musi odpowiadać wersji promptu w kodzie i przypięciu (``model_pin.json``);
    # rozbieżność wyłącza ścieżkę modelu (``pin_mismatch``), dopóki ``mpzp_llm_enforce_pin`` jest włączone.
    mpzp_llm_prompt_version: str = Field(default="mpzp-extraction/1", pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,59}$")
    mpzp_llm_enforce_pin: bool = True
    # Progi alarmów (propozycja, nieskalibrowana na ruchu): odsetki w oknie czasowym i od minimalnej próby;
    # próg kosztu dobowego jest poniżej twardego limitu (pusta wartość = bez alarmu kosztu).
    mpzp_llm_alarm_window_seconds: float = Field(default=3_600.0, gt=0, le=86_400)
    mpzp_llm_alarm_min_candidates: int = Field(default=20, ge=1)
    mpzp_llm_alarm_min_analyses: int = Field(default=10, ge=1)
    mpzp_llm_alarm_rejection_rate: float = Field(default=0.30, ge=0.0, le=1.0)
    mpzp_llm_alarm_degradation_rate: float = Field(default=0.20, ge=0.0, le=1.0)
    mpzp_llm_alarm_daily_cost_usd: float | None = Field(default=4.0, ge=0)
    # Kontrola dryfu (``scripts/check_llm_drift.py``): próg odsetka rozbieżnych wartości, plik ze stanem
    # ostatniej kontroli i wiek, po którym brak kontroli jest ostrzeżeniem.
    mpzp_llm_drift_alarm_rate: float = Field(default=0.20, ge=0.0, le=1.0)
    mpzp_llm_drift_state_file: str = "/var/lib/dzialki/llm-drift.json"
    mpzp_llm_drift_max_age_days: int = Field(default=14, ge=1, le=365)
    # Zużycie dobowe w odpowiedzi zdrowia jest czytane z rejestru z tym buforem (sekundy).
    mpzp_llm_health_ledger_ttl_seconds: float = Field(default=30.0, ge=0, le=3_600)
    # Endpointy Rejestru Urbanistycznego są wersjonowanym kontraktem katalogu
    # docs/data_sources/catalog.yaml. Nie dublujemy ich w zmiennych runtime.
    # Limity ZIP z niezaufanych źródeł (MPZP/POG/słowniki/paczki BDOT10k), egzekwowane strumieniowo na
    # faktycznie rozpakowanych bajtach (D-12, #382): maksymalny stosunek rozmiaru rozpakowanego do spakowanego
    # pojedynczego wpisu oraz próg rozmiaru, poniżej którego wysoki stosunek jest nieszkodliwy.
    archive_max_compression_ratio: float = Field(default=200.0, ge=1.0, le=10_000.0)
    archive_compression_ratio_floor_bytes: int = Field(default=4 * 1024, ge=0)
    # Oficjalne słowniki off-line GUGiK zasilają lokalny indeks autocomplete.
    # Synchronizacja jest osobnym zadaniem utrzymaniowym; API nie pobiera paczek
    # w ścieżce żądania użytkownika.
    address_dictionary_soap_url: str = (
        "https://mapy.geoportal.gov.pl/wss/service/SLNOFF/guest/slowniki-offline"
    )
    address_index_teryt_scopes: str = "02,04,06,08,10,12,14,16,18,20,22,24,26,28,30,32"
    address_index_connect_timeout_seconds: float = 5.0
    address_index_read_timeout_seconds: float = 60.0
    address_index_max_package_bytes: int = 512 * 1024 * 1024
    address_index_max_uncompressed_bytes: int = 2 * 1024 * 1024 * 1024
    address_index_import_batch_size: int = 5_000
    address_index_uug_fallback_enabled: bool = True
    # Oryginały importów są deduplikowane po SHA-256 i przechowywane lokalnie.
    # S3/MinIO pozostaje poza zakresem, dopóki projekt nie ma object storage.
    # Podpis cache obejmuje kontrakt odpowiedzi i aktywne wydania danych, ale nie
    # dane z usług na żywo (ISOK, GDOŚ, NMT). Dlatego wynik ``complete`` ma
    # ograniczony TTL, a nie wieczny: po tym czasie analiza pobiera je ponownie.
    analysis_cache_max_age_days: int = Field(default=7, ge=1)
    # Klucze HMAC tokenów dostępu do raportów/dokumentów analiz (AU-012): lista
    # ``kid:sekret,kid2:sekret2|RRRR-MM-DD`` — pierwszy wpis podpisuje nowe tokeny, kolejne tylko
    # weryfikują (do daty końca okresu przejściowego albo do usunięcia z listy). Sekrety: stałe,
    # losowe wartości (np. ``openssl rand -hex 32``). Format: ``app/core/access_keys.py``.
    access_token_secrets: str = ""
    # Zgodność wstecz: pojedynczy sekret jest traktowany jak lista z jednym kluczem ``default``.
    # Pusta lista i pusty sekret = losowy klucz procesu (tokeny znikają po restarcie).
    access_token_secret: str = ""
    # Profil uruchomienia (#339): ``production`` wymaga stałego klucza tokenów (``ACCESS_TOKEN_SECRET(S)``) — inaczej
    # aplikacja nie startuje. To samo dotyczy liczby procesów > 1 (``WEB_CONCURRENCY`` albo ``--workers N``).
    app_env: str = "development"
    # #340: dokumentacja API (``/docs``, ``/redoc``, ``/openapi.json``). ``None`` = włączona poza profilem ``production``
    # (tam 404); jawne ``true``/``false`` nadpisuje domyślną.
    api_docs_enabled: bool | None = None
    web_concurrency: int = Field(default=1, ge=1, le=64)
    # Pula połączeń żądań na proces (``None`` = wyliczona z ``db_connection_budget`` i liczby procesów, patrz
    # ``app/core/startup_checks.py``). Budżet to górna granica połączeń wszystkich procesów API do bazy.
    db_pool_size: int | None = Field(default=None, ge=1, le=100)
    db_max_overflow: int | None = Field(default=None, ge=0, le=200)
    db_pool_timeout_seconds: float = Field(default=30.0, gt=0)
    db_connection_budget: int = Field(default=80, ge=4)
    # Okres ważności tokenu z pola ``access_token`` odpowiedzi analizy i linków „Udostępnij” oraz
    # bezpośrednich pobrań z ``POST /analyze/{id}/links`` (sekundy). Token po ``exp`` daje 403.
    access_token_ttl_seconds: int = Field(default=30 * 24 * 3600, ge=60)
    access_token_download_ttl_seconds: int = Field(default=15 * 60, ge=30)
    # Klucze operatorów endpointów administracyjnych: ``operator:klucz,...``.
    # Puste = endpointy administracyjne wyłączone.
    admin_api_keys: str = ""
    # Obserwowalność (#341, Task 25.4). ``GET /metrics`` wymaga nagłówka ``Authorization: Bearer <METRICS_TOKEN>``; pusty token
    # wyłącza endpoint (404, fail closed) — metryki nigdy nie są publiczne. Token ma co najmniej 16 znaków.
    metrics_token: SecretStr | None = None
    # Format logów: ``json`` (jedna linia JSON na rekord, z ``request_id``) albo ``text`` (czytelny w terminalu dewelopera).
    log_format: Literal["json", "text"] = "json"
    # Limity zapytań na klienta w oknie 60 s dla kosztownych endpointów (każda
    # analiza odpytuje zewnętrzne usługi GIS, raport uruchamia WeasyPrint).
    # Liczniki są wspólne dla wszystkich workerów i kontenerów z jedną bazą (``rate_limit_backend=postgres``, #339,
    # ADR-041); ``memory`` = licznik lokalny procesu (N workerów = N × wartość; testy i uruchomienia bez bazy).
    # Przy awarii bazy limiter przechodzi na licznik lokalny (bez 500) i nie ponawia prób przez ``cooldown``.
    rate_limit_enabled: bool = True
    rate_limit_backend: Literal["postgres", "memory"] = "postgres"
    rate_limit_db_timeout_seconds: float = Field(default=1.0, gt=0, le=30)
    rate_limit_db_cooldown_seconds: float = Field(default=5.0, ge=0, le=600)
    rate_limit_analyze_per_minute: int = Field(default=20, ge=1)
    rate_limit_refresh_per_minute: int = Field(default=5, ge=1)
    rate_limit_report_per_minute: int = Field(default=30, ge=1)
    # #338: odczyt stanu zadania analizy (polling co ~1 s z kilku kart) ma osobny, szerszy limit niż raporty.
    rate_limit_job_poll_per_minute: int = Field(default=240, ge=1)
    rate_limit_coverage_per_minute: int = Field(default=60, ge=1)
    # Kafle (WMS PNG i wektorowe MVT) mapa pobiera seriami, więc mają osobny,
    # wyższy próg niż pozostałe endpointy.
    rate_limit_tiles_per_minute: int = Field(default=1200, ge=1)
    # Geokodowanie i wyszukiwarka adresów przekazują zapytanie do usług zewnętrznych.
    rate_limit_geocode_per_minute: int = Field(default=60, ge=1)
    rate_limit_address_search_per_minute: int = Field(default=30, ge=1)
    # Pozostałe publiczne odczyty (metadane map, wydania POG, dokumenty aktów,
    # status) oraz endpointy z kluczem administracyjnego (ochrona przed zgadywaniem).
    rate_limit_data_per_minute: int = Field(default=300, ge=1)
    # ``X-Forwarded-For`` jest brany pod uwagę tylko za zaufanym reverse proxy:
    # włącz ``rate_limit_trust_forwarded_for`` i wypisz adresy/sieci proxy w
    # ``rate_limit_trusted_proxies`` (CSV, np. ``172.18.0.0/16``). Klientem jest wpis
    # liczony od końca o ``trusted_proxy_count`` (liczba proxy przed aplikacją).
    # Gdy adres połączenia nie jest na liście, nagłówek jest ignorowany.
    rate_limit_trust_forwarded_for: bool = False
    rate_limit_trusted_proxies: str = ""
    trusted_proxy_count: int = Field(default=1, ge=1, le=10)
    # Single-flight analiz per działka (AU-007): równoległe identyczne żądania dzielą jedną analizę.
    # ``wait_seconds`` to maksymalne oczekiwanie na analizę tej samej działki (po nim 503 +
    # Retry-After); 240 s (D-03, #380) pokrywa zimną analizę (#353: p50 44–99 s, max ~200 s); ``cross_process`` dodaje sesyjną blokadę doradczą PostgreSQL dla wielu workerów.
    analysis_singleflight_enabled: bool = True
    analysis_singleflight_wait_seconds: float = Field(default=240.0, gt=0)
    analysis_singleflight_poll_seconds: float = Field(default=0.25, gt=0)
    analysis_singleflight_cross_process: bool = True
    # Analiza asynchroniczna (#338, ADR-045): `POST /analyze` zwraca 202 + `job_id` (200 przy trafieniu w cache), a analizę liczy proces
    # roboczy (`python -m app.modules.analysis worker`). `analysis_async_enabled=false` przywraca odpowiedź synchroniczną
    # (wdrożenie bez workera); `?wait=true` zawsze liczy synchronicznie. `analysis_embedded_worker` uruchamia pętlę workera w procesie API
    # (E2E, rozwój bez osobnego kontenera). Dzierżawa: worker przedłuża ją przy każdym zapisie postępu; po jej wygaśnięciu zadanie
    # jest wznawiane (do `analysis_job_max_attempts` prób), potem `failed/WORKER_LOST`. Zadanie niepodjęte w `queue_timeout` to `failed/QUEUE_TIMEOUT`.
    analysis_async_enabled: bool = True
    analysis_embedded_worker: bool = False
    analysis_worker_concurrency: int = Field(default=2, ge=1, le=16)
    analysis_worker_poll_seconds: float = Field(default=0.5, gt=0)
    analysis_worker_tick_seconds: float = Field(default=0.5, gt=0)
    analysis_worker_lease_seconds: float = Field(default=60.0, gt=0)
    analysis_worker_metrics_port: int = Field(default=9101, ge=0, le=65535)
    analysis_job_max_attempts: int = Field(default=2, ge=1, le=5)
    analysis_job_queue_timeout_seconds: float = Field(default=300.0, gt=0)
    analysis_job_queue_max_depth: int = Field(default=200, ge=1)
    analysis_job_token_ttl_seconds: int = Field(default=3600, ge=60)
    analysis_job_sse_max_seconds: float = Field(default=600.0, gt=0)
    # Publiczne API (#348, ADR-066): ``/api/v1/analyses``, ``/api/v1/batches``, klucze API wydawane przez ``/api/v1/admin/api-keys``
    # (X-Admin-Key). Wartości domyślne dotyczą NOWYCH kluczy (operator może je nadpisać per klucz); to propozycje, nie umowa handlowa.
    # ``rate_limit_api_v1_per_minute`` to limit per IP przed uwierzytelnieniem (ochrona przed zgadywaniem kluczy), a limit per klucz
    # liczy się po nim. ``api_batch_max_items`` jest twardym sufitem partii niezależnie od klucza; ``api_batch_csv_max_bytes`` — rozmiar CSV.
    rate_limit_api_v1_per_minute: int = Field(default=600, ge=1)
    api_key_default_rate_limit_per_minute: int = Field(default=60, ge=1)
    api_key_default_daily_quota: int = Field(default=500, ge=0)
    api_key_default_max_active_jobs: int = Field(default=4, ge=1, le=100)
    api_key_default_max_batch_items: int = Field(default=50, ge=1)
    api_batch_max_items: int = Field(default=100, ge=1, le=1000)
    api_batch_csv_max_bytes: int = Field(default=262_144, ge=1_024)
    api_batch_dispatch_interval_seconds: float = Field(default=1.0, gt=0)
    api_batch_zip_max_items_with_reports: int = Field(default=50, ge=1)
    retention_api_job_days: int = Field(default=30, ge=2, le=3_650)
    # Obserwowanie działek (#347, ADR-068): okresowe ponowne analizy z diffem sekcja po sekcji i listą zmian w aplikacji (bez poczty
    # i bez webhooków). To domyślne wartości do strojenia przez właściciela: interwał (grzeczność wobec źródeł), budżet ponownych analiz
    # na dobę, limity liczby obserwacji, najkrótszy odstęp między sprawdzeniami wywołanymi zmianą wydań danych oraz zestaw porównywanych
    # sekcji (``watch_sections``; nieznane nazwy są ignorowane). ``watch_tick_interval_seconds`` to częstotliwość obiegu w pętli workera.
    watch_enabled: bool = True
    watch_sections: str = "parcel,mpzp,pog,risk_flood,risk_nature,landslides,geology,heritage,power_lines,road_context,neighbour_buildings"
    watch_default_interval_days: int = Field(default=7, ge=1, le=365)
    watch_min_interval_days: int = Field(default=1, ge=1, le=365)
    watch_max_interval_days: int = Field(default=90, ge=1, le=365)
    watch_max_active: int = Field(default=200, ge=1)
    watch_max_per_parcel: int = Field(default=10, ge=1)
    watch_daily_budget: int = Field(default=100, ge=1)
    watch_min_recheck_hours: int = Field(default=24, ge=1)
    watch_release_scan_seconds: float = Field(default=900.0, gt=0)
    watch_manual_min_seconds: int = Field(default=3600, ge=0)
    watch_max_failures: int = Field(default=8, ge=1)
    watch_pending_timeout_minutes: int = Field(default=120, ge=5)
    watch_batch_size: int = Field(default=10, ge=1, le=100)
    watch_tick_interval_seconds: float = Field(default=30.0, gt=0)
    watch_ttl_days: int = Field(default=365, ge=7, le=3_650)
    retention_watch_diff_days: int = Field(default=365, ge=7, le=3_650)
    # Pomiar czasu etapów i liczby żądań wychodzących w nagłówkach odpowiedzi (Task 27.2, ``app/core/timing.py``); domyślnie wyłączony.
    request_timing_enabled: bool = False
    import_artifact_storage_dir: str = "/tmp/dzialki-import-artifacts"
    # Retencja danych (#342, ADR-042; ``python -m app.maintenance purge``). Analizy: usuwane po tylu dniach bez odczytu
    # (``last_accessed_at``, a bez niego ``analyzed_at``); 365 = 12 miesięcy. Kafle: pliki w katalogu cache kafli starsze
    # niż tyle dni (powyżej najdłuższego ``*_TILE_STALE_TTL_SECONDS`` = 30 dni). Artefakty importu: pliki oryginałów
    # wydań starszych niż aktywne − N (tyle poprzednich wydań na źródło i zakres zostaje) i starsze niż minimalny wiek.
    # Liczniki limitera: wiersze ``rate_limit_counters`` starsze niż tyle godzin. Partia: tyle analiz na jedną transakcję.
    retention_analysis_days: int = Field(default=365, ge=30, le=3_650)
    retention_tile_cache_days: int = Field(default=45, ge=2, le=3_650)
    retention_import_artifact_keep_releases: int = Field(default=2, ge=0, le=50)
    retention_import_artifact_min_age_days: int = Field(default=30, ge=1, le=3_650)
    retention_rate_limit_counter_hours: int = Field(default=24, ge=1, le=8_760)
    retention_batch_size: int = Field(default=200, ge=1, le=10_000)
    retention_analysis_job_hours: int = Field(default=24, ge=1, le=8_760)
    # Import z WFS (AU-106, ADR-024): liczba równoległych żądań stron (limit grzeczności wobec Rejestru
    # Urbanistycznego, który zwraca strony po 10 obiektów i nie honoruje większego ``count``) oraz odstęp
    # komunikatów postępu na stderr.
    import_wfs_concurrency: int = 4
    import_progress_interval_seconds: float = 10.0
    # Import krajowy POG z GML Rejestru Urbanistycznego (ADR-026). Adres bazowy to kontrakt katalogu (``pog_app``, zasób
    # ``ru_published``); tutaj są limity grzeczności i zasobów. RU odpowiada HTTP 429 przy > kilku żądaniach na sekundę,
    # dlatego żądania są rozstawiane w czasie niezależnie od współbieżności przetwarzania.
    ru_published_min_interval_seconds: float = 1.2
    ru_published_timeout_seconds: float = 180.0
    ru_published_max_gml_bytes: int = 160 * 1024 * 1024
    pog_national_concurrency: int = 3
    pog_national_xml_max_nodes: int = 8_000_000
    pog_national_memory_budget_bytes: int = 160 * 1024 * 1024
    pog_national_max_withdraw_fraction: float = 0.1
    # Harmonogram (usługa ``pog-sync``): odstęp przebiegów przyrostowych i pętla kolejki zleceń na żądanie.
    pog_sync_interval_seconds: int = 24 * 3600
    pog_sync_queue_poll_seconds: int = 15
    pog_on_demand_import_enabled: bool = True
    pog_import_job_max_attempts: int = 3
    # Strefy-okruchy w wynikach POG (AU-110, issue 303): strefa z udziałem w działce poniżej ``pog_sliver_min_pct`` [%]
    # ORAZ polem poniżej ``pog_sliver_min_sqm`` [m²] jest artefaktem styku sąsiednich stref — poza tabelą główną.
    pog_sliver_min_pct: float = Field(default=0.5, ge=0.0, le=100.0)
    pog_sliver_min_sqm: float = Field(default=1.0, ge=0.0)
    import_area_tolerance_ratio: float = 0.02
    import_overlap_tolerance_sqm: float = 0.01
    import_topology_tolerance_m: float = 0.05
    import_topology_area_tolerance_sqm: float = 0.01

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        # Błąd walidacji nie powtarza wartości wejściowej: inaczej zła lista ``ACCESS_TOKEN_SECRETS``
        # (albo ``GEMINI_API_KEY``) trafiłaby z sekretami do logu startu kontenera.
        hide_input_in_errors=True,
    )

    @field_validator(
        "mpzp_llm_daily_token_limit",
        "mpzp_llm_daily_cost_limit_usd",
        "mpzp_llm_monthly_token_limit",
        "mpzp_llm_monthly_cost_limit_usd",
        "mpzp_llm_alarm_daily_cost_usd",
        mode="before",
    )
    @classmethod
    def empty_limit_means_unlimited(cls, value: Any) -> Any:
        # ``MPZP_LLM_DAILY_TOKEN_LIMIT=`` (pusty) znaczy „bez limitu”, a nie 0.
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("db_pool_size", "db_max_overflow", mode="before")
    @classmethod
    def blank_pool_value_means_derived(cls, value: Any) -> Any:
        # ``DB_POOL_SIZE=`` (pusty, jak w docker-compose.yml) = wartość wyliczona z budżetu połączeń.
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("metrics_token", mode="before")
    @classmethod
    def validate_metrics_token(cls, value: Any) -> Any:
        # ``METRICS_TOKEN=`` (pusty, jak w docker-compose.yml) = endpoint wyłączony; krótki token to błąd konfiguracji.
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        raw = value.get_secret_value() if isinstance(value, SecretStr) else str(value)
        if len(raw.strip()) < 16:
            raise ValueError("METRICS_TOKEN musi mieć co najmniej 16 znaków (albo być pusty, aby wyłączyć /metrics).")
        return value

    @field_validator("access_token_secrets")
    @classmethod
    def validate_access_token_secrets(cls, value: str) -> str:
        # Błędna lista kluczy zatrzymuje start: ciche pominięcie wpisu unieważniłoby tokeny.
        parse_token_secrets(value)
        return value

    @field_validator("rate_limit_trusted_proxies")
    @classmethod
    def validate_trusted_proxies(cls, value: str) -> str:
        # Błędny wpis zatrzymuje start: ciche pominięcie zmieniłoby, komu ufamy.
        for entry in value.split(","):
            item = entry.strip()
            if item:
                try:
                    ipaddress.ip_network(item, strict=False)
                except ValueError as exc:
                    raise ValueError(
                        f"RATE_LIMIT_TRUSTED_PROXIES: {item!r} nie jest adresem IP ani siecią CIDR."
                    ) from exc
        return value

    @field_validator("backend_cors_origins", mode="before")
    @classmethod
    def parse_backend_cors_origins(cls, value: Any) -> Any:
        if isinstance(value, str):
            # W .env.example trzymamy prosty zapis tekstowy, żeby konfiguracja Compose
            # była czytelna także bez znajomości składni JSON dla list.
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @property
    def docs_enabled(self) -> bool:
        if self.api_docs_enabled is not None:
            return self.api_docs_enabled
        return self.app_env.strip().lower() not in {"production", "prod"}


settings = Settings()
