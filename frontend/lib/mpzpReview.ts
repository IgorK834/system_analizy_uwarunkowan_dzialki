import { OperationsError, adminFetch, assertAdminResponse } from "@/lib/operations";

/** Kolejka przeglądu wartości MPZP (#377; API: `backend/app/routers/mpzp_review.py`). Klucz idzie wyłącznie w nagłówku. */
export type ReviewAction = "approve" | "reject" | "correct" | "reopen";
export type ReviewSort = "default" | "page_quality" | "act_traffic";
export type PageQuality = "good" | "weak" | "unreadable";

export interface ReviewEntry {
  value_id: number;
  act_key: string;
  teryt: string | null;
  version_id: number;
  zone_symbol: string;
  parameter_name: string;
  review_status: string;
  review_flags: string[];
  value: number | string | null;
  unit: string | null;
  raw_value: string | null;
  page_number: number | null;
  quote: string | null;
  char_start: number | null;
  char_end: number | null;
  confidence: number | null;
  document_url: string;
  read_at: string;
  extraction_method: string | null;
  has_evidence: boolean;
  page_quality: PageQuality | null;
  act_request_count: number;
}

export interface ReviewQueue {
  entries: ReviewEntry[];
  counts: Record<string, number>;
}

export interface ReviewQueueQuery {
  limit: number;
  offset: number;
  terytPrefix: string;
  sort: ReviewSort;
}

export interface ReviewDecision {
  action: ReviewAction;
  reason: string;
  /** Tylko dla `correct`: poprawiona wartość (liczba albo tekst) i jednostka. */
  normalizedValue?: number | string;
  unit?: string;
}

export interface ReviewResult {
  value_id: number;
  from_status: string;
  to_status: string;
}

export const SORT_LABELS: Record<ReviewSort, string> = {
  default: "akt i strefa",
  page_quality: "jakość strony (najsłabsza najpierw)",
  act_traffic: "ruch aktu (najczęściej zgłaszany najpierw)",
};

export const ACTION_LABELS: Record<ReviewAction, string> = {
  approve: "Zatwierdź",
  reject: "Odrzuć",
  correct: "Popraw",
  reopen: "Otwórz ponownie",
};

export const PAGE_QUALITY_LABELS: Record<PageQuality, string> = {
  good: "dobra",
  weak: "słaba",
  unreadable: "nieczytelna",
};

/** Powody przeglądu rozpoznane przez UI; nieznana flaga jest pokazana tak, jak przyszła (nic nie jest ukrywane). */
export const REVIEW_FLAG_LABELS: Record<string, string> = {
  manual_review_required: "wartość ze skanu — przegląd obowiązkowy",
  ocr_page_weak: "słaba jakość strony skanu",
  ocr_page_unreadable: "nieczytelna strona skanu",
  conflict: "sprzeczne odczyty",
  review_not_carried: "wartość zmieniona w nowej wersji aktu",
};

export function describeFlag(flag: string): string {
  return REVIEW_FLAG_LABELS[flag] ?? flag;
}

/** Wartość ze skanu wymaga przeglądu niezależnie od pewności odczytu (decyzja właściciela, pkt 1). */
export function requiresReview(entry: ReviewEntry): boolean {
  return entry.extraction_method === "ocr" || entry.review_flags.includes("manual_review_required");
}

export function formatValue(entry: Pick<ReviewEntry, "value" | "unit">): string {
  if (entry.value === null || entry.value === undefined) return "brak wartości";
  const value = typeof entry.value === "number" ? entry.value.toLocaleString("pl-PL", { maximumFractionDigits: 4 }) : entry.value;
  return entry.unit ? `${value} ${entry.unit}` : String(value);
}

export function formatConfidence(value: number | null): string {
  return value === null || value === undefined ? "brak" : `${Math.round(value * 100)}%`;
}

