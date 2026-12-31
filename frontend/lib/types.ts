export type MapAnalyzeRequest = {
  method: "map";
  lon: number;
  lat: number;
};

export type AddressAnalyzeRequest = {
  method: "address";
  /** Etykieta wybranego adresu (kontekst/audyt) — nie jest ponownie geokodowana. */
  query: string;
  /** Długość geograficzna DOKŁADNIE wybranej sugestii (WGS84). */
  selected_lon: number;
  /** Szerokość geograficzna DOKŁADNIE wybranej sugestii (WGS84). */
  selected_lat: number;
  /** Opcjonalny, stabilny identyfikator wybranej sugestii. */
  selected_result_id?: string | null;
};

export type ParcelIdAnalyzeRequest = {
  method: "parcel_id";
  parcel_identifier: string;
};

/** Teren złożony z 2–20 działek ULDK (AU-211); analiza dotyczy sumy ich geometrii (do 100 ha). */
export type ParcelsAnalyzeRequest = {
  method: "parcels";
  parcel_identifiers: string[];
  label?: string | null;
};

/** Wielokąt GeoJSON (Polygon/MultiPolygon, WGS84, lon/lat) do 500 wierzchołków i 100 ha (AU-211). */
export type PolygonGeometry = {
  type: "Polygon";
  coordinates: [number, number][][];
};

export type PolygonAnalyzeRequest = {
  method: "polygon";
  geometry: PolygonGeometry;
  label?: string | null;
};

export type AnalyzeRequest =
  | MapAnalyzeRequest
  | AddressAnalyzeRequest
  | ParcelIdAnalyzeRequest
  | ParcelsAnalyzeRequest
  | PolygonAnalyzeRequest;

export type AnalyzeResumeRequest = {
  analysis_id: number;
  /** Token dostępu z pola `access_token` wyniku analizy (AU-005); bez niego backend zwraca 403. */
  access_token: string;
  /** Symbol strefy MPZP odczytany przez użytkownika z mapy rastrowej (surowy wpis do 200 znaków; serwer sprowadza go do formy kanonicznej ≤ 40 znaków). */
  zone_symbol: string;
};

export type SourceMetadata = {
  data_as_of?: string | null;
  data_as_of_basis?: string | null;
  data_as_of_reason?: string | null;
  data_as_of_status?: "known" | "unknown";
  source_id?: string | null;
  source_version?: string | null;
  artifact_sha256?: string | null;
  data_release_id?: number | null;
  act_version?: string | null;
  source_name: string;
  source_url: string | null;
  fetched_at: string | null;
  response_status: number | null;
  confidence: number;
  manual_review_required: boolean;
};

export type PreviewSourceKey = "mpzp" | "pog" | "kiut";

/** Publiczny, bezpieczny kontrakt źródła podglądowego zwracany przez backend. */
export type PreviewSource = {
  source_key: PreviewSourceKey;
  /** Nakładki (MPZP, POG, KIUT); podkład ortofotomapy (`basemap`) jest odfiltrowany w `getPreviewSources`. */
  kind?: "overlay";
  label: string;
  attribution: string;
  min_zoom: number;
  max_zoom: number;
  tile_size: 256 | 512;
  tile_url_template: string;
  legal_note: string;
  info_url: string;
  catalog_status: string;
};

export type WarningMessage = {
  code: string;
  message: string;
  /** `error` to wyłącznie awaria źródła lub systemu; brak danych to `info` albo `warning` (#329). */
  severity: "info" | "warning" | "error";
  source_name: string | null;
  /** Kody wszystkich zgrupowanych ostrzeżeń o tej samej treści (zawiera `code`). */
  codes?: string[];
  /** Sekcje, których dotyczy ostrzeżenie o tej treści. */
  sections?: string[];
};

export type GeometryMetrics = {
  area_sqm: number;
  area_ha: number;
  perimeter_m: number;
  is_valid: boolean;
  geometry_repaired: boolean;
  /** Dłuższy bok minimalnego prostokąta obrysu [m]; null — geometria zdegenerowana (brak wymiaru to nie 0 m). Brak pola = odpowiedź sprzed AU-210. */
  length_m?: number | null;
  /** Krótszy bok minimalnego prostokąta obrysu [m]. */
  width_m?: number | null;
  /** Współczynnik kształtu 4·π·P/O² (1 — koło); null — geometria zdegenerowana. */
  shape_factor?: number | null;
};

/** Wierzchołek obrysu (AU-210): x — wschód, y — północ w EPSG:2180; długość odcinka do następnego wierzchołka. */
export type BoundaryPoint = {
  number: number;
  part: number;
  /** 0 — kontur zewnętrzny, ≥1 — otwór. */
  ring: number;
  x_2180_m: number;
  y_2180_m: number;
  lon: number;
  lat: number;
  segment_length_m: number;
};

export type BoundaryPointsTable = {
  schema_version: string;
  point_count: number;
  ring_count: number;
  /** Prawda, gdy `points` zawiera tylko początek listy; pełną niosą pliki do pobrania. */
  truncated: boolean;
  geometry_state: "valid" | "repaired";
  source_name: string;
  fetched_at: string | null;
  annotation: string;
  points: BoundaryPoint[];
};

export type ParcelGeometryResponse = {
  parcel_identifier: string;
  geometry_geojson: Record<string, unknown>;
  metrics: GeometryMetrics;
  source: SourceMetadata;
  /**
   * Obszar zabudowy po technicznym odsunięciu od granicy działki, jako
   * GeoJSON Feature w WGS84. To techniczne przybliżenie
   * (is_technical_approximation=true we properties), nie ostateczna linia
   * zabudowy z MPZP i nie geometria netto po odjęciu stref ochronnych sieci.
   * null, gdy odsunięcie zredukowało obszar do zera.
   */
  buildable_area_geojson: Record<string, unknown> | null;
  /** Tabela wierzchołków obrysu (AU-210); brak pola = odpowiedź sprzed tej sekcji. */
  boundary?: BoundaryPointsTable | null;
};

export type MpzpAssignmentMethod =
  | "vector_intersection"
  | "document_candidate"
  | "manual_user_input"
  | "legacy";

/** Rodzaj warunku, od którego zależy wartość parametru uchwały (PV3-08). */
export type MpzpConditionKind = "building_type" | "roof_type" | "subzone" | "location" | "other";

/**
 * unconditional — wartość bez warunku; conditional — wartość alternatywna z warunkami (np. inna
 * wysokość dla dachu płaskiego), NIE sprzeczność; conflict — ta sama przesłanka ma kilka wartości.
 */
export type MpzpValueKind = "unconditional" | "conditional" | "conflict";

/** Warunek wartości: rodzaj, nazwa do wyświetlenia i dosłowny cytat z uchwały. */
export type MpzpValueCondition = {
  kind: MpzpConditionKind;
  label: string;
  quote: string;
};

/** Status przeglądu wartości z indeksu offline aktów (MP-06, ADR-037). */
export type MpzpIndexReviewStatus = "auto" | "auto_agreed" | "needs_review" | "reviewed";

/** Pochodzenie wartości z indeksu aktów: wersja aktu, data odczytu i status przeglądu; brak — tor w żądaniu. */
export type MpzpIndexRef = {
  version_id: number;
  value_id: number;
  read_at: string;
  review_status: MpzpIndexReviewStatus;
  /** Oznaczenie dla użytkownika, np. „odczyt automatyczny”, „wymaga przeglądu”, „przeglądnięte”. */
  review_label: string;
  document_sha256?: string | null;
  /** MP-06 (przyrost 2): wersja „niezweryfikowana od <data>” — dokument źródłowy niedostępny po 3 próbach; data ostatniego udanego sprawdzenia. */
  unverified_since?: string | null;
  /** Oznaczenie gotowe do pokazania, np. „niezweryfikowana od 2026-11-20”; brak — wersja zweryfikowana. */
  verification_label?: string | null;
  /** `value_id` wartości poprzedniej wersji aktu, której decyzja przeglądu przeszła na tę wartość. */
  review_carried_from?: number | null;
};

/** Rola odwołania (MP-11, ADR-021 aneks): gdzie leży wartość względem miejsca odwołania. */
export type MpzpReferenceRole = "value_at_target" | "scope_of_value" | "exception";

/** Jedno przejście odwołania: miejsce odwołania i miejsce docelowe, oba z cytatem i stroną. */
export type MpzpReferenceHop = {
  address: string | null;
  from_quote: string;
  from_page: number | null;
  from_path?: string | null;
  to_quote: string;
  to_page: number | null;
  to_path?: string | null;
};

/** Ślad odwołania wartości (MP-11); brak pola — wartość z tekstu sekcji strefy. */
export type MpzpReferenceTrace = {
  role: MpzpReferenceRole;
  depth: number;
  hops: MpzpReferenceHop[];
};

/** Kandydatura parametru uchwały z cytowalnym dowodem (BK-203). */
export type MpzpParameterEvidence = {
  name: string;
  normalized_value: number | string | null;
  raw_value: string | null;
  unit: string | null;
  evidence_text: string | null;
  page_number: number | null;
  segment_id: string | null;
  legal_unit_id: number | null;
  document_sha256: string | null;
  document_version_id: number | null;
  parser_version: string | null;
  extraction_method: string | null;
  confidence: number;
  /** Wspólne ID sprzecznych kandydatur; brak automatycznego wyboru. */
  conflict_group_id: string | null;
  manual_review_required: boolean;
  /** Warunki wartości (PV3-08); brak lub pusta lista = wartość bezwarunkowa (także zapisy sprzed PV3-08). */
  conditions?: MpzpValueCondition[];
  /** Brak w odpowiedziach sprzed PV3-08: wtedy `conflict` przy `conflict_group_id`, inaczej `unconditional`. */
  value_kind?: MpzpValueKind;
  /** Strategia dopasowania silnika ilości (PV3-07), np. `comparative`. */
  extraction_strategy?: string | null;
  /** Przeróbki zapisu przy normalizacji (np. `ratio_to_percent`, `degree_artifact`). */
  normalization_flags?: string[];
  /**
   * PV3-13/14: obecne wyłącznie dla wartości z modelu językowego po bramkach deterministycznych
   * (`extraction_method = "llm_verified"`). Taka wartość jest kandydatem do ręcznej weryfikacji,
   * nigdy „verified”, i nie wypełnia płaskich pól strefy.
   */
  review_status?: "ai_candidate";
  model_id?: string;
  prompt_version?: string;
  response_sha256?: string;
  /** MP-06: pochodzenie z indeksu offline (wersja aktu, data odczytu, status przeglądu). */
  index_ref?: MpzpIndexRef | null;
  /** MP-11: wartość ustalona przez odwołanie (§/ust./pkt) — z cytatem miejsca odwołania i docelowego. */
  via_reference?: MpzpReferenceTrace | null;
  /** MP-08: obszar słów wartości na stronie skanu (punkty PDF); wycinek obrazu zwraca API przeglądu operatora. */
  evidence_region?: MpzpEvidenceRegion | null;
};

/** MP-08: prostokąt wartości na stronie skanu, w punktach PDF (1/72 cala) od lewego górnego rogu. */
export type MpzpEvidenceRegion = {
  page_number: number;
  left: number;
  top: number;
  width: number;
  height: number;
  unit: "pt";
  method: "char_span" | "token_match";
};

/** Stan pary (strefa, parametr) wg kontraktu MPZP 1.0 (ADR-035). */
export type MpzpParameterStatusCode =
  | "stated"
  | "not_stated_in_text"
  | "on_drawing"
  | "unresolved"
  | "not_checked";

export type MpzpScopeKind = "zone_section" | "general_clause" | "residual_clause" | "fallback";

/** Jedna wartość parametru z warunkiem i cytatem; kilka wartości z warunkami to nie sprzeczność. */
export type MpzpStatedValue = {
  value: number | string | null;
  unit: string | null;
  raw_value: string | null;
  quote: string | null;
  page_number: number | null;
  conditions: MpzpValueCondition[];
  value_kind: MpzpValueKind;
  scope_kind: MpzpScopeKind | null;
  manual_review_required: boolean;
  review_status: "ai_candidate" | null;
  /** Indeks pełnego dowodu w `MpzpZoneResult.parameters`. */
  parameter_index: number | null;
  index_ref?: MpzpIndexRef | null;
  via_reference?: MpzpReferenceTrace | null;
};

export type MpzpParameterStatus = {
  /** Nazwa parametru w katalogu parsera, np. `max_building_height_m`. */
  parameter: string;
  api_field: string | null;
  status: MpzpParameterStatusCode;
  reason_code: string | null;
  reason: string | null;
  values: MpzpStatedValue[];
  /** Cytat dowodzący przeczytania sekcji strefy (dla `not_stated_in_text`). */
  basis_quote: string | null;
  basis_page_number: number | null;
  /** Czy odwołania (§, ust., rysunek) rozwiązano; parser jeszcze tego nie robi. */
  references_followed: boolean;
  manual_review_required: boolean;
};

/** Ustalenie opisowe uchwały (przeznaczenie, zakaz, dopuszczenie…) z cytatem i stroną. */
export type MpzpDescriptiveProvision = {
  kind: string;
  text: string | null;
  quote: string | null;
  page_number: number | null;
  legal_unit_id: number | null;
  conditions: MpzpValueCondition[];
  scope_kind: MpzpScopeKind | null;
  manual_review_required: boolean;
  review_status: "ai_candidate" | null;
  parameter_index: number | null;
  index_ref?: MpzpIndexRef | null;
};

