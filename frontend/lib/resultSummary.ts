/**
 * Karta podsumowania wyniku dla człowieka (AU-301): „co wiemy”, „czego nie wiemy”, „co sprawdzić ręcznie”.
 *
 * Wszystko jest wyprowadzane z istniejącej odpowiedzi `AnalyzeResponse` — bez zmiany kontraktu API. Reguły czytania
 * (zasady domenowe projektu):
 *  - brak danych ≠ brak ograniczenia, a `null` ≠ 0: sekcja bez wyniku (`no_coverage`, `unavailable`, `unknown`,
 *    brak pola w zapisie) trafia do „czego nie wiemy” z powodem i NIGDY nie jest uspokajającym zdaniem w „co wiemy”;
 *  - `no_match` (źródło odpowiedziało i niczego nie wskazało) jest wynikiem i może być w „co wiemy”, z zastrzeżeniem;
 *  - status nagłówkowy analizy (kompletność, AU-104) ma pierwszeństwo: sekcja uznana tam za brakującą nie może
 *    być przedstawiona jako ustalona;
 *  - każda etykieta pochodzi ze wspólnego słownika (`lib/labels.ts`), nigdy surowy kod.
 */
import { capitalizeFirst, label as codeLabel, plainWarning } from "@/lib/labels";
import { consolidateWarnings } from "@/lib/warnings";
import { gapText } from "@/lib/riskLayers";
import { actLinks, statusPresentation } from "@/lib/mpzpActs";
import { dominantNote } from "@/lib/mpzpChain";
import { UNCONFIRMED_NOTE, isInForceUnconfirmed } from "@/lib/mpzpUnconfirmed";
import { legalStatusShort, coverageStatusLabel, pogZoneShareNote } from "@/lib/pogStatus";
import { QUALITY_SECTION_LABELS } from "@/lib/quality";
import { verifiedHttpsHref } from "@/lib/safeLink";
import type {
  AnalyzeResponse,
  MpzpZoneResult,
  PogResult,
  RiskSectionName,
  RiskSectionResult,
  SectionQualityKey,
} from "@/lib/types";

export type SummaryTopic = "mpzp" | "pog" | "flood" | "nature" | "terrain" | "road";

export type KnownLine = { topic: SummaryTopic; title: string; text: string };
export type UnknownItem = { id: string; title: string; reason: string };
export type ManualItem = { id: string; text: string; href: string | null; linkLabel: string | null };

export type ResultSummaryModel = {
  known: KnownLine[];
  unknown: UnknownItem[];
  manual: ManualItem[];
};

/** Ile pozycji „do sprawdzenia” karta pokazuje; reszta jest w pełnej liście ostrzeżeń. */
export const MAX_MANUAL_ITEMS = 8;

const TOPIC_TITLES: Record<SummaryTopic, string> = {
  mpzp: "Plan miejscowy (MPZP)",
  pog: "Plan ogólny gminy (POG)",
  flood: "Zagrożenie powodziowe",
  nature: "Ochrona przyrody",
  terrain: "Teren",
  road: "Dostęp do drogi",
};

/** Sekcja macierzy jakości / kompletności odpowiadająca tematowi karty. */
const TOPIC_SECTION: Record<SummaryTopic, SectionQualityKey> = {
  mpzp: "mpzp",
  pog: "pog",
  flood: "flood",
  nature: "nature",
  terrain: "terrain",
  road: "transport",
};

const TOPIC_ORDER: SummaryTopic[] = ["mpzp", "pog", "flood", "nature", "terrain", "road"];

const MISSING_REASON = "przyczyna nieustalona";
const NOT_RESTRICTION_NOTE = "brak wyniku nie oznacza braku ograniczeń";

type Gate = { missing: boolean; reasons: string[] };
type TopicOutcome = { known?: string; unknown?: string };

const PERCENT = new Intl.NumberFormat("pl-PL", { maximumFractionDigits: 1 });
const METERS = new Intl.NumberFormat("pl-PL", { maximumFractionDigits: 1 });

function reasonText(code: string | null | undefined): string {
  return code ? codeLabel("reason", code) : MISSING_REASON;
}