export function buildQueuePath(query: ReviewQueueQuery): string {
  const params = new URLSearchParams({ limit: String(query.limit), offset: String(query.offset), sort: query.sort });
  if (query.terytPrefix) params.set("teryt_prefix", query.terytPrefix);
  return `/api/v1/operations/mpzp-review/queue?${params.toString()}`;
}

/** Prefiks TERYT to same cyfry, co najwyżej 7 (jak walidacja backendu). */
export function isValidTerytPrefix(value: string): boolean {
  return /^\d{0,7}$/.test(value);
}

export async function fetchReviewQueue(adminKey: string, query: ReviewQueueQuery): Promise<ReviewQueue> {
  const response = await adminFetch(buildQueuePath(query), adminKey);
  await assertAdminResponse(response);
  return (await response.json()) as ReviewQueue;
}

export async function submitReviewDecision(adminKey: string, valueId: number, decision: ReviewDecision): Promise<ReviewResult> {
  const body: Record<string, unknown> = { action: decision.action, reason: decision.reason };
  if (decision.action === "correct") {
    body.normalized_value = decision.normalizedValue;
    if (decision.unit) body.unit = decision.unit;
  }
  const response = await adminFetch(`/api/v1/operations/mpzp-review/values/${valueId}/decision`, adminKey, {
    method: "POST",
    body: JSON.stringify(body),
  });
  await assertAdminResponse(response);
  return (await response.json()) as ReviewResult;
}

/**
 * Wycinek obrazu dowodu jako `Blob`: `<img src>` nie wysyła nagłówka klucza, a klucz nie może trafić do adresu, więc obraz jest
 * pobierany z nagłówkiem i pokazywany przez adres `blob:` (odpowiedź jest `no-store`, UI go nie zapisuje).
 */
export async function fetchEvidenceImage(adminKey: string, valueId: number): Promise<Blob> {
  const response = await adminFetch(`/api/v1/operations/mpzp-review/values/${valueId}/evidence.png`, adminKey);
  await assertAdminResponse(response);
  return response.blob();
}

export type FailureKind = "network" | "auth" | "not_found" | "conflict" | "invalid" | "server" | "other";

export interface Failure {
  kind: FailureKind;
  message: string;
}

/**
 * Błąd z własnym komunikatem dla każdej przyczyny: brak sieci, zły klucz (401/403), 404 (dla obrazu: brak obszaru dowodu),
 * 409 (wersja nieaktywna), 422 (odrzucona treść), 5xx. Pusta kolejka nie jest błędem i tu nie trafia.
 */
export function describeFailure(exc: unknown, context: "queue" | "decision" | "evidence"): Failure {
  if (!(exc instanceof OperationsError)) {
    return { kind: "network", message: "Brak połączenia z serwerem — sprawdź sieć i spróbuj ponownie. To nie oznacza pustej kolejki." };
  }
  const status = exc.status;
  if (status === 401 || status === 403) return { kind: "auth", message: exc.message };
  if (status === 404) {
    return context === "evidence"
      ? { kind: "not_found", message: `Nie można pokazać obrazu dowodu (404): ${exc.message}` }
      : { kind: "not_found", message: `Nie znaleziono zasobu (404): ${exc.message}` };
  }
  if (status === 409) return { kind: "conflict", message: `Konflikt (409): ${exc.message}` };
  if (status === 422) return { kind: "invalid", message: `Serwer odrzucił dane (422): ${exc.message}` };
  if (status >= 500) return { kind: "server", message: `Błąd serwera (${status}): ${exc.message}` };
  return { kind: "other", message: `Błąd ${status}: ${exc.message}` };
}

/** Parsuje poprawioną wartość: liczba z przecinkiem lub kropką albo tekst; pusty zapis jest błędem (null ≠ 0). */
export function parseCorrectedValue(raw: string): number | string | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  if (/^-?\d+([.,]\d+)?$/.test(trimmed)) return Number(trimmed.replace(",", "."));
  return trimmed;
}