export type MpzpZoneResult = {
  zone_symbol: string;
  primary_use: string | null;
  supplementary_use: string | null;
  max_building_height_m: number | null;
  max_floors: number | null;
  min_biologically_active_pct: number | null;
  max_floor_area_ratio: number | null;
  min_floor_area_ratio: number | null;
  max_building_coverage_pct: number | null;
  /** Pole przecięcia; null — udział nieustalony (brak wektora, np. symbol ręczny). */
  intersection_area_sqm: number | null;
  /** Udział w działce; null — nieustalony, nigdy nie zakładamy 100%. */
  intersection_pct: number | null;
  /** Pomocniczo: strefa o największym ustalonym udziale; nie zastępuje pełnej listy. */
  is_dominant: boolean;
  source: SourceMetadata;
  /** Stabilne ID wydzielenia z wersjonowanego wektora (BK-202). */
  zone_id?: string | null;
  act_identifier?: string | null;
  act_version?: string | null;
  act_version_id?: number | null;
  data_release_id?: number | null;
  document_url?: string | null;
  /** Wydzielenie tylko styka się z działką (pole ≤ 1e-6 m²). */
  touches_boundary?: boolean;
  assignment_method?: MpzpAssignmentMethod;
  intersection_geojson?: Record<string, unknown> | null;
  parameters?: MpzpParameterEvidence[];
  /** Wersja kontraktu stanu parametrów (ADR-035); brak pola = odpowiedź sprzed kontraktu (UI pokazuje jak dotąd). */
  contract_version?: string | null;
  /** Stan każdego parametru katalogu z powodem braku i cytatem; pola płaskie zostają bez zmian. */
  parameter_statuses?: MpzpParameterStatus[] | null;
  /** Ustalenia opisowe uchwały z cytatem i stroną. */
  descriptive_provisions?: MpzpDescriptiveProvision[] | null;
  manual_review_required?: boolean;
  /** Decyzja użytkownika w trybie ręcznym (BK-204). */
  manual_selection?: ManualZoneSelection | null;
};

/** Zapis ręcznego wskazania symbolu strefy wraz z przypiętą wersją dokumentu. */
export type ManualZoneSelection = {
  /** Symbol w formie kanonicznej (NFKC, jedna spacja wewnętrzna). */
  entered_symbol: string;
  /** Symbol dokładnie tak, jak wpisał go użytkownik; brak w zapisach sprzed PV3-04. */
  entered_symbol_raw?: string | null;
  plan_id: string | null;
  candidate_zone_symbols: string[];
  symbol_in_candidates: boolean;
  document_url: string | null;
  document_sha256: string | null;
  document_version_id: number | null;
  document_fetched_at: string | null;
  /** false — dokument nie był przypięty; parametry pozostają nieustalone. */
  document_pinned: boolean;
  selected_at: string;
};

/** Dokument przypięty przy wstrzymaniu analizy — dokładnie ten, który przeczyta resume. */
export type ManualZoneSourceDocument = {
  requested_url: string | null;
  requested_url_verified: boolean;
  media_type: string;
  filename: string | null;
  sha256: string;
  size_bytes: number;
  fetched_at: string | null;
  document_version_id: number | null;
  /** Względna ścieżka API z przypiętą kopią (nie adres zewnętrzny). */
  preview_path: string;
};

/** Materiał pokazywany przed formularzem symbolu strefy (BK-204). */
export type ManualZoneContext = {
  plan_id: string | null;
  candidate_zone_symbols: string[];
  document_status: "pinned" | "unavailable" | "not_provided";
  document: ManualZoneSourceDocument | null;
  raster_preview_source_key: "mpzp";
  symbol_max_length: number;
  /** Wzorzec formy kanonicznej symbolu — wspólny dla UI i API. */
  symbol_allowed_pattern: string;
  /** Wersja reguł symbolu (forma kanoniczna i wzorzec). */
  symbol_rules_version?: string;
  notice: string;
};

export type CompatibilityStatus =
  | "compatible"
  | "incompatible"
  | "uncertain"
  | "not_applicable"
  | "unknown";

export type CompatibilitySource = {
  kind: "rule_set" | "mpzp" | "pog";
  label: string;
  reference: string | null;
  version: string | null;
  as_of: string | null;
};

/** Para strefa MPZP × strefa POG; rozstrzygnięta para zawsze ma regułę i datę. */
export type CompatibilityZonePair = {
  mpzp_zone_symbol: string;
  mpzp_zone_id: string | null;
  mpzp_assignment_method: MpzpAssignmentMethod;
  mpzp_function: string | null;
  pog_zone_id: string;
  pog_zone_symbol: string | null;
  pog_zone_type: string;
  spatially_identified: boolean;
  overlap_area_sqm: number | null;
  overlap_pct: number | null;
  status: CompatibilityStatus;
  rule_result: "compatible" | "incompatible" | "uncertain" | null;
  rule_id: string | null;
  rule_version: string | null;
  source: string | null;
  as_of: string | null;
  rationale: string;
  manual_review_required: boolean;
};

export type LegacyCompatibilityEvidence = {
  origin: string;
  conflict_with_mpzp: boolean | null;
  result: string | null;
  reasoning: string | null;
  confidence: number | null;
};

/** Informacyjna ocena relacji MPZP–POG (BK-205) — nie opinia prawna. */
export type CompatibilityAssessment = {
  schema_version: string;
  status: CompatibilityStatus;
  reason_code: string;
  /** Data stanu prawnego, do którego odnosi się ocena. */
  as_of: string | null;
  rule_id: string | null;
  rule_version: string | null;
  aggregation: string;
  sources: CompatibilitySource[];
  rationale: string;
  manual_review_required: boolean;
  zone_pairs: CompatibilityZonePair[];
  informational_notice: string;
  legacy_evidence: LegacyCompatibilityEvidence | null;
};

/** Kanoniczny status prawny aktu (BK-106); pochodzi wyłącznie z urzędowego kodu. */
export type PogLegalStatus =
  | "binding"
  | "project"
  | "in_progress"
  | "superseded"
  | "unknown";

/** Pokrycie działki danymi przestrzennymi; brak geometrii ≠ brak aktu. */
export type PogCoverageStatus =
  | "available"
  | "partial"
  | "act_without_spatial_data"
  | "no_act_confirmed"
  | "unknown";

/** Stan operacyjny źródła w chwili analizy; nie zastępuje statusu prawnego. */
export type PogDataAvailability = "current" | "stale" | "unavailable";

export type PogStatusEvidence = {
  source_name: string;
  official: boolean;
  reference: string | null;
  source_id: string | null;
  raw_value: string | null;
  confirmed_at: string | null;
};

export type PogResult = {
  schema_version: string;
  legal_status: PogLegalStatus;
  coverage_status: PogCoverageStatus;
  data_availability: PogDataAvailability;
  /** Chwila potwierdzenia statusu; dla `stale` — data ostatniego potwierdzenia. */
  status_confirmed_at: string | null;
  legal_status_evidence: PogStatusEvidence | null;
  /** Wymagane dla `no_act_confirmed`: wskazanie urzędowego potwierdzenia. */
  coverage_evidence: PogStatusEvidence | null;
  act: PogActResult | null;
  zones: PogZoneResult[];
  /** Artefakty styku sąsiednich stref (poza `zones`, z flagą `topological_sliver`). */
  topological_slivers?: PogZoneResult[];
  dominant_zone_id: string | null;
  ouz: PogAreaResult[];
  downtown_areas: PogAreaResult[];
  social_infrastructure_standard_areas: PogAreaResult[];
  /** Przestarzałe lustro `legal_status` zachowane dla klientów POG v1. */
  status: PogLegalStatus;
  planning_zone: string | null;
  /** Znormalizowany typ dominującej strefy POG. */
  zone_type: string | null;
  /** Czy działka ma istotne powierzchniowe przecięcie z OUZ. */
  in_ouz: boolean;
  /** Udział dominującej strefy POG w powierzchni działki, w skali 0-1. */
  area_ratio: number | null;
  /** Czy działka ma powierzchniowe przecięcie z obszarem śródmiejskim POG. */
  in_downtown_area: boolean;
  uchwala_nr: string | null;
  uchwala_date: string | null;
  /** Czy wynik POG wymaga ręcznej weryfikacji. */
  manual_review_required: boolean;
  /**
   * Informacyjna ocena relacji MPZP–POG z regułami, parami stref i datą stanu
   * prawnego (BK-205); zastąpiła boolean `conflict_with_mpzp`.
   */
  compatibility_assessment: CompatibilityAssessment | null;
  /** Surowe atrybuty APP/GML lub WMS zachowane dla audytu parsera. */
  raw_attributes: Record<string, unknown> | null;
  ouz_intersection_area_sqm: number | null;
  ouz_intersection_pct: number | null;
  touches_ouz_boundary: boolean;
  /** Wersja stylu POG użyta przy analizie; brak = snapshot sprzed BK-403. */
  presentation_style?: PogPresentationStyleSnapshot | null;
  /** Numer stanu krajowego POG, z którego policzono wynik (ADR-026); `null` — wynik nie pochodzi z lokalnego rejestru. */
  registry_state_id?: number | null;
  /** Wersje aktów użyte w analizie (identyfikatory i `content_hash`) — pozwalają odtworzyć raport. */
  pinned_act_versions?: PogPinnedActVersion[];
  source: SourceMetadata | null;
};

export type PogPinnedActVersion = {
  act_version_id: number;
  act_identifier: string;
  object_version_id: string | null;
  content_hash: string;
  legal_status: PogLegalStatus;
  data_release_id: number | null;
  artifact_sha256: string | null;
};

// --- Wektorowe kafle POG (BK-401) -------------------------------------------

export type PogTileEdition = "all" | "binding" | "project";

export type PogTileLayerName =
  | "zones"
  | "ouz"
  | "downtown"
  | "social_infrastructure_standard"
  | "act_boundary";

/** Szablon URL kafli jednej edycji danych (obowiązujące / projekty) — osobne źródła wektorowe (ADR-026). */
export type PogTileEditionSource = {
  edition: Exclude<PogTileEdition, "all">;
  tile_url_template: string;
};

/**
 * Metadane stanu krajowego POG z URL-ami kafli MVT przypiętymi do `state_id` (ADR-026).
 *
 * Stan krajowy to zbiór wersji aktów aktywnych w rejestrze; numer rośnie przy każdej zmianie (import, wycofanie).
 * URL przypięty do numeru odtwarza zawsze ten sam zbiór — także po późniejszych importach innych gmin.
 */
export type PogTileState = {
  state_id: number;
  source_id: string;
  /** import | withdrawal | rollback | migration */
  kind: string;
  created_at: string | null;
  /** `false` — zatwierdzono już nowszy stan; mapa pozostaje przypięta do tego numeru. */
  is_current: boolean;
  act_count: number;
  /** Względny szablon URL kafli wszystkich edycji, np. /api/v1/map/pog/states/7/{z}/{x}/{y}.mvt */
  tile_url_template: string;
  editions_sources: PogTileEditionSource[];
  tile_schema: string;
  tile_format: string;
  layers: PogTileLayerName[];
  /** Najmniejszy zoom, od którego warstwa jest w kaflach (jedno źródło prawdy: serwer). */
  layer_min_zoom: Record<PogTileLayerName, number>;
  text_attributes_min_zoom: number;
  editions: PogTileEdition[];
  default_edition: PogTileEdition;
  min_zoom: number;
  max_zoom: number;
  extent: number;
  buffer: number;
  /** [min_lon, min_lat, max_lon, max_lat] w EPSG:4326. */
  bounds: [number, number, number, number] | null;
  acts_by_legal_status: Partial<Record<PogLegalStatus, number>>;
  /** Zasięg danych każdego aktu (BK-406). Pokrycie widoku jest oceniane z tych metadanych, a nie z pustego kafla. */
  coverage_areas?: PogCoverageArea[];
  /** `false` — część aktywnych wersji nie ma jeszcze wierszy mapy (np. po migracji); mapa jest niepełna. */
  map_ready: boolean;
  versions_without_map_rows: number;
  style_version: string;
  style_sha256: string;
  attribution: string;
  legal_note: string;
};

/**
 * Atrybuty cechy warstwy `zones` kafla MVT. Brak klucza parametru oznacza brak
 * wartości w danych (null), a nie zero — te same nazwy co `PogZoneResult`.
 */
export type PogZoneTileProperties = {
  feature_id: string;
  feature_version?: string;
  symbol?: string;
  /** Oznaczenie strefy w akcie (np. `9SK`), odrębne od symbolu (`SK`). */
  designation?: string;
  /** Nazwa strefy — w kaflu dopiero od z13 (`text_attributes_min_zoom`); pełna w szczegółach. */
  label?: string;
  legal_status: PogLegalStatus;
  teryt?: string;
  act_id: string;
  zone_code: string;
  max_overground_floor_area_ratio?: number;
  max_building_height_m?: number;
  max_building_coverage_pct?: number;
  min_biologically_active_pct?: number;
  parameters_informational?: boolean;
  primary_profiles?: string;
  additional_profiles?: string;
};

/** Zasięg danych aktu w wydaniu POG (EPSG:4326) i kompletność agregatu stref. */
export type PogCoverageArea = {
  act_id: string;
  teryt: string | null;
  legal_status: PogLegalStatus;
  bounds: [number, number, number, number] | null;
  has_boundary: boolean;
  /** `null` — agregat nie został policzony (wydanie sprzed BK-405). */
  is_complete: boolean | null;
  incomplete_reasons: string[];
};

/** Atrybuty cechy OUZ/OZS/OSDIS z kafla MVT. */
export type PogOverlayTileProperties = {
  feature_id: string;
  feature_version?: string;
  symbol?: string;
  label?: string;
  legal_status: PogLegalStatus;
  teryt?: string;
  act_id: string;
};