function joinReasons(codes: string[]): string {
  return codes.length > 0 ? codes.map((code) => codeLabel("reason", code)).join("; ") : MISSING_REASON;
}

/** Status nagłówkowy (kompletność AU-104): czy sekcja jest tam uznana za brakującą i z jakich powodów. */
function gateFor(result: AnalyzeResponse, section: SectionQualityKey): Gate {
  const row = result.completeness?.sections.find((item) => item.section === section);
  return row?.state === "missing" ? { missing: true, reasons: row.reason_codes } : { missing: false, reasons: [] };
}

// --- Plan miejscowy (MPZP) ---

function zoneShare(zone: MpzpZoneResult): string {
  // Udział null = nieustalony (nigdy 100% ani 0%).
  return zone.intersection_pct == null ? "udział nieustalony" : `${PERCENT.format(zone.intersection_pct)}% działki`;
}

function mpzpOutcome(result: AnalyzeResponse): TopicOutcome {
  const unconfirmed = isInForceUnconfirmed(result.mpzp_status?.reason_codes) ? UNCONFIRMED_NOTE : undefined;
  const zones = result.mpzp_zones.filter((zone) => !zone.touches_boundary);
  if (zones.length > 0) {
    const shown = zones.slice(0, 3).map((zone) => `${zone.zone_symbol} (${zoneShare(zone)})`);
    const more = zones.length > 3 ? ` i ${zones.length - 3} kolejnych` : "";
    const noun = zones.length === 1 ? "strefa" : "strefy";
    const manual = zones.some((zone) => zone.assignment_method === "manual_user_input")
      ? " — symbol podany ręcznie, udział w działce nieustalony"
      : "";
    const unknown = [unconfirmed, dominantNote(result.mpzp_status)].filter(Boolean).join("; ") || undefined;
    return { known: `${noun} ${shown.join(", ")}${more}${manual}`, unknown };
  }

  if (result.manual_zone_required) {
    return { unknown: "wymagany ręcznie podany symbol strefy — analiza wstrzymana" };
  }

  const view = statusPresentation(result.mpzp_status);
  const reason = result.mpzp_status?.reason_code ? `; ${reasonText(result.mpzp_status.reason_code)}` : "";
  const acts = result.mpzp_acts ?? [];
  if (result.mpzp_status?.status === "available" && acts.length > 0) {
    // Akt jest znany, ale strefa i parametry nie zostały ustalone z danych przestrzennych: dwa osobne fakty.
    const first = acts[0];
    const heading = first.resolution_number ? `uchwała ${first.resolution_number}` : "akt planu bez numeru uchwały";
    const more = acts.length > 1 ? ` (+${acts.length - 1} kolejne)` : "";
    return {
      known: `ustalono akt: ${heading}${more}`,
      unknown: [
        unconfirmed,
        "symbol strefy i parametry nie zostały ustalone z danych przestrzennych — odczytaj je z dokumentu planu",
      ]
        .filter(Boolean)
        .join("; "),
    };
  }
  if (result.mpzp_status?.status === "no_match") {
    return { known: "w sprawdzonych źródłach nie znaleziono planu miejscowego (to nie dowodzi, że plan nie istnieje)" };
  }
  return { unknown: `${view.label}${reason}` };
}

// --- Plan ogólny (POG) ---

function pogZoneName(zone: PogResult["zones"][number]): string {
  return `${zone.symbol ?? zone.type}${zone.label ? ` — ${zone.label}` : ""}`;
}