/** Atrybuty granicy aktu z warstwy `act_boundary` kafla MVT (przegląd krajowy; od z0). */
export type PogActTileProperties = {
  act_id: string;
  /** Tytuł aktu (przycięty do 200 znaków); pełny w szczegółach. */
  label?: string;
  legal_status: PogLegalStatus;
  teryt?: string;
  act_version?: string;
  resolution_number?: string;
  resolution_date?: string;
  valid_from?: string;
  effective_date?: string;
  version_started_on?: string;
};

/** Strefy, nakładki i granica aktu: warstwy, które inspektor odczytuje z wyrenderowanych kafli. */
export type PogFeatureLayer =
  | "zones"
  | "ouz"
  | "downtown"
  | "social_infrastructure_standard"
  | "act_boundary";

/** Warstwy obiektów (bez granicy aktu), których szczegóły pobiera `getPogFeatureDetails`. */
export type PogObjectLayer = Exclude<PogFeatureLayer, "act_boundary">;

/** Jedno trafienie inspektora — po deduplikacji cech z sąsiednich kafli. */
export type PogInspectorHit =
  | { key: string; layer: "zones"; featurePk: number | null; properties: PogZoneTileProperties }
  | {
      key: string;
      layer: Exclude<PogObjectLayer, "zones">;
      featurePk: number | null;
      properties: PogOverlayTileProperties;
    }
  | { key: string; layer: "act_boundary"; featurePk: number | null; properties: PogActTileProperties };

/**
 * Wynik kliknięcia mapy dla inspektora (BK-404). `queried = false`, gdy warstwy
 * POG nie były wyrenderowane — wtedy brak trafień nie jest „brakiem obiektu”.
 */
export type PogPointQuery = {
  lon: number;
  lat: number;
  hits: PogInspectorHit[];
  queried: boolean;
  /** Numer stanu krajowego, do którego przypięta jest mapa — szczegóły obiektów są pobierane z tego samego stanu. */
  stateId: number | null;
  /** Poziom przybliżenia w chwili kliknięcia: warstwy stref i obszarów są w kaflach dopiero od progów `layer_min_zoom`. */
  zoom?: number | null;
};

/**
 * Stan warstwy mapy (BK-406), niezależny od statusu prawnego aktu. Wyznaczany z
 * metadanych wydania i zdarzeń źródła, nigdy z liczby pikseli lub cech.
 */
export type LayerState =
  | "loading"
  | "available"
  | "partial"
  | "no_coverage"
  | "error"
  | "stale";

/** Stan pobrania metadanych przypiętego stanu krajowego POG. */
export type PogStateStatus =
  | { status: "loading"; state: null }
  | { status: "available"; state: PogTileState; checkedAt: string }
  | {
      status: "stale";
      state: PogTileState;
      /** Chwila ostatniego udanego sprawdzenia stanu. */
      checkedAt: string;
      reason: "refresh_failed" | "state_not_current";
    }
  | { status: "no_data"; state: null }
  | { status: "error"; state: null };

export type PogProfileDetails = {
  code: string;
  label: string | null;
  dictionary_source: string;
};

/** Szczegóły obiektu POG spoza kafla MVT (GET …/features/{feature_id}). */
export type PogFeatureDetails = {
  schema: string;
  tile_schema: string;
  state: {
    state_id: number;
    kind: string;
    created_at: string | null;
    is_current: boolean;
  };
  feature_pk: number;
  feature_id: string;
  feature_version: string | null;
  layer: PogObjectLayer;
  feature_type: string;
  symbol: string | null;
  /** Oznaczenie obiektu w akcie (np. `9SK`). */
  designation: string | null;
  label: string | null;
  zone_code: string | null;
  source_zone_type: string | null;
  /** Brak wartości to `null`, nigdy 0. Obiekty OUZ/OZS/OSDIS mają `{}`. */
  parameters: Record<string, number | null>;
  parameters_informational: boolean;
  primary_profiles: PogProfileDetails[];
  additional_profiles: PogProfileDetails[];
  act: {
    act_id: string;
    act_version: string | null;
    name: string | null;
    teryt: string | null;
    legal_status: PogLegalStatus;
    legal_status_code: string | null;
    resolution_number: string | null;
    resolution_date: string | null;
    legal_valid_from: string | null;
    legal_valid_to: string | null;
    /** Data wejścia w życie uchwały i początek wersji aktu w rejestrze (APP). */
    effective_date: string | null;
    version_started_on: string | null;
    /** Dziennik urzędowy uchwały (etykieta słownika RU) i odnośnik do tekstu uchwały (tylko zweryfikowany HTTPS). */
    official_journal: string | null;
    document_link: string | null;
    /** Karta aktu w Rejestrze Urbanistycznym i data publikacji aktu w RU (wykaz RU). */
    ru_act_url: string | null;
    ru_publish_date: string | null;
    publication_id: string | null;
    manual_review_required: boolean;
    act_version_id: number | null;
    data_release_id: number | null;
    release_label: string | null;
    artifact_sha256: string | null;
    content_hash: string | null;
  };
  source_reference: string | null;
};

export type PogAreaSummaryZone = {
  zone_code: string;
  area_sqm: number;
  area_sqkm: number;
  /** `null`, gdy brak mianownika (granicy aktu) — nigdy domyślne 100%. */
  share_pct: number | null;
  zone_count: number;
};

/** Agregat powierzchniowy stref aktu albo gminy (BK-405). */
export type PogAreaSummary = {
  schema: string;
  state_id: number;
  /** Numer stanu, w którym agregat powstał (gmina) — pochodzenie liczb. */
  computed_in_state_id: number | null;
  state_is_current: boolean;
  release_id: number;
  release_label: string;
  artifact_sha256: string | null;
  scope: "act" | "municipality";
  act_id: string | null;
  act_version: string | null;
  teryt: string | null;
  edition: "binding" | "project" | null;
  legal_status: PogLegalStatus | null;
  act_ids: string[];
  act_count: number;
  denominator_area_sqm: number | null;
  denominator_area_sqkm: number | null;
  denominator_source: string | null;
  zones_area_sqm: number;
  zones_area_sqkm: number;
  missing_area_sqm: number | null;
  missing_area_sqkm: number | null;
  overlap_area_sqm: number;
  outside_area_sqm: number;
  deduplicated_area_sqm: number | null;
  share_sum_pct: number | null;
  share_tolerance_pct: number;
  area_tolerance_sqm: number;
  zone_count: number;
  is_complete: boolean;
  incomplete_reasons: string[];
  zones: PogAreaSummaryZone[];
  method_version: string;
  computed_at: string;
};

export type PogAreaSummaryScope =
  | { actId: string }
  | { teryt: string; edition: "binding" | "project" };

/** Rekord metadanych CSW RU zamrożony w snapshotcie wyniku (BK-107). */
export type CatalogMetadataSource = {
  record_id: string;
  resource_identifier: string | null;
  title: string | null;
  publication_date: string | null;
  revision_date: string | null;
  creation_date: string | null;
  date_stamp: string | null;
  metadata_url: string | null;
  metadata_url_verified: boolean;
  references: string[];
  record_sha256: string | null;
  response_sha256: string | null;
  fetched_at: string | null;
};

export type FormalDocumentStatus = "current" | "superseded" | "unavailable" | "unresolved";

/** Dokument formalny powiązany z wersją aktu po identyfikatorze i wersji. */
export type FormalDocumentSource = {
  document_identifier: string;
  document_version: string | null;
  publication_id: string | null;
  title: string | null;
  short_name: string | null;
  identification_number: string | null;
  relation: string | null;
  document_date: string | null;
  effective_date: string | null;
  repeal_date: string | null;
  link: string | null;
  /** Tylko zweryfikowany HTTPS może być klikalny. */
  link_verified: boolean;
  record_sha256: string | null;
  status: FormalDocumentStatus;
  /** Widoczne ostrzeżenie dla dokumentu nieaktualnego/niedostępnego. */
  warning: string | null;
};

/** Akt i dokładna wersja z łańcuchem provenance (BK-107). */
export type PogActResult = {
  id: string;
  version: string | null;
  title: string | null;
  resolution_number: string | null;
  resolution_date: string | null;
  act_identifier?: string | null;
  act_version?: string | null;
  publication_id?: string | null;
  version_started_at?: string | null;
  publication_date?: string | null;
  valid_from?: string | null;
  valid_to?: string | null;
  gml_url?: string | null;
  gml_url_verified?: boolean;
  card_url?: string | null;
  card_url_verified?: boolean;
  data_release_id?: number | null;
  release_label?: string | null;
  artifact_sha256?: string | null;
  fetched_at?: string | null;
  metadata?: CatalogMetadataSource | null;
  formal_documents?: FormalDocumentSource[];
};

export type PogProfileResult = {
  code: string;
  label: string | null;
  dictionary_source: string;
};

export type PogZoneResult = {
  id: string;
  symbol: string | null;
  type: string;
  label: string | null;
  area_sqm: number;
  area_pct: number;
  max_overground_floor_area_ratio: number | null;
  max_building_height_m: number | null;
  max_building_coverage_pct: number | null;
  min_biologically_active_pct: number | null;
  primary_profile: PogProfileResult[];
  additional_profiles: PogProfileResult[];
  source: SourceMetadata | null;
  /** Artefakt styku sąsiednich stref (AU-110): zachowany w zapisie, poza tabelą główną. */
  topological_sliver?: boolean;
  feature_version?: string | null;
  /** Oficjalny URL GML obiektu strefy — źródło parametrów. */
  gml_url?: string | null;
  gml_url_verified?: boolean;
  /** Przecięcie strefy z działką jako GeoJSON Feature w WGS84 (prezentacja). */
  geometry_geojson?: Record<string, unknown> | null;
};

export type PogAreaResult = {
  id: string;
  symbol: string | null;
  label: string | null;
  area_sqm: number;
  area_pct: number;
  touches_boundary: boolean;
  source: SourceMetadata | null;
  feature_version?: string | null;
  gml_url?: string | null;
  gml_url_verified?: boolean;
  geometry_geojson?: Record<string, unknown> | null;
};

/** Zamrożona wersja stylu POG z chwili analizy (BK-403). */
export type PogPresentationStyleSnapshot = {
  style_version: string;
  style_sha256: string;
  zones: Record<string, { label: string; fill: string; outline: string }>;
  unknown_zone: Record<string, unknown>;
  null_style: Record<string, unknown>;
  overlays: Record<string, Record<string, unknown>>;
};

export type InfrastructureResult = {
  network_type: string;
  buffer_m: number;
  /** Powierzchnia technicznego obszaru zabudowy odjęta przez tę strefę ochronną. */
  zone_area_sqm: number;
  /** Źródło lub podstawa konfiguracji reguły bufora. */
  rule_source: string | null;
  /** Pewność technicznej reguły bufora w skali 0-1. */
  rule_confidence: number | null;
  /** Uwagi i ograniczenia zastosowanej reguły bufora. */
  rule_note: string | null;
  /** Czy strefa faktycznie pomniejszyła obszar zabudowy. */
  affects_buildable_area: boolean;
  /** Oryginalny przebieg sieci jako GeoJSON Feature w WGS84. */
  network_geometry_geojson: Record<string, unknown> | null;
  /** Efektywna strefa ochronna jako GeoJSON Feature w WGS84. */
  protection_zone_geojson: Record<string, unknown> | null;
  source: SourceMetadata;
};

export type UtilitiesPreviewResult = {
  coverage_status: "covered" | "not_covered" | "unknown";
  county_name: string | null;
  /** True oznacza potwierdzoną publikację GESUT dla powiatu, nie obecność sieci. */
  layer_available: boolean;
  /** Kod przyczyny statusu `unknown` (np. `KIUT_EMPTY_RESPONSE` — pusta odpowiedź usługi); w pozostałych `null`. */
  reason_code?: string | null;
  /** Nota poglądowa; nigdy nie zawiera wyliczonych odległości ani liczby sieci. */
  note: string;
  source: SourceMetadata;
};

export type RiskSectionName = "flood" | "nature";
export type RiskSeverity = "low" | "medium" | "high";
export type RiskProximityStatus = "intersection" | "near" | "none_within_radius";

export type RiskProximityResult = {
  category: string;
  label: string;
  layer_name: string;
  status: RiskProximityStatus;
  search_radius_m: number;
  distance_m: number | null;
  feature_id: string | null;
  name: string | null;
  probability_class: string | null;
  return_period_years: number | null;
  informational_only: boolean;
};

export type PreliminaryFloodRiskAssessment = {
  status: "contract_required" | "available" | "unavailable" | "unknown";
  method: "WORP";
  reason_code: string;
  source_layers: string[];
  value: string | null;
  note: string;
};

/**
 * Obiekt ryzyka (BK-303). Pola strukturalne są jedynym nośnikiem danych;
 * `description` to tekst prezentacyjny. `null`/brak pola = wartość nieznana
 * (zapis sprzed BK-303), nigdy 0.
 */
export type RiskResult = {
  risk_type: string;
  section?: RiskSectionName | null;
  /** Unikalny identyfikator obiektu w źródle (gml:id). */
  feature_id?: string | null;
  severity?: RiskSeverity | null;
  probability_class?: string | null;
  /** Okres powtarzalności wyłącznie z atrybutu returnPeriod źródła. */
  return_period_years?: number | null;
  protection_type?: string | null;
  name?: string | null;
  intersection_area_sqm?: number | null;
  intersection_pct?: number | null;
  /** True: obiekt wyłącznie styka się z granicą działki. */
  touches_boundary?: boolean | null;
  proximity_status?: RiskProximityStatus | null;
  /** Odległość od poligonu działki w EPSG:2180; null oznacza brak pomiaru. */
  distance_m?: number | null;
  search_radius_m?: number | null;
  layer_name?: string | null;
  informational_only?: boolean;
  description: string;
  /** Przecięcie strefy ryzyka z działką jako GeoJSON Feature w WGS84. */
  geometry_geojson: Record<string, unknown> | null;
  warnings?: string[];
  source: SourceMetadata;
};

export type RiskSectionStatus = "available" | "unavailable" | "error" | "unknown";
export type RiskRelation =
  | "no_match"
  | "none_within_radius"
  | "near"
  | "boundary_only"
  | "intersection"
  | "unknown";

/** Status i provenance sekcji ryzyka niezależnie od listy obiektów. */
export type RiskSectionResult = {
  schema_version: string;
  section: RiskSectionName;
  status: RiskSectionStatus;
  reason_code: string | null;
  relation: RiskRelation;
  feature_count: number | null;
  intersecting_feature_count: number | null;
  boundary_feature_count: number | null;
  near_feature_count: number | null;
  /** Pole sumy mnogościowej przecięć (bez podwójnego liczenia), m². */
  union_intersection_area_sqm: number | null;
  /** Udział sumy mnogościowej przecięć w działce, % (≤ 100). */
  union_intersection_pct: number | null;
  feature_ids: string[];
  nearest_distance_m: number | null;
  proximities: RiskProximityResult[];
  preliminary_assessment: PreliminaryFloodRiskAssessment | null;
  source: SourceMetadata | null;
  warnings: string[];
};

/**
 * Status pomiaru rzeźby terenu (BK-301). Brak pokrycia, niedostępność i
 * zapis bez danych NIE są płaskim terenem — wysokości są wtedy null, nie 0.
 */
export type TerrainStatus = "available" | "no_coverage" | "unavailable" | "unknown";

export type TerrainSlopeStatistics = {
  mean_deg: number;
  median_deg: number;
  /** 90. percentyl (interpolacja liniowa R-7). */
  p90_deg: number;
  max_deg: number;
  mean_pct: number;
  median_pct: number;
  p90_pct: number;
  max_pct: number;
};

export type TerrainSlopeClass = {
  class_id: string;
  label: string;
  /** Dolna granica klasy (włącznie), %. */
  min_pct: number;
  /** Górna granica klasy (rozłącznie), %; null — klasa otwarta. */
  max_pct: number | null;
  pixel_count: number;
  area_sqm: number;
  share_pct: number;
};

export type AspectDirection = "N" | "NE" | "E" | "SE" | "S" | "SW" | "W" | "NW";

export type TerrainAspectResult = {
  /** flat — teren płaski (kierunek null, nie 0°); dispersed — brak dominanty. */
  status: "defined" | "dispersed" | "flat";
  /** Azymut kierunku spadku (0° = północ, zgodnie z zegarem). */
  mean_azimuth_deg: number | null;
  resultant_length: number | null;
  dominant_direction: AspectDirection | null;
  sector_shares_pct: Record<string, number>;
  non_flat_share_pct: number;
  flat_threshold_pct: number;
};

export type TerrainProfileSample = {
  distance_m: number;
  /** Easting EPSG:2180. */
  x: number;
  /** Northing EPSG:2180. */
  y: number;
  /** Wysokość z interpolacji dwuliniowej; null dla NoData, nigdy 0. */
  height_m: number | null;
  inside_parcel: boolean;
};

export type TerrainProfileResult = {
  method: string;
  crs: "EPSG:2180";
  start: [number, number];
  end: [number, number];
  length_m: number;
  step_m: number;
  interpolation: "bilinear";
  samples: TerrainProfileSample[];
  /** Linia profilu w WGS84 jako GeoJSON Feature (prezentacja). */
  line_geojson: Record<string, unknown> | null;
};

export type TerrainRasterMetadata = {
  coverage_id: string;
  crs: "EPSG:2180";
  resolution_m: number;
  width_px: number;
  height_px: number;
  bbox: [number, number, number, number];
  buffer_m: number;
  size_bytes: number;
  nodata_value: number | null;
  nodata_policy: string;
  vertical_datum: string | null;
  gdal_version: string | null;
};

/** Godziny bezpośredniego Słońca na dobę w jednej z czterech dat charakterystycznych (#321). */
export type TerrainSunlightDay = {
  label: string;
  month: number;
  day: number;
  day_length_h: number;
  mean_sun_hours: number | null;
  min_sun_hours: number | null;
  max_sun_hours: number | null;
  polar: string | null;
};

/** Sezonowe nasłonecznienie z NMT (#321, ADR-074): model z założeniami, nie dokumentacja WT; null godzin ≠ 0 h. */
export type TerrainSunlightResult = {
  model_version: string;
  status: TerrainStatus;
  reason_code: string | null;
  latitude_deg: number | null;
  sample_count: number | null;
  eligible_pixel_count: number | null;
  time_step_minutes: number;
  horizon_sector_deg: number;
  search_distance_m: number;
  days: TerrainSunlightDay[];
  assumptions: string[];
  relation_note: string;
};

export type TerrainEarthworksScenario = {
  scenario_id: "level_at_mean_height" | "best_fit_plane";
  label: string;
  reference_height_m: number | null;
  plane_slope_pct: number | null;
  plane_downslope_azimuth_deg: number | null;
  cut_m3: number;
  fill_m3: number;
  net_m3: number;
  max_cut_depth_m: number;
  max_fill_height_m: number;
};

/** Objętość robót ziemnych z NMT (#321, ADR-074): wykop i nasyp dla wyrównania do poziomu i płaszczyzny; null ≠ 0 m³. */
export type TerrainEarthworksResult = {
  model_version: string;
  status: TerrainStatus;
  reason_code: string | null;
  method: string;
  pixel_count: number | null;
  analysed_area_m2: number | null;
  valid_area_share_pct: number | null;
  scenarios: TerrainEarthworksScenario[];
  assumptions: string[];
};

/** Pochodne rastra NMT (BK-302): spadek, klasy, ekspozycja i profil. */
export type TerrainReliefResult = {
  schema_version: string;
  algorithm_version: string;
  slope_classes_version: string;
  status: TerrainStatus;
  reason_code: string | null;
  /** Rozdzielczość danych źródłowych, m. */
  resolution_m: number | null;
  parcel_pixel_count: number | null;
  valid_pixel_count: number | null;
  nodata_pixel_count: number | null;
  valid_area_share_pct: number | null;
  min_height_m: number | null;
  max_height_m: number | null;
  mean_height_m: number | null;
  slope: TerrainSlopeStatistics | null;
  slope_classes: TerrainSlopeClass[];
  aspect: TerrainAspectResult | null;
  profile: TerrainProfileResult | null;
  /** #321; brak pola/null — odpowiedź sprzed #321. */
  sunlight?: TerrainSunlightResult | null;
  earthworks?: TerrainEarthworksResult | null;
  raster: TerrainRasterMetadata | null;
  source: SourceMetadata | null;
  warnings: string[];
};

/** Rzeźba terenu działki (BK-301): Hmin, Hmax, deniwelacja i jakość pomiaru. */
export type TerrainResult = {
  schema_version: string;
  status: TerrainStatus;
  reason_code: string | null;
  /** m n.p.m.; może być ujemna. null, gdy nie zmierzono. */
  min_height_m: number | null;
  max_height_m: number | null;
  /** Hmax − Hmin w metrach; 0 oznacza zmierzony płaski teren. */
  height_difference_m: number | null;
  /** Siatka próbkowania usługi NMT, m. */
  grid_size_m: number | null;
  sampled_points: number | null;
  /** Provenance zapytania — także dla braku pokrycia i niedostępności. */
  source: SourceMetadata | null;
  warnings: string[];
  relief: TerrainReliefResult | null;
  elevation_method?: "wcs_raster" | "polygon_service" | null;
  elevation_note?: string | null;
  crosscheck?: { min_height_m: number; max_height_m: number; grid_size_m: number | null;
    source: SourceMetadata; max_difference_m: number; threshold_m: number; warning_code: "NMT_CROSSCHECK_DIFF" | null } | null;
};

/** Statusy sekcji z lokalnego wydania BDOT10k (droga, zabudowa sąsiednia) — rozłączne; `no_coverage` ≠ brak obiektów. */
export type BdotContextStatus = "available" | "no_match" | "no_coverage" | "unavailable" | "unknown";

/** Wydanie danych (paczka powiatowa) przypięte do wyniku. */
export type BdotReleaseInfo = {
  data_release_id: number;
  version_label: string;
  teryt_powiat: string;
  /** Najnowsza wersja obiektu w paczce — data, na którą dane są aktualne (nie data pobrania). */
  data_as_of: string | null;
  package_sha256: string | null;
  imported_at: string | null;
};

export type RoadRelation = "intersects" | "touches" | "disjoint";

/** Najbliższa oś jezdni: fakty geometryczne i opis ze źródła, bez oceny prawnej. */
export type RoadNearestResult = {
  road_id: string;
  distance_m: number;
  relation: RoadRelation;
  geometry_kind: "carriageway_axis";
  /** Kategoria zarządzania ze źródła (np. gminna, wewnętrzna). */
  category: string | null;
  road_class: string | null;
  road_number: string | null;
  street_name: string | null;
  surface_material: string | null;
  surface_width_m: number | null;
  position: string | null;
  feature_version: string | null;
  road_geojson: Record<string, unknown> | null;
  link_geojson: Record<string, unknown> | null;
};

/** Kontekst drogowy działki (Task 23.2). Bliskość geometryczna nie jest potwierdzeniem prawnego dostępu do drogi. */
export type RoadContextResult = {
  schema_version: string;
  status: BdotContextStatus;
  reason_code: string | null;
  distance_reference: string;
  nearest: RoadNearestResult | null;
  search_radius_m: number | null;
  searched_radii_m: number[];
  max_search_radius_m: number | null;
  candidate_limit: number | null;
  search_area_within_coverage: boolean | null;
  intersecting_road_count: number | null;
  touching_road_count: number | null;
  release: BdotReleaseInfo | null;
  /** Wszystkie użyte wydania (więcej niż jedno przy granicy powiatów); brak w starszych zapisach. */
  releases?: BdotReleaseInfo[];
  /** Obowiązkowa uwaga interpretacyjna — ta sama w API, UI, PDF i pakiecie audytowym. */
  interpretation_note: string;
  source: SourceMetadata | null;
  warnings: string[];
};

export type BuildingRelation = "on_parcel" | "straddling" | "adjacent" | "neighbour";

export type BuildingBufferResult = {
  radius_m: number;
  ring_area_sqm: number;
  count: number;
  straddling_parcel_count: number;
  footprint_area_in_ring_sqm: number;
  union_area_in_ring_sqm: number;
  built_share_pct: number;
  /** null, gdy w pierścieniu nie ma budynków (null ≠ 0). */
  min_distance_m: number | null;
  footprint_min_sqm: number | null;
  footprint_median_sqm: number | null;
  footprint_max_sqm: number | null;
};

export type ParcelBuildingsResult = {
  count: number;
  union_area_in_parcel_sqm: number;
  coverage_pct: number;
};

export type NeighbourBuildingItem = {
  building_id: string;
  distance_m: number;
  relation: BuildingRelation;
  overlap_with_parcel_sqm: number;
  footprint_sqm: number;
  general_function: string | null;
  detailed_function: string | null;
  predominant_function: string | null;
  floors: number | null;
  geometry_source: string | null;
  feature_version: string | null;
  geometry_geojson: Record<string, unknown> | null;
};

/** Kontekst istniejącej zabudowy w otoczeniu działki (Task 23.3) — nie „możliwość zabudowy”. */
export type NeighbourBuildingsResult = {
  neighbour_parcel_indicators_status?: "unknown";
  neighbour_parcel_indicators_reason?: string;
  schema_version: string;
  status: BdotContextStatus;
  reason_code: string | null;
  ring_definition: string;
  distance_reference: string;
  buffers_m: number[];
  parcel_area_sqm: number | null;
  on_parcel: ParcelBuildingsResult | null;
  buffers: BuildingBufferResult[];
  buildings: NeighbourBuildingItem[];
  buildings_truncated: boolean;
  listed_radius_m: number | null;
  candidates_considered: number | null;
  search_area_within_coverage: boolean | null;
  release: BdotReleaseInfo | null;
  /** Wszystkie użyte wydania (więcej niż jedno przy granicy powiatów); brak w starszych zapisach. */
  releases?: BdotReleaseInfo[];
  interpretation_note: string;
  source: SourceMetadata | null;
  warnings: string[];
};

export type PowerLineVoltageClass = "medium" | "high" | "extra_high" | "unknown";
export type PowerLineRelation = "intersects" | "touches" | "disjoint";

/** Linia energetyczna z BDOT10k (#391): fakty geometryczne i klasa napięcia; bez oceny stref ochronnych. */
export type PowerLineItem = {
  line_id: string;
  distance_m: number;
  relation: PowerLineRelation;
  voltage_class: PowerLineVoltageClass;
  kind: string;
  existence_category: string | null;
  length_in_radius_m: number | null;
  /** Orientacyjna półszerokość pasa od osi; null — klasa nieznana (null ≠ 0). */
  indicative_strip_half_width_m: number | null;
  within_indicative_strip: boolean | null;
  feature_version: string | null;
  geometry_geojson: Record<string, unknown> | null;
};