function pogOutcome(result: AnalyzeResponse): TopicOutcome {
  const pog = result.pog;
  if (!pog) {
    const noLocal = result.warnings.some((warning) => (warning.codes ?? [warning.code]).includes("NO_LOCAL_RELEASE"));
    return {
      unknown: noLocal ? "POG nie ma lokalnych danych dla tej gminy (to nie oznacza braku planu)" : "źródło nie zwróciło wyniku POG dla tej działki",
    };
  }
  if (pog.data_availability === "unavailable") {
    return { unknown: "źródło POG było niedostępne przy tej analizie" };
  }
  if (pog.coverage_status === "no_act_confirmed") {
    return { known: "urzędowo potwierdzony brak aktu POG dla działki" };
  }
  if (pog.zones.length === 0 || (pog.coverage_status !== "available" && pog.coverage_status !== "partial")) {
    return { unknown: `${coverageStatusLabel(pog.coverage_status)} (to nie oznacza braku planu)` };
  }
  const dominant = pog.zones.find((zone) => zone.id === pog.dominant_zone_id) ?? pog.zones[0];
  const others = pog.zones.length > 1 ? ` (+${pog.zones.length - 1} kolejne)` : "";
  const parts = [
    `strefa ${pogZoneName(dominant)}${others}`,
    `status prawny: ${legalStatusShort(pog.legal_status)}`,
  ];
  if (pog.coverage_status === "partial") {
    const shareNote = pogZoneShareNote([...pog.zones, ...(pog.topological_slivers ?? [])].map((zone) => zone.area_pct));
    parts.push(shareNote ? `dane przestrzenne niepełne: ${shareNote}` : "dane przestrzenne niepełne");
  }
  if (pog.data_availability === "stale") parts.push("ostatnia potwierdzona wartość — źródło było niedostępne");
  return { known: parts.join("; ") };
}

// --- Ryzyka: powódź i ochrona przyrody ---

function riskOutcome(result: AnalyzeResponse, name: RiskSectionName): TopicOutcome {
  const section: RiskSectionResult | undefined = (result.risk_sections ?? []).find((item) => item.section === name);
  if (!section) {
    return { unknown: `brak statusu sekcji w zapisie analizy — ${NOT_RESTRICTION_NOTE}` };
  }
  if (section.status !== "available") {
    return { unknown: `${reasonText(section.reason_code)} — ${NOT_RESTRICTION_NOTE}` };
  }
  const hit = (section.proximities ?? []).filter((item) => item.status === "intersection").map((item) => item.label);
  switch (section.relation) {
    case "none_within_radius":
    case "no_match":
      return { known: "w sprawdzonych promieniach nie wykryto obiektów tej warstwy" };
    case "intersection": {
      const share =
        section.union_intersection_pct != null ? ` (ok. ${PERCENT.format(section.union_intersection_pct)}% działki)` : "";
      const what = hit.length > 0 ? `: ${[...new Set(hit)].join(", ")}` : "";
      return { known: `działka przecina obszar tej warstwy${what}${share}` };
    }
    case "boundary_only":
      return { known: "obiekt tej warstwy tylko styka się z granicą działki" };
    case "near":
      return {
        known:
          section.nearest_distance_m != null
            ? `najbliższy obiekt ${gapText(section.nearest_distance_m)} od granicy działki`
            : "obiekt tej warstwy jest w pobliżu działki (odległość nieustalona)",
      };
    default:
      return { unknown: "relacja działki do obiektów warstwy nieustalona" };
  }
}

// --- Teren (NMT) ---

function terrainOutcome(result: AnalyzeResponse): TopicOutcome {
  const terrain = result.terrain;
  if (!terrain) return { unknown: "brak sekcji terenu w zapisie analizy" };
  if (terrain.status !== "available") {
    const flat = terrain.status === "no_coverage" ? " (to nie oznacza terenu płaskiego)" : "";
    return { unknown: `${reasonText(terrain.reason_code)}${flat}` };
  }
  if (terrain.height_difference_m == null || terrain.min_height_m == null || terrain.max_height_m == null) {
    return { unknown: "pomiar wysokości bez wartości liczbowych" };
  }
  const slope = terrain.relief?.slope ? `, średnie nachylenie ${PERCENT.format(terrain.relief.slope.mean_deg)}°` : "";
  return {
    known:
      `różnica wysokości ${METERS.format(terrain.height_difference_m)} m ` +
      `(${METERS.format(terrain.min_height_m)}–${METERS.format(terrain.max_height_m)} m n.p.m.)${slope}`,
  };
}

// --- Dostęp do drogi (BDOT10k) ---