export type PowerLinesSummary = {
  count: number;
  medium_count: number;
  high_count: number;
  extra_high_count: number;
  unknown_class_count: number;
  intersecting_count: number;
  within_indicative_strip_count: number;
  /** null, gdy w promieniu nie znaleziono linii (null ≠ 0 m). */
  nearest_distance_m: number | null;
};

/**
 * Najbliższa podstacja elektroenergetyczna z BDOT10k (#313): dane topograficzne, odległość zaokrąglona do 10 m z tolerancją ±10 m,
 * bez powierzchni i udziałów. null ≠ 0: brak ustalonej podstacji to `distance_m: null`.
 */
export type NearestSubstation = {
  releases?: BdotReleaseInfo[];
  status: BdotContextStatus;
  reason_code: string | null;
  distance_reference: string;
  radius_m: number | null;
  distance_m: number | null;
  tolerance_m: number;
  geometry_kind: "area" | "point" | null;
  feature_id: string | null;
  search_area_within_coverage: boolean | null;
  interpretation_note: string;
  warnings: string[];
};

/** Linie energetyczne w otoczeniu działki (#391). Brak linii w promieniu nie dowodzi ich braku. */
export type PowerLinesResult = {
  schema_version: string;
  status: BdotContextStatus;
  reason_code: string | null;
  distance_reference: string;
  radius_m: number | null;
  candidate_limit: number | null;
  summary: PowerLinesSummary | null;
  lines: PowerLineItem[];
  lines_truncated: boolean;
  search_area_within_coverage: boolean | null;
  release: BdotReleaseInfo | null;
  /** Wszystkie użyte wydania (więcej niż jedno przy granicy powiatów); brak w starszych zapisach. */
  releases?: BdotReleaseInfo[];
  /** Najbliższa podstacja (#313); brak pola — zapis sprzed #313. */
  nearest_substation?: NearestSubstation | null;
  interpretation_note: string;
  strip_disclaimer: string;
  source: SourceMetadata | null;
  warnings: string[];
};

export type LandslideActivityClass = "continuous" | "periodic" | "inactive";
export type LandslideKind = "activity_zone" | "threatened_area";
/** Pasmo tolerancji ±10 m (SOPO10k, skala 1:10 000): bez pola i udziału przecięcia, bo SOPO nie łączymy z precyzją EGiB. */
export type LandslideRelation = "within_or_near" | "outside";

/** Strefa aktywności osuwiska albo teren zagrożony z SOPO10k (#315): fakty geometryczne, bez oceny stateczności. */
export type LandslideItem = {
  item_id: string;
  kind: LandslideKind;
  activity_class: LandslideActivityClass | null;
  landslide_id: string | null;
  /** Odległość zaokrąglona do 10 m, tylko poza pasem tolerancji ±10 m; null w pasie (null ≠ 0 m). */
  distance_m: number | null;
  relation: LandslideRelation;
  geometry_geojson: Record<string, unknown> | null;
};

export type LandslidesSummary = {
  count: number;
  activity_zone_count: number;
  continuous_count: number;
  periodic_count: number;
  inactive_count: number;
  threatened_area_count: number;
  /** Strefy obejmujące działkę lub leżące w pasie tolerancji ±10 m. */
  within_or_near_count: number;
  /** Zaokrąglone do 10 m; null, gdy brak stref albo najbliższa jest w pasie tolerancji (null ≠ 0 m). */
  nearest_distance_m: number | null;
  nearest_active_distance_m: number | null;
  nearest_threatened_distance_m: number | null;
};

export type LandslideCommune = {
  teryt: string;
  name: string | null;
  county: string | null;
  voivodeship: string | null;
  completion_year: number | null;
  field_currency: string | null;
};

/** Osuwiska i ruchy masowe (#315). Brak stref w promieniu nie dowodzi braku osuwiska. */
export type LandslidesResult = {
  schema_version: string;
  status: BdotContextStatus;
  reason_code: string | null;
  distance_reference: string;
  radius_m: number | null;
  candidate_limit: number | null;
  summary: LandslidesSummary | null;
  items: LandslideItem[];
  items_truncated: boolean;
  parcel_in_register: boolean | null;
  search_area_within_coverage: boolean | null;
  communes: LandslideCommune[];
  interpretation_note: string;
  source: SourceMetadata | null;
  warnings: string[];
};

export type HeritageRegister = "monuments_of_history" | "world_heritage" | "immovable_register" | "archaeological_register";
export type HeritageRelation = "intersects" | "touches" | "disjoint" | "point_probe";

/** Obiekt rejestru NID (#314): fakty ze źródła; rejestry z usługi WMS nie mają geometrii ani odległości (null ≠ 0). */
export type HeritageObject = {
  register_id: HeritageRegister;
  feature_id: string;
  name: string | null;
  protection_class: string | null;
  record_kind: string | null;
  legal_foundation_date: string | null;
  legal_foundation_document: string | null;
  percentage_under_designation: number | null;
  relation: HeritageRelation;
  distance_m: number | null;
  overlap_share: number | null;
  method: "wfs_geometry" | "wms_point_probe";
  geometry_geojson: Record<string, unknown> | null;
};

export type HeritageRegisterCheck = {
  register_id: HeritageRegister;
  method: "wfs_geometry" | "wms_point_probe";
  status: "checked" | "unavailable";
  reason_code: string | null;
  objects_in_source: number | null;
  points_probed: number | null;
};

export type HeritageSummary = {
  count: number;
  in_contact_count: number;
  monuments_of_history_count: number;
  world_heritage_count: number;
  immovable_register_count: number;
  archaeological_register_count: number;
  nearest_distance_m: number | null;
};

/** Zabytki i ochrona archeologiczna z rejestrów NID (#314). Brak wyniku nie dowodzi braku ochrony. */
export type HeritageResult = {
  schema_version: string;
  status: BdotContextStatus;
  reason_code: string | null;
  distance_reference: string;
  radius_m: number | null;
  summary: HeritageSummary | null;
  objects: HeritageObject[];
  objects_truncated: boolean;
  registers: HeritageRegisterCheck[];
  interpretation_note: string;
  probe_note: string;
  source: SourceMetadata | null;
  probe_source: SourceMetadata | null;
  warnings: string[];
};

export type GeologyObjectKind = "hydro_object" | "borehole";

/** Wydzielenie warunków budowlanych z mapy geologiczno-inżynierskiej 1:300 000 (#320); opis ze źródła, bez klasyfikacji własnej. */
export type GeologyConditionItem = {
  item_id: string;
  series: string | null;
  area_description: string | null;
  conditions: string | null;
  study: string | null;
  scale: string | null;
  sheet_number: string | null;
  sheet_name: string | null;
  year: number | null;
  overlap_area_sqm: number;
  overlap_pct: number;
  geometry_geojson: Record<string, unknown> | null;
};

export type GeologyConditionsBlock = {
  status: "available" | "no_coverage" | "unavailable";
  reason_code: string | null;
  scale: string;
  /** null, gdy warunków nie sprawdzono (null ≠ 0%). */
  covered_pct: number | null;
  items: GeologyConditionItem[];
};

/** Obiekt hydrogeologiczny (CBDH) albo otwór wiertniczy (CBDG); głębokość dotyczy obiektu, nie zwierciadła wody. */
export type GeologyObjectItem = {
  item_id: string;
  kind: GeologyObjectKind;
  name: string | null;
  depth_m: number | null;
  elevation_m: number | null;
  purpose: string | null;
  object_type: string | null;
  stratigraphy: string | null;
  year: string | null;
  location_basis: string | null;
  location_verification: string | null;
  liquidated: boolean | null;
  distance_m: number;
  geometry_geojson: Record<string, unknown> | null;
};

export type GeologyObjectsSummary = {
  hydro_count: number;
  borehole_count: number;
  nearest_hydro_distance_m: number | null;
  nearest_borehole_distance_m: number | null;
  deepest_m: number | null;
  liquidated_count: number;
};

export type GeologyObjectsBlock = {
  status: "available" | "no_match" | "unavailable";
  reason_code: string | null;
  summary: GeologyObjectsSummary | null;
  items: GeologyObjectItem[];
  items_truncated: boolean;
};

/** Geologia i wody podziemne z PIG-PIB (#320). Brak poligonu mapy to brak pokrycia, a brak obiektów nie dowodzi braku wody. */
export type GeologyResult = {
  schema_version: string;
  status: BdotContextStatus;
  reason_code: string | null;
  distance_reference: string;
  radius_m: number | null;
  candidate_limit: number | null;
  conditions: GeologyConditionsBlock | null;
  objects: GeologyObjectsBlock | null;
  /** Klucze zagadnień poza zakresem sekcji (etykiety: kategoria `geology_not_covered`). */
  not_covered: string[];
  interpretation_note: string;
  source: SourceMetadata | null;
  warnings: string[];
};

/** Kontur glebowy z Mapy glebowo-rolniczej GUGiK (#321); kody podane jak w źródle, bez interpretacji, bez pola/udziału/odległości. */
export type SoilContourItem = {
  item_id: string;
  complex_code: string | null;
  type_subtype: string | null;
  substrate: string[];
  skeleton: string[];
  organic_soil: string[];
  source_study: string | null;
  /** Stan opracowania wg źródła (tekst jak w usłudze); null — brak. */
  currency_date: string | null;
  version_date: string | null;
  flooded_area: boolean | null;
  remarks: string | null;
  points_hit: number;
};

/** Gleby z Mapy glebowo-rolniczej GUGiK (#321): kontury pod punktami próbkowania działki. Brak konturu nie dowodzi braku gleb. */
export type SoilsResult = {
  schema_version: string;
  status: BdotContextStatus;
  reason_code: string | null;
  points_total: number | null;
  points_checked: number | null;
  probe_method: "wms_point_probe";
  contours: SoilContourItem[];
  /** Klucze zagadnień poza zakresem sekcji (etykiety: kategoria `soils_not_covered`). */
  not_covered: string[];
  interpretation_note: string;
  source: SourceMetadata | null;
  warnings: string[];
};

export type SpecialZoneRelation = "within_or_near" | "outside";
export type SpecialZoneThresholdState = "within" | "threshold_band" | "beyond";
export type CpkZoneKind = "pre_emption" | "investment_ban" | "survey_right" | "reservation_plan";

type SpecialZonesBlockBase = {
  status: BdotContextStatus;
  reason_code: string | null;
  source: SourceMetadata | null;
  warnings: string[];
};

export type CpkItem = {
  item_id: string;
  kind: CpkZoneKind;
  layer: string;
  title: string | null;
  legal_basis: string | null;
  annex: string | null;
  relation: SpecialZoneRelation;
  /** Poza pasem tolerancji: odległość zaokrąglona do 10 m (nigdy 0); w pasie null. */
  distance_m: number | null;
  geometry_geojson: Record<string, unknown> | null;
};

export type CpkBlock = SpecialZonesBlockBase & {
  radius_m: number | null;
  layers_failed: string[];
  summary: {
    count: number;
    counts_by_kind: Record<string, number>;
    within_or_near_count: number;
    nearest_distance_m: number | null;
    pre_emption_within_or_near: boolean;
  } | null;
  items: CpkItem[];
  items_truncated: boolean;
};

export type CemeteryItem = {
  item_id: string;
  kind: string;
  relation: SpecialZoneRelation;
  distance_m: number | null;
  near_state: SpecialZoneThresholdState;
  presence_state: SpecialZoneThresholdState;
  geometry_geojson: Record<string, unknown> | null;
};

export type CemeteriesBlock = SpecialZonesBlockBase & {
  releases?: BdotReleaseInfo[];
  radius_m: number | null;
  search_area_within_coverage: boolean | null;
  summary: {
    count: number;
    within_or_near_count: number;
    nearest_distance_m: number | null;
    near_state: SpecialZoneThresholdState | null;
    presence_state: SpecialZoneThresholdState | null;
  } | null;
  items: CemeteryItem[];
  items_truncated: boolean;
};

export type SpaItem = {
  kind: "spa" | "spa_protection_area";
  name: string;
  commune_name: string | null;
  county: string | null;
  voivodeship: string | null;
  legal_basis: string | null;
  zone_a_ha: number | null;
  zone_b_ha: number | null;
  zone_c_ha: number | null;
  total_ha: number | null;
};

export type SpaBlock = SpecialZonesBlockBase & {
  commune_teryt6: string | null;
  register_version: string | null;
  zones_located: false;
  items: SpaItem[];
};

export type ClosedAreasBlock = SpecialZonesBlockBase;

/** Strefy ochronne i ograniczenia specjalne (#322): CPK, cmentarze, uzdrowiska, tereny zamknięte; brak wpisu nie dowodzi braku ograniczenia. */
export type SpecialZonesResult = {
  schema_version: string;
  status: BdotContextStatus;
  reason_code: string | null;
  distance_reference: string;
  positional_tolerance_m: number;
  distance_rounding_m: number;
  cpk: CpkBlock | null;
  cemeteries: CemeteriesBlock | null;
  spa: SpaBlock | null;
  closed_areas: ClosedAreasBlock | null;
  /** Klucze zagadnień poza zakresem sekcji (etykiety: kategoria `special_zones_not_covered`). */
  not_covered: string[];
  interpretation_note: string;
  warnings: string[];
};

export type NuisancesBlockBase = {
  status: BdotContextStatus;
  reason_code: string | null;
  source: SourceMetadata | null;
  warnings: string[];
};

export type NuisancesNoiseBlock = NuisancesBlockBase & {
  strongest_lden_class: string | null;
  strongest_lnight_class: string | null;
  entries_count: number | null;
  map_year: number | null;
};

export type NuisancesAirBlock = NuisancesBlockBase & {
  nearest_station: string | null;
  nearest_station_distance_km: number | null;
  index_category: string | null;
  stations_in_radius: number | null;
  annual_model_available: false;
};

export type AsbestosKind = "parcel_location" | "building";

export type AsbestosItem = {
  item_id: string;
  kind: AsbestosKind;
  layer: string;
  parcel_id: string | null;
  urgency_degree: number | null;
  urgency_label: string | null;
  planned_removal_year: number | null;
  removal_year: number | null;
  relation: "on_parcel" | "nearby";
  /** Poza działką: odległość od obrysu zaokrąglona do 1 m (nigdy 0); na działce null. */
  distance_m: number | null;
  overlap_sqm: number | null;
  geometry_geojson: Record<string, unknown> | null;
};

export type AsbestosBlock = NuisancesBlockBase & {
  radius_m: number | null;
  commune_teryt6: string | null;
  commune_records: number | null;
  layers_failed: string[];
  summary: {
    count: number;
    counts_by_kind: Record<string, number>;
    on_parcel_count: number;
    nearest_distance_m: number | null;
    most_urgent_degree: number | null;
  } | null;
  items: AsbestosItem[];
  items_truncated: boolean;
};

/** Zagrożenia i uciążliwości (#319): hałas i powietrze (z dodatkowych uwarunkowań), azbest (Baza Azbestowa) i trzy podsekcje contract_required. */
export type NuisancesResult = {
  schema_version: string;
  status: BdotContextStatus;
  reason_code: string | null;
  distance_reference: string;
  distance_rounding_m: number;
  noise: NuisancesNoiseBlock | null;
  air_quality: NuisancesAirBlock | null;
  asbestos: AsbestosBlock | null;
  nuisance_objects: NuisancesBlockBase | null;
  subsidence: NuisancesBlockBase | null;
  water_stagnation: NuisancesBlockBase | null;
  /** Klucze zagadnień poza zakresem sekcji (etykiety: kategoria `nuisances_not_covered`). */
  not_covered: string[];
  interpretation_note: string;
  warnings: string[];
};

/** Status sekcji według kontraktu źródła (BK-504) — niezależny od świeżości. */
export type SectionQualityStatus =
  | "available"
  | "partial"
  | "no_coverage"
  | "unavailable"
  | "error"
  | "unknown"
  | "out_of_scope"
  | "awaiting_input";

export type FreshnessState = "fresh" | "stale" | "unknown";
export type FreshnessBasis = "source_declared_interval" | "project_decision";

export type SectionQualityKey =
  | "parcel"
  | "mpzp"
  | "pog"
  | "pog_overlays"
  | "flood"
  | "nature"
  | "terrain"
  | "utilities"
  | "transport"
  | "buildings"
  | "land_cover"
  | "egib"
  | "landslides"
  | "geology"
  | "soils"
  | "special_zones_cpk"
  | "special_zones_cemeteries"
  | "special_zones_spa"
  | "nuisances_asbestos"
  | "mpzp_pog_relation";

export type FreshnessAssessment = {
  date_basis?: "fetched_at" | "data_as_of";
  state: FreshnessState;
  reason_code: string | null;
  /** Punkt odniesienia oceny: chwila analizy (ocena historyczna). */
  reference_at: string;
  age_seconds: number | null;
  max_age_days: number | null;
  basis: FreshnessBasis | null;
};

export type SectionQuality = {
  data_as_of?: string | null;
  data_as_of_basis?: string | null;
  data_as_of_reason?: string | null;
  data_as_of_status?: "known" | "unknown";
  section: SectionQualityKey;
  report_section: string;
  status: SectionQualityStatus;
  source_id: string | null;
  source_name: string | null;
  /** Czas pobrania danych — nie data wejścia aktu w życie. */
  fetched_at: string | null;
  data_release_id: number | null;
  source_version: string | null;
  manual_review_required: boolean;
  freshness: FreshnessAssessment;
  policy_version: string;
  reason_codes: string[];
};

export type QualityLegendItem = { id: string; label: string; description: string };
export type QualityLegendReason = { code: string; label: string };
export type SectionQualityLegend = {
  statuses: QualityLegendItem[];
  freshness: QualityLegendItem[];
  reasons: QualityLegendReason[];
};

/** Trwała macierz kompletności i świeżości sekcji zapisana z analizą (BK-504). */
export type SectionQualityMatrix = {
  schema_version: string;
  policy_version: string;
  reference_at: string;
  /** stored — ocena z chwili analizy; reconstructed — zapis sprzed BK-504 oceniony przy odczycie. */
  origin: "stored" | "reconstructed";
  sections: SectionQuality[];
  matrix_sha256: string;
  legend: SectionQualityLegend;
};

/** Status źródła discovery MPZP (AU-004); statusy są rozłączne. */
export type MpzpDiscoveryStatus = "available" | "no_match" | "no_coverage" | "unavailable" | "unknown";

/** Zmiana planu wymieniona przy akcie w KIMPZP — nigdy osobny akt. */
export type MpzpDiscoveryAmendment = {
  kind: "text_change" | "change" | "note";
  resolution_number: string | null;
  name: string | null;
  adopted_on: string | null;
  valid_from: string | null;
  document_url: string | null;
  bip_url: string | null;
  raw_text: string | null;
  document_url_verified: boolean;
  bip_url_verified: boolean;
};

export type MpzpDiscoveryLinkField = "text_url" | "legend_url" | "drawing_url" | "bip_url" | "www_url";

/** Akt MPZP obecny w punkcie działki według KIMPZP (discovery, nie przecięcie wektorowe). */
export type MpzpDiscoveryAct = {
  resolution_number: string | null;
  resolution_date: string | null;
  name: string | null;
  valid_from: string | null;
  repealed_on: string | null;
  legal_status: "binding" | "not_binding" | "unknown";
  text_url: string | null;
  legend_url: string | null;
  drawing_url: string | null;
  bip_url: string | null;
  www_url: string | null;
  journal: string | null;
  informatization: "vector" | "raster" | "unknown";
  zone_symbols: string[];
  amendments: MpzpDiscoveryAmendment[];
  source_format: string;
  /** Linki zweryfikowane przez backend jako HTTPS — tylko one są klikalne. */
  verified_links: MpzpDiscoveryLinkField[];
};

export type MpzpDiscoverySection = {
  schema_version: string;
  status: MpzpDiscoveryStatus;
  reason_codes: string[];
  acts: MpzpDiscoveryAct[];
  /** Numer uchwały użytej dalej; null przy kilku aktach albo braku aktu. */
  selected_act: string | null;
  multiple_acts_at_point: boolean;
  multiple_acts_on_parcel: boolean;
  candidate_zone_symbols: string[];
  sampled_points: number;
  failed_points: number;
  is_discovery_only: boolean;
  source: SourceMetadata | null;
};

/** Rozłączne stany ustalenia MPZP (AU-103). */
export type MpzpStatusValue =
  | "available"
  | "ambiguous"
  | "no_match"
  | "no_coverage"
  | "unavailable"
  | "unknown";

/** Stan pojedynczego kanału (KIMPZP albo Rejestr Urbanistyczny). */
export type MpzpChannelStatusValue = "available" | "no_match" | "no_coverage" | "unavailable" | "unknown";

export type MpzpActChannel = "kimpzp" | "mpzp_ru";
/** Kanał symboli stref: KIMPZP albo otwarta usługa planów miasta (ADR-076). */
export type MpzpSymbolChannel = "kimpzp" | "municipal_wfs";

export type MpzpActLegalStatus = "binding" | "not_binding" | "not_yet_binding" | "unknown";

export type MpzpActPrecedence = "applies" | "complementary" | "superseded" | "unresolved" | "not_in_force";

/** Zmiana planu przy akcie (dokument zmieniający) — nigdy osobny akt. */
export type MpzpActAmendment = {
  resolution_number: string | null;
  effective_from: string | null;
  document_url: string | null;
  name: string | null;
  source: MpzpActChannel;
  document_url_verified: boolean;
};

export type MpzpActLinkField = "document_url" | "legend_url" | "drawing_url";

export type MpzpGeneralProvisionKind = "parking" | "retail_sales_area" | "boundary_distance";

export type MpzpParkingFor = "car" | "bicycle" | "parking_card" | "not_stated";

/** Przepis ogólny planu (parser 3.17): dla całego planu, nieprzypisany do żadnej strefy. */
export type MpzpGeneralProvision = {
  kind: MpzpGeneralProvisionKind;
  /** Czego dotyczy norma parkingowa (parser 3.18); `null` — inny rodzaj zapisu, brak pola — analiza sprzed 3.18. */
  parking_for?: MpzpParkingFor | null;
  /** Udział (`unit` = `%`) albo proporcja miejsc: czego częścią jest wartość (parser 3.19). */
  share_of?: string | null;
  /** Warianty „lub” tego samego przepisu mają wspólny numer i się nie sumują (parser 3.19). */
  alternative_group?: number | null;
  value: number;
  upper_value: number | null;
  bound: "min" | "max" | "range" | "unspecified";
  unit: string;
  applies_to: string | null;
  basis: string | null;
  context: string[];
  quote: string;
  section_ref: string | null;
  page_number: number | null;
  char_start: number | null;
  char_end: number | null;
  document_sha256: string | null;
  document_version_id: number | null;
  legal_unit_id: number | null;
  extraction_method: string | null;
  parser_version: string | null;
  manual_review_required: boolean;
};

export type MpzpActGeneralProvisions = {
  act_identifier: string | null;
  act_version: string | null;
  resolution_number: string | null;
  document_url: string | null;
  document_url_verified: boolean;
  provisions: MpzpGeneralProvision[];
};

/** Akt MPZP przecinający działkę (AU-101). To granica i dokument, nie strefa przeznaczenia. */
export type MpzpActResult = {
  act_identifier: string | null;
  title: string | null;
  /** null dla projektu znanego tylko z uchwały o przystąpieniu — jej numer nie jest numerem planu. */
  resolution_number: string | null;
  resolution_number_basis: "document_number" | "document_title" | "identifier" | "kimpzp" | null;
  resolution_date: string | null;
  effective_from: string | null;
  effective_to: string | null;
  legal_status: MpzpActLegalStatus;
  raw_status: string | null;
  document_url: string | null;
  document_kind: "adopting" | "commencement" | "other" | null;
  /** Kanał, który dał adres tekstu (MP-05): RU (dokument uchwalający) albo KIMPZP, gdy RU nie ma aktu ani łącza. */
  document_channel?: MpzpActChannel | null;
  legend_url: string | null;
  drawing_url: string | null;
  journal: string | null;
  amendments: MpzpActAmendment[];
  /** Pole części działki objętej aktem [m², EPSG:2180]; null = akt bez granicy w źródle (to nie jest 0). */
  intersection_area_sqm: number | null;
  /** Udział działki objęty aktem [%]; null = akt bez granicy w źródle (to nie jest 0). */
  intersection_pct: number | null;
  intersection_geojson: Record<string, unknown> | null;
  boundary_geojson: Record<string, unknown> | null;
  sources: MpzpActChannel[];
  precedence: MpzpActPrecedence;
  manual_review_required: boolean;
  reason_codes: string[];
  /** Nazwy pól linków zweryfikowanych jako HTTPS — tylko one są klikalne. */
  verified_links: MpzpActLinkField[];
};

export type MpzpRejectedActReason = "no_overlap" | "boundary_touch_only" | "below_min_area" | "geometry_unusable";

/** Akt zwrócony przez RU dla prostokąta działki, ale nieprzecinający jej. */
export type MpzpRejectedAct = {
  act_identifier: string;
  title: string | null;
  resolution_number: string | null;
  legal_status: MpzpActLegalStatus;
  raw_status: string | null;
  reason: MpzpRejectedActReason;
  distance_m: number | null;
  area_sqm: number;
  channel: MpzpActChannel;
};

export type MpzpChannelStatus = {
  channel: MpzpActChannel;
  label: string;
  status: MpzpChannelStatusValue;
  status_label: string;
  reason_codes: string[];
  acts_found: number;
  source: SourceMetadata | null;
};

export type MpzpChainStep = {
  role: "plan" | "amendment" | "repeal";
  resolution_number: string | null;
  name: string | null;
  document_url: string | null;
  effective_from: string | null;
  /** Stan na dzień analizy; dla planu `ended` oznacza utratę mocy. */
  state: "in_force" | "not_yet_in_force" | "ended" | "date_unknown";
  channel: MpzpActChannel | null;
};

export type MpzpChainAct = {
  label: string;
  resolution_number: string | null;
  act_identifier: string | null;
  legal_status: MpzpActLegalStatus;
  precedence: MpzpActPrecedence;
  effective_from: string | null;
  effective_to: string | null;
  sources: MpzpActChannel[];
  text_document_url: string | null;
  text_channel: MpzpActChannel | null;
  steps: MpzpChainStep[];
  reason_codes: string[];
  /** Akt, którego tekst jest właściwy na dzień analizy. */
  is_text_act: boolean;
};

/** Wybór dokumentu (MP-05, ADR-036): łańcuch aktów, kanały adresu i symbolu oraz jawny powód zatrzymania toru. */
export type MpzpDocumentSelection = {
  chain_rule_version: string;
  as_of: string;
  outcome: "ready" | "document_without_symbol" | "no_document" | "chain_unresolved" | "complementary_parts" | "no_act";
  /** Kod zatrzymania toru dokumentu; null = dokument i symbol są. */
  reason_code: string | null;
  reason_codes: string[];
  message: string | null;
  chain_outcome: "single" | "resolved_by_repeal" | "complementary_parts" | "unresolved" | "none";
  text_act: string | null;
  document_url: string | null;
  document_channel: MpzpActChannel | null;
  zone_symbols: string[];
  zone_symbols_channel: MpzpSymbolChannel | null;
  chain: MpzpChainAct[];
  /** Tekst wybrano z aktu dominującego (ADR-036): parametry nie dotyczą całej działki. Brak w starszych zapisach. */
  dominant_act?: MpzpDominantAct | null;
};