function roadOutcome(result: AnalyzeResponse): TopicOutcome {
  const road = result.road_context;
  if (!road) return { unknown: "brak sekcji drogi w zapisie analizy" };
  if (road.status === "available" && road.nearest) {
    const nearest = road.nearest;
    const name = nearest.street_name ?? nearest.road_number ?? nearest.category;
    const where =
      nearest.relation === "intersects"
        ? "droga przecina działkę"
        : nearest.relation === "touches"
          ? "droga styka się z działką"
          : `${METERS.format(nearest.distance_m)} m od granicy działki`;
    return { known: `najbliższa droga${name ? ` (${name})` : ""}: ${where}; geometria BDOT10k, bez oceny dostępu prawnego` };
  }
  if (road.status === "no_match") {
    const radius = road.max_search_radius_m ?? road.search_radius_m;
    return {
      known: radius != null
        ? `w promieniu ${METERS.format(radius)} m nie znaleziono dróg w BDOT10k`
        : "w sprawdzonym obszarze nie znaleziono dróg w BDOT10k",
    };
  }
  return { unknown: reasonText(road.reason_code) };
}

const OUTCOMES: Record<SummaryTopic, (result: AnalyzeResponse) => TopicOutcome> = {
  mpzp: mpzpOutcome,
  pog: pogOutcome,
  flood: (result) => riskOutcome(result, "flood"),
  nature: (result) => riskOutcome(result, "nature"),
  terrain: terrainOutcome,
  road: roadOutcome,
};

// --- Ręczna weryfikacja ---

/** Pierwszy zweryfikowany (HTTPS) odnośnik do dokumentu planu: akty MPZP, KIMPZP, potem karta aktu POG. */
function planDocumentLink(result: AnalyzeResponse, topic: "mpzp" | "pog"): { href: string; label: string } | null {
  if (topic === "mpzp") {
    for (const act of result.mpzp_acts ?? []) {
      const link = actLinks(act).find((item) => item.href);
      if (link?.href) return { href: link.href, label: link.label };
    }
    for (const act of result.mpzp_discovery?.acts ?? []) {
      const verified = new Set(act.verified_links);
      for (const field of ["text_url", "bip_url", "www_url"] as const) {
        const href = verifiedHttpsHref(act[field], verified.has(field));
        if (href) return { href, label: "Dokument planu (KIMPZP)" };
      }
    }
    return null;
  }
  const act = result.pog?.act;
  const href = act ? verifiedHttpsHref(act.card_url, act.card_url_verified) : null;
  return href ? { href, label: "Karta metadanych aktu POG" } : null;
}

/** Sekcje, których wynik wymaga ręcznej weryfikacji: status nagłówkowy, macierz jakości i flagi samych wyników. */
function manualSections(result: AnalyzeResponse): Map<SectionQualityKey, string[]> {
  const found = new Map<SectionQualityKey, string[]>();
  const add = (section: SectionQualityKey, reasons: string[] = []) => {
    found.set(section, [...new Set([...(found.get(section) ?? []), ...reasons])]);
  };
  for (const row of result.completeness?.sections ?? []) {
    if (row.manual_review_required && row.state !== "out_of_scope") add(row.section, row.reason_codes);
  }
  for (const row of result.section_quality?.sections ?? []) {
    if (row.manual_review_required && row.status !== "out_of_scope") add(row.section, row.reason_codes);
  }
  if (result.mpzp_zones.some((zone) => zone.manual_review_required)) add("mpzp");
  if (result.pog?.manual_review_required) add("pog");
  for (const section of result.risk_sections ?? []) {
    if (section.source?.manual_review_required) add(section.section);
  }
  if (result.terrain?.source?.manual_review_required) add("terrain");
  if (result.road_context?.source?.manual_review_required) add("transport");
  return found;
}

function normalizeWarning(text: string): string {
  return plainWarning(text).toLowerCase().replace(/\s+/g, " ").replace(/[.\s]+$/, "");
}