export type MpzpDominantAct = {
  rule_version: string;
  threshold_pct: number;
  act: string;
  share_pct: number;
  remaining_pct: number;
  other_acts: { act: string; share_pct: number }[];
  /** Zastrzeżenie z backendu — to samo w UI, PDF i CSV. */
  message: string;
};

/** Rozłączny stan ustalenia MPZP z kodem powodu i stanem kanałów (AU-103). */
export type MpzpMunicipalSymbol = {
  symbol: string;
  share_pct: number;
  resolution_number: string | null;
  matches_act: boolean;
  boundary_contact: boolean;
  used_for_reading: boolean;
  legend: string | null;
};

/** Symbole stref z usługi planów miasta (ADR-076); teksty wyniku i źródła buduje backend. */
export type MpzpMunicipalSymbols = {
  status:
    | "matched"
    | "plan_mismatch"
    | "plan_id_missing"
    | "act_not_determined"
    | "several_plans"
    | "no_data"
    | "unavailable";
  reason_code: string;
  message: string;
  notice: string;
  act_resolution_number: string | null;
  symbols: MpzpMunicipalSymbol[];
  source: SourceMetadata;
};

export type MpzpStatus = {
  schema_version: string;
  status: MpzpStatusValue;
  reason_code: string;
  reason_codes: string[];
  /** Etykieta i komunikat pochodzą z backendu — te same w UI, PDF i paczce audytowej. */
  label: string;
  message: string;
  channels: MpzpChannelStatus[];
  channel_agreement: "agree" | "mismatch" | "single_channel" | "none";
  precedence_rule_version: string;
  rejected_acts: MpzpRejectedAct[];
  source: SourceMetadata | null;
  /** Brak w zapisach sprzed MP-05 (schemat wyniku < 3.2). */
  document_selection?: MpzpDocumentSelection | null;
  municipal_symbols?: MpzpMunicipalSymbols | null;
};

/** Stan sekcji na pasku kompletności (AU-104): sprawdzona, brak wiarygodnego wyniku albo poza zakresem analizy. */
export type CompletenessState = "checked" | "missing" | "out_of_scope";

export type CompletenessSection = {
  section: SectionQualityKey;
  label: string;
  short_label: string;
  report_section: string;
  state: CompletenessState;
  /** Status z macierzy jakości (kontrakt źródła) — rozłączny od stanu kompletności. */
  quality_status: SectionQualityStatus;
  /** MPZP: `vector_intersection` (lokalny wektor), `document_candidate` (akt + dokument) albo `no_match`. */
  basis: string | null;
  manual_review_required: boolean;
  reason_codes: string[];
};

export type Completeness = {
  schema_version: string;
  rule_version: string;
  checked: number;
  /** Liczba sekcji W ZAKRESIE analizy (bez `out_of_scope`). */
  total: number;
  complete: boolean;
  headline: string;
  notes: string[];
  sections: CompletenessSection[];
  origin: "stored" | "reconstructed";
};

export type AnalyzeResponse = {
  analysis_id: number | null;
  /**
   * Token dostępu do raportu PDF i dokumentu analizy (`v2.<exp>.<kid>.<sig>`, ważny domyślnie 30 dni);
   * przekazuj go nagłówkiem `X-Analysis-Token`. null dla wyniku niezapisanego.
   */
  access_token: string | null;
  status: string;
  analyzed_at: string;
  parcel: ParcelGeometryResponse | null;
  mpzp_zones: MpzpZoneResult[];
  /** Akty wskazane przez KIMPZP i status źródła; brak pola = odpowiedź sprzed AU-004. */
  mpzp_discovery?: MpzpDiscoverySection | null;
  /** Akty MPZP z RU i KIMPZP z udziałem działki; brak pola albo brak `mpzp_status` = odpowiedź sprzed AU-101. */
  mpzp_acts?: MpzpActResult[];
  /** Rozłączny stan ustalenia MPZP; brak pola = odpowiedź sprzed AU-103 (osobny komunikat). */
  mpzp_status?: MpzpStatus | null;
  /** Przepisy ogólne planu per akt; pusta lista nie oznacza, że plan ich nie ma. */
  mpzp_general_provisions?: MpzpActGeneralProvisions[];
  pog: PogResult | null;
  infrastructure: InfrastructureResult[];
  utilities_preview: UtilitiesPreviewResult | null;
  risks: RiskResult[];
  /** Status sekcji flood/nature; brak pola (starsze odpowiedzi) = status unknown. */
  risk_sections?: RiskSectionResult[];
  /** Sekcja NMT; brak pola (starsze odpowiedzi) jest traktowany jak status unknown. */
  terrain?: TerrainResult | null;
  /** Najbliższa droga z BDOT10k; brak pola (starsze odpowiedzi) jest traktowany jak status unknown. */
  land_cover?: LandCoverResult | null;
  /** Nieosobowe dane ewidencyjne (AU-212); brak pola = odpowiedź sprzed AU-212 (status nieustalony). */
  egib?: EgibResult | null;
  market?: MarketResult | null;
  additional_constraints?: AdditionalConstraintsResult | null;
  accessibility?: AccessibilityResult | null;
  permits?: PermitsResult | null;
  /** Skład terenu z kilku działek albo wielokąta (AU-211); null/brak — analiza pojedynczej działki. */
  area_composition?: AreaComposition | null;
  road_context?: RoadContextResult | null;
  /** Zabudowa sąsiednia z BDOT10k; brak pola (starsze odpowiedzi) jest traktowany jak status unknown. */
  neighbour_buildings?: NeighbourBuildingsResult | null;
  /** Linie energetyczne z BDOT10k (#391); brak pola (starsze odpowiedzi) jest traktowany jak status unknown. */
  power_lines?: PowerLinesResult | null;
  /** Osuwiska i ruchy masowe z SOPO10k (#315); brak pola (starsze odpowiedzi) jest traktowany jak status unknown. */
  landslides?: LandslidesResult | null;
  /** Zabytki i ochrona archeologiczna z rejestrów NID (#314); brak pola = zapis sprzed sekcji (status unknown). */
  heritage?: HeritageResult | null;
  /** Geologia i wody podziemne z PIG-PIB (#320); brak pola (starsze odpowiedzi) jest traktowany jak status unknown. */
  geology?: GeologyResult | null;
  /** Gleby z Mapy glebowo-rolniczej GUGiK (#321); brak pola (starsze odpowiedzi) jest traktowany jak status unknown. */
  soils?: SoilsResult | null;
  /** Strefy ochronne i ograniczenia specjalne (#322); brak pola (starsze odpowiedzi) jest traktowany jak status unknown. */
  special_zones?: SpecialZonesResult | null;
  nuisances?: NuisancesResult | null;
  /** Macierz kompletności i świeżości sekcji; brak pola = odpowiedź sprzed BK-504. */
  section_quality?: SectionQualityMatrix | null;
  /** Kompletność analizy (AU-104); brak pola = odpowiedź sprzed AU-104 (UI pokazuje wtedy sam status). */
  completeness?: Completeness | null;
  /** Komunikat nagłówkowy kompletności; ten sam tekst jest w UI i na stronie 1 raportu PDF. */
  headline?: string | null;
  buildable_area_sqm: number | null;
  manual_zone_required: boolean;
  /** Plan, kandydaci i przypięty dokument pokazywane przed podaniem symbolu. */
  manual_zone_context?: ManualZoneContext | null;
  warnings: WarningMessage[];
  sources: SourceMetadata[];
};

export type GeocodeSuggestion = {
  label: string;
  x: number;
  y: number;
  confidence: number;
  teryt: string;
};

export type GeocodeResponse = {
  query: string;
  suggestions: GeocodeSuggestion[];
  total_returned: number;
};

// --- Wyszukiwarka adresów /api/v1/search/addresses (Faza 11.1) ---

export type PointGeoJSON = {
  type: string;
  /** [lon, lat] w WGS84 (EPSG:4326). */
  coordinates: [number, number];
};

export type MatchRange = { start: number; end: number };

export type AddressPartsResponse = {
  country: string | null;
  voivodeship: string | null;
  county: string | null;
  municipality: string | null;
  city: string | null;
  street: string | null;
  house_number: string | null;
};

export type AddressSourceInfo = { source_id: string; attribution: string };

export type AddressSearchResult = {
  id: string;
  label: string;
  match_ranges: MatchRange[];
  point: PointGeoJSON;
  address_parts: AddressPartsResponse;
  result_type: string;
  confidence: number;
  source: AddressSourceInfo;
};

export type AddressSearchResponse = {
  query: string;
  results: AddressSearchResult[];
  total_returned: number;
};

export type AddressIndexStatus = {
  ready: boolean;
  entry_count: number;
  release_id: number | null;
};

// --- Wyszukiwanie: gmina -> obręb -> numer działki i położenie użytkownika (#330, AU-304) ---

export type UnitSearchItem = {
  code: string;
  name: string;
  county_name: string | null;
  voivodeship_name: string | null;
  label: string;
};

export type UnitSearchResponse = { query: string; results: UnitSearchItem[]; total_returned: number };

export type ObrebItem = { code: string; number: string; name: string; label: string };

export type ObrebListResponse = { unit_code: string; obreby: ObrebItem[]; total_returned: number };

export type UnitIndexStatus = {
  ready: boolean;
  imported_at: string | null;
  source_version: string | null;
  counts: Record<string, number>;
  source: AddressSourceInfo;
};

/** `available`: ULDK potwierdził działkę; `no_match`: ULDK potwierdził brak (błąd źródła to ApiError 503, nie ten status). */
export type ParcelByUnitResponse = {
  status: "available" | "no_match";
  parcel_identifier: string;
  teryt: string | null;
  obreb: ObrebItem | null;
  suggestions: string[];
  suggestions_complete: boolean;
  unit_index_checked: boolean;
  source: AddressSourceInfo;
};

export type LocateParcelResponse = {
  status: "available" | "no_match" | "no_coverage";
  parcel_identifier: string | null;
  teryt: string | null;
  obreb: ObrebItem | null;
  accuracy_m: number | null;
  low_accuracy: boolean;
  source: AddressSourceInfo;
};

/** Rodzaj linku z `POST /analyze/{id}/links`: `download` (15 min) albo `share` (30 dni). */
export type AnalysisLinkPurpose = "download" | "share";

export type AnalysisLinks = {
  analysis_id: number;
  purpose: AnalysisLinkPurpose;
  access_token: string;
  /** Koniec ważności tokenu (ISO 8601, UTC). */
  expires_at: string;
  expires_in_seconds: number;
  /** Ścieżki względem adresu API z tokenem w query-stringu; użyj `getApiResourceUrl`. */
  report_url: string;
  audit_package_url: string;
};

// --- Pokrycie krajowe POG (issue 301, ADR-026) --------------------------------

/** Rozłączne stany gminy; „brak aktu w RU” wynika z wykazu i nie dowodzi braku planu. */
export type PogCommuneStatus = "imported" | "in_ru_not_imported" | "no_act_in_ru" | "unknown";

export type PogImportedActCoverage = {
  act_identifier: string;
  act_version: string | null;
  legal_status: PogLegalStatus;
  name: string | null;
  state_id: number;
  imported_at: string;
  fetched_at: string | null;
  release_id: number;
  release_label: string;
  content_hash: string;
  ru_published_act_id: number | null;
  /** `true` — wersja zgadza się z wykazem RU; `false` — RU ma nowszą (czeka na import); `null` — brak tokenu RU. */
  up_to_date: boolean | null;
  zone_count: number;
  overlay_count: number;
};

export type PogCommuneCoverage = {
  terc: string;
  name: string | null;
  district: string | null;
  voivodeship: string | null;
  status: PogCommuneStatus;
  ru_acts: Array<{
    published_act_id: number;
    status_text: string | null;
    legal_status: PogLegalStatus;
    publish_date: string | null;
    valid_from: string | null;
  }>;
  imported_acts: PogImportedActCoverage[];
  import_job: {
    job_id: number;
    status: string;
    attempts: number;
    requested_at: string | null;
    finished_at: string | null;
    last_error: string | null;
  } | null;
  /** Ostatnia nieudana próba importu aktu tej gminy w przebiegu krajowym (np. wada danych źródła). */
  last_import_failure?: {
    published_act_id: number;
    code: string;
    message: string | null;
    run_id: number | null;
  } | null;
};

export type PogCoverage = {
  source_id: string;
  checked_at: string;
  catalog_synced_at: string | null;
  catalog_fresh: boolean;
  summary: {
    ru_communes: number;
    imported_communes: number;
    in_ru_not_imported: number;
    imported_without_ru_entry: number;
    outdated_versions: number;
    state_id: number | null;
  };
  communes: PogCommuneCoverage[];
  note: string;
};

/** Stan jednej gminy (kod TERC) — jedyne miejsce, które rozróżnia „brak aktu w RU” od „nieustalone” (wykaz nieświeży). */
export type PogCommuneLookup = {
  terc: string;
  status: PogCommuneStatus;
  catalog_synced_at: string | null;
  detail: string;
};

export type CoverageResponse = {
  pog: PogCoverage;
  bdot10k: { counties: { teryt_powiat: string; name: string | null; version_label: string;
    data_as_of: string | null; imported_at: string; road_count?: number; building_count?: number;
    landcover_count?: number | null; powerline_count?: number | null }[] };
  communes: GeoJSON.FeatureCollection;
  boundaries_note: string;
};