export function buildResultSummary(result: AnalyzeResponse): ResultSummaryModel {
  const known: KnownLine[] = [];
  const unknown: UnknownItem[] = [];
  const manual: ManualItem[] = [];
  const seen = new Set<string>();
  const addManual = (item: ManualItem) => {
    if (seen.has(item.id)) return;
    seen.add(item.id);
    manual.push(item);
  };

  const flagged = manualSections(result);
  const unknownSections = new Set<SectionQualityKey>();

  for (const topic of TOPIC_ORDER) {
    const section = TOPIC_SECTION[topic];
    const outcome = OUTCOMES[topic](result);
    const gate = gateFor(result, section);
    const title = TOPIC_TITLES[topic];
    if (outcome.known && !gate.missing) {
      known.push({ topic, title, text: outcome.known });
    } else if (outcome.known && gate.missing) {
      // Status nagłówkowy uznaje sekcję za brakującą: nie przedstawiamy jej jako ustalonej.
      unknown.push({ id: topic, title, reason: `${joinReasons(gate.reasons)} (status nagłówkowy analizy)` });
      unknownSections.add(section);
    }
    if (outcome.unknown) {
      unknown.push({ id: `${topic}-unknown`, title, reason: capitalizeFirst(outcome.unknown) });
      unknownSections.add(section);
    }
  }

  // Sekcje spoza pięciu tematów karty, które status nagłówkowy uznaje za brakujące (nic nie jest pomijane po cichu).
  const topicSections = new Set(Object.values(TOPIC_SECTION));
  for (const row of result.completeness?.sections ?? []) {
    if (row.state === "missing" && !topicSections.has(row.section)) {
      unknown.push({ id: row.section, title: row.label, reason: capitalizeFirst(joinReasons(row.reason_codes)) });
      unknownSections.add(row.section);
    }
  }

  // Co sprawdzić ręcznie: dwie zbiorcze pozycje (zamiast powtarzać to samo zdanie dla każdej sekcji): sekcje bez
  // wyniku oraz sekcje z wynikiem wymagającym weryfikacji. Niewiadoma ma pierwszeństwo przed flagą weryfikacji.
  const sectionTitle = (section: SectionQualityKey): string => {
    const topic = TOPIC_ORDER.find((item) => TOPIC_SECTION[item] === section);
    return topic ? TOPIC_TITLES[topic] : (QUALITY_SECTION_LABELS[section] ?? "Sekcja analizy");
  };
  const orderedSections = (sections: Iterable<SectionQualityKey>): SectionQualityKey[] => {
    const wanted = new Set(sections);
    const topics = TOPIC_ORDER.map((topic) => TOPIC_SECTION[topic]).filter((section) => wanted.has(section));
    return [...topics, ...[...wanted].filter((section) => !topics.includes(section))];
  };
  if (unknownSections.size > 0) {
    const names = orderedSections(unknownSections).map(sectionTitle).join(", ");
    addManual({
      id: "sections:unknown",
      text: `Nie ustalono automatycznie — sprawdź w urzędowych źródłach: ${names}`,
      href: null,
      linkLabel: null,
    });
  }
  const reviewSections = [...flagged.keys()].filter((section) => !unknownSections.has(section));
  if (reviewSections.length > 0) {
    const names = orderedSections(reviewSections).map(sectionTitle).join(", ");
    addManual({
      id: "sections:review",
      text: `Wynik wymaga ręcznej weryfikacji: ${names}`,
      href: null,
      linkLabel: null,
    });
  }
  for (const topic of ["mpzp", "pog"] as const) {
    const doc = planDocumentLink(result, topic);
    if (!doc) continue;
    addManual({
      id: `document:${topic}`,
      text: topic === "mpzp" ? "Ustalenia planu miejscowego sprawdź w treści uchwały" : "Akt planu ogólnego sprawdź w urzędowych metadanych",
      href: doc.href,
      linkLabel: doc.label,
    });
  }

  // Ostrzeżenia o weryfikacji: ta sama grupowanie co w liście ostrzeżeń (#329) — jedna pozycja na treść.
  for (const warning of consolidateWarnings(result.warnings)) {
    if (!/weryfikac/i.test(warning.message)) continue;
    addManual({ id: `warning:${normalizeWarning(warning.message)}`, text: plainWarning(warning.message), href: null, linkLabel: null });
  }

  // Droga znana z geometrii BDOT10k nie jest potwierdzeniem prawnego dostępu do drogi publicznej.
  if (known.some((line) => line.topic === "road")) {
    addManual({
      id: "road:legal-access",
      text: "Prawny dostęp do drogi publicznej: geometria BDOT10k go nie potwierdza — sprawdź w księdze wieczystej i u zarządcy drogi",
      href: null,
      linkLabel: null,
    });
  }

  return { known, unknown, manual };
}