export interface LandCoverZone {
  area_sqm: number;
  classified_share_pct: number;
  classes: { class_code: string; label: string; area_sqm: number; share_pct: number }[];
}
export interface LandCoverResult {
  schema_version: string;
  status: BdotContextStatus;
  reason_code: string | null;
  radius_m: number;
  surroundings_definition: string;
  parcel: LandCoverZone | null;
  surroundings: LandCoverZone | null;
  forest: { status: BdotContextStatus; reason_code: string | null; distance_m: number | null;
    forest_id: string | null; search_radius_m: number; distance_reference: string;
    buffers: { radius_m: number; overlap_with_parcel_sqm: number; geometry_geojson: Record<string, unknown> | null }[];
    geometry_geojson: Record<string, unknown> | null };
  search_area_within_coverage: boolean | null;
  release: BdotReleaseInfo | null;
  /** Wszystkie użyte wydania (więcej niż jedno przy granicy powiatów); brak w starszych zapisach. */
  releases?: BdotReleaseInfo[];
  source: SourceMetadata | null;
  interpretation_note: string;
  features_geojson: Record<string, unknown>[];
  warnings: string[];
}


// --- Teren złożony (AU-211) ---

export type PartLayerStatus = "available" | "no_match" | "no_coverage" | "unavailable" | "unknown";

export interface AreaPartZoneShare {
  symbol: string | null;
  label: string | null;
  area_sqm: number;
  share_pct: number;
}

export interface AreaPartLayer {
  status: PartLayerStatus;
  reason_code: string | null;
  zones: AreaPartZoneShare[];
}

export interface AreaPart {
  index: number;
  label: string;
  parcel_identifier: string | null;
  teryt: string | null;
  area_sqm: number;
  perimeter_m: number;
  share_of_sum_pct: number;
  source_name: string | null;
  fetched_at: string | null;
  geometry_geojson: Record<string, unknown> | null;
  mpzp: AreaPartLayer;
  pog: AreaPartLayer;
}

export interface AreaComposition {
  schema_version: string;
  kind: "parcels" | "polygon";
  display_name: string;
  geometry_sha256: string;
  normalization: string;
  parts: AreaPart[];
  parts_area_sum_sqm: number;
  union_area_sqm: number;
  overlap_area_sqm: number;
  component_count: number;
  limits: { max_parcels: number; max_area_ha: number; max_vertices: number };
  warnings: string[];
}

// --- Nieosobowe dane ewidencyjne EGiB (AU-212) ---

export type EgibStatus = "available" | "no_match" | "no_coverage" | "unavailable" | "unknown";

export interface EgibLandUse {
  raw: string;
  use_code: string | null;
  soil_class: string | null;
  recognized: boolean;
}

export interface EgibParcelRecord {
  parcel_identifier: string;
  status: EgibStatus;
  reason_code: string | null;
  official_area_sqm: number | null;
  official_area_raw: string | null;
  area_unit: "m2" | "ha" | null;
  geometric_area_sqm: number | null;
  area_difference_sqm: number | null;
  land_use_raw: string | null;
  land_use: EgibLandUse[];
  updated_at_raw: string | null;
}

export interface EgibResult {
  schema_version: string;
  status: EgibStatus;
  reason_code: string | null;
  parcels: EgibParcelRecord[];
  source: SourceMetadata | null;
  personal_data_policy: string;
  interpretation_note: string;
  warnings: string[];
}

// --- Kontekst rynku nieruchomości z RCN (BK-802) ---

export type MarketStatus = "available" | "no_match" | "no_coverage" | "unavailable" | "unknown";

export interface MarketQueryInfo {
  radius_m: number;
  window_months: number;
  window_start: string;
  window_end: string;
  kinds: string[];
  currency: "PLN";
  price_basis: "brutto";
  price_unit: string;
  quantile_method: string;
  date_basis: string;
}

export interface MarketStatistics {
  median: number;
  q1: number;
  q3: number;
  minimum: number;
  maximum: number;
}

export interface MarketGroup {
  kind: string;
  label: string;
  denominator: string;
  transaction_count: number;
  free_market_count: number;
  priced_count: number;
  excluded: Record<string, number>;
  non_market: Record<string, number>;
  period_start: string | null;
  period_end: string | null;
  statistics: MarketStatistics | null;
  /** Mediana powierzchni mianownika próby [m²]; ukryta razem ze statystykami. */
  median_area_sqm: number | null;
  hidden_reason: string | null;
  min_sample_size: number;
}

export interface MarketResult {
  schema_version: string;
  status: MarketStatus;
  reason_code: string | null;
  query: MarketQueryInfo | null;
  groups: MarketGroup[];
  raw_rows: number;
  duplicates_collapsed: number;
  old_versions_dropped: number;
  same_parcel_transactions: number;
  /** Jedna jednostka wszystkich powierzchni w wyniku. */
  area_unit: "m2";
  /** Jednostka powierzchni gruntu w odpowiedzi usługi (ha/m2) — ślad pochodzenia przed przeliczeniem na m². */
  source_area_units: Record<string, string>;
  source: SourceMetadata | null;
  personal_data_policy: string;
  interpretation_note: string;
  warnings: string[];
}

// --- Dodatkowe uwarunkowania środowiskowe i terenowe (BK-805) ---

export type AdditionalStatus = "available" | "no_match" | "no_coverage" | "unavailable" | "unknown" | "research";

export interface HydrogeologyValue {
  layer: string;
  layer_label: string;
  number: string | null;
  name: string | null;
  rank: string | null;
  documentation_state: string | null;
  documentation_year: number | null;
  depth_from_m: number | null;
  depth_to_m: number | null;
  medium_type: string | null;
  overlap_sqm: number;
  overlap_share_pct: number;
}

export interface ForestValue {
  forest_on_parcel_sqm: number | null;
  forest_on_parcel_share_pct: number | null;
  nearest_forest_distance_m: number | null;
  search_radius_m: number | null;
  forest_context_status: string | null;
  forest_context_reason: string | null;
}

export interface SunlightDayValue {
  label: string;
  date: string;
  day_length_h: number;
  solar_noon_altitude_deg: number;
  declination_deg: number;
  tilt_ratio: number | null;
  polar: string | null;
}

export interface SunlightValue {
  model_version: string;
  latitude_deg: number;
  year: number;
  slope_deg: number | null;
  aspect_deg: number | null;
  days: SunlightDayValue[];
  assumptions: string[];
}

export interface NoiseValue {
  source_kind: string;
  source_label: string;
  indicator: "Lden" | "Lnight";
  scope: "main" | "agglomeration";
  db_low: number | null;
  db_high: number | null;
  map_year: number;
  overlap_sqm: number;
  overlap_share_pct: number;
}

export interface GeologyValue {
  layer: string;
  layer_label: string;
  atlas: string | null;
  attributes: Record<string, string | number | null>;
  overlap_sqm: number;
  overlap_share_pct: number;
}

export interface AirStationValue {
  station_id: number;
  name: string;
  city: string | null;
  distance_km: number;
  index_category: string | null;
  index_calculated_at: string | null;
  pollutant_categories: Record<string, string | null>;
}

export interface AirQualityValue {
  stations: AirStationValue[];
  radius_km: number;
  stations_in_radius: number;
  note: string;
}

export interface AdditionalCategory {
  key: string;
  label: string;
  enablement: "enabled" | "research";
  value_kind: "vector_intersection" | "reference_section" | "model" | "point_context" | "none";
  status: AdditionalStatus;
  reason_code: string | null;
  source_description: string;
  source_id: string | null;
  unit: string;
  scale_time: string;
  contract: string;
  license: string;
  computable: string;
  limitations: string;
  verified_on: string;
  source: SourceMetadata | null;
  hydrogeology: HydrogeologyValue[];
  noise?: NoiseValue[];
  geology?: GeologyValue[];
  air_quality?: AirQualityValue | null;
  forest: ForestValue | null;
  sunlight: SunlightValue | null;
  layers_checked: string[];
  layers_failed: string[];
  incomplete: boolean;
  warnings: string[];
}

export interface AdditionalConstraintsResult {
  schema_version: string;
  matrix_version: string;
  categories: AdditionalCategory[];
  interpretation_note: string;
  warnings: string[];
}

// --- Dostępność usług i transportu (BK-803) ---

export type AccessibilityStatus = "available" | "no_match" | "no_coverage" | "unavailable" | "unknown";

export interface AccessibilitySnap {
  node_id: string;
  distance_m: number;
  longitude: number;
  latitude: number;
}

export interface AccessibilityIsochrone {
  minutes: number;
  area_sqm: number;
  reachable_nodes: number;
  geometry_geojson: Record<string, unknown>;
}

export interface AccessibilityPoiRoute {
  poi_id: string;
  category: string;
  name: string | null;
  /** Podtyp ze źródła (np. „przedszkole”) — BDOT10k nie niesie nazw placówek. */
  kind?: string | null;
  straight_line_m: number;
  duration_s: number | null;
  distance_m: number | null;
  reachable: boolean;
  reason_code: string | null;
  geometry_geojson: Record<string, unknown> | null;
}

export interface AccessibilityMode {
  mode: "walk" | "car";
  label: string;
  snap: AccessibilitySnap | null;
  isochrones: AccessibilityIsochrone[];
  poi_routes: AccessibilityPoiRoute[];
  reason_code: string | null;
  assumptions: string[];
  /** Progi [min], których izochrona sięga granicy pobranej sieci (zaniżona). */
  truncated_minutes?: number[];
}

export interface AccessibilityResult {
  schema_version: string;
  status: AccessibilityStatus;
  reason_code: string | null;
  contract_status: "research" | "confirmed";
  research_report: string;
  engine_version: string | null;
  network_version: string | null;
  profile_version: string | null;
  poi_version: string | null;
  computed_at: string | null;
  origin_longitude: number | null;
  origin_latitude: number | null;
  thresholds_min: number[];
  modes: AccessibilityMode[];
  source: SourceMetadata | null;
  interpretation_note: string;
  warnings: string[];
}

// --- Pozwolenia na budowę (BK-804) ---

export type PermitsStatus = "available" | "no_match" | "no_coverage" | "unavailable" | "unknown";

export interface PermitItem {
  permit_id: string;
  authority: string;
  document_kind: "application" | "decision" | "notification";
  document_kind_label: string;
  status: string;
  status_label: string;
  document_date: string | null;
  parcel_identifier: string | null;
  location: string | null;
  official_url: string | null;
  match_method: "parcel_id" | "address_candidate" | "geometry_candidate";
  confidence: "high" | "low";
  match_note: string;
  filed_date?: string | null;
  decision_number?: string | null;
  /** Kategoria obiektu budowlanego (liczba rzymska I–XXX wg załącznika do Prawa budowlanego). */
  category?: string | null;
  project_type?: string | null;
  scope?: string | null;
  /** Kubatura [m³]; brak wartości to null, nigdy 0. */
  volume_m3?: number | null;
}

export interface PermitCoverageItem {
  partition_key: string;
  label: string;
  source_file: string;
  source_last_modified: string | null;
  imported_at: string;
  rows_stored: number;
  latest_document_date: string | null;
}

export interface PermitsResult {
  schema_version: string;
  status: PermitsStatus;
  reason_code: string | null;
  contract_status: "research" | "confirmed";
  research_report: string;
  official_url: string;
  items: PermitItem[];
  documents_total?: number;
  coverage?: PermitCoverageItem[];
  missing_partitions?: string[];
  limitations: string[];
  source: SourceMetadata | null;
  interpretation_note: string;
  warnings: string[];
}

// --- Pliki do pobrania (AU-210) ---

export type ExportFormat = "gpx" | "csv" | "txt" | "kml" | "geojson";
export type ExportCrs = 4326 | 2180;

// --- Analiza asynchroniczna (#338, ADR-045) ------------------------------------

export type AnalysisJobStatusName = "queued" | "running" | "succeeded" | "failed" | "cancelled";
export type AnalysisSectionStatus = "pending" | "running" | "done" | "failed" | "cancelled";

/** Odpowiedź 202 na `POST /analyze`: zadanie w kolejce i token do jego odczytu (nie otwiera raportu). */
export type AnalysisJobAccepted = {
  job_id: string;
  status: AnalysisJobStatusName;
  access_token: string;
  expires_at: string;
  /** Ścieżki względem adresu API. */
  status_url: string;
  events_url: string;
  created_at: string;
};

export type AnalysisJobSection = {
  /** parcel, environment, local_context, mpzp, pog, finalize. */
  key: string;
  label: string;
  status: AnalysisSectionStatus;
  started_at: string | null;
  finished_at: string | null;
};

export type AnalysisJobError = {
  error: string;
  detail: string;
  section?: string | null;
  request_id?: string | null;
  /** Status HTTP, jaki dałaby analiza synchroniczna. */
  http_status: number;
};

/** `GET /analyze/jobs/{id}`: postęp per sekcja, wyniki cząstkowe, a po sukcesie pełny wynik. */
export type AnalysisJobStatus = {
  job_id: string;
  status: AnalysisJobStatusName;
  sections: AnalysisJobSection[];
  /** Fragmenty `AnalyzeResponse` ukończonych sekcji (klucz = sekcja postępu). */
  partial_results: Record<string, Record<string, unknown>>;
  version: number;
  analysis_id: number | null;
  result: AnalyzeResponse | null;
  error: AnalysisJobError | null;
  cancel_requested: boolean;
  attempts: number;
  created_at: string;
  started_at: string | null;
  first_section_at: string | null;
  finished_at: string | null;
};
