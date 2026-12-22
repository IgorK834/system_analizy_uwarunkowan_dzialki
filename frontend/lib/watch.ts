import { ApiError, parseRetryAfter, rateLimitMessage } from "@/lib/api";
import { getApiBaseUrl } from "@/lib/config";

/**
 * Obserwowanie działek (#347, ADR-068): klient `/watches` i lokalna lista obserwacji tej przeglądarki.
 *
 * Token obserwacji (`dzw_…`) jest zwracany przez serwer jeden raz — zapisujemy go w `localStorage` tej przeglądarki (jak
 * „klucz do zakładki”), wysyłamy wyłącznie w nagłówku `X-Watch-Token` i nigdy nie umieszczamy w adresie. Kto ma token, może czytać
 * dziennik zmian, zmieniać ustawienia i usunąć obserwację; nie otwiera analizy ani raportu.
 */

export const WATCH_TOKEN_HEADER = "X-Watch-Token";
export const WATCH_STORAGE_KEY = "dzialki.watches.v1";
export const WATCH_PATH = "/watch";

export type WatchStatus = "active" | "paused";
export type CheckOutcome = "changed" | "unchanged" | "unverified" | "failed";
export type CheckTrigger = "schedule" | "release" | "manual";

export type UnverifiedSection = {
  section: string;
  section_label: string;
  path: string;
  reason: string;
  side: "current" | "baseline";
};

export type WatchInfo = {
  watch_id: string;
  parcel_identifier: string;
  label: string | null;
  status: WatchStatus;
  paused_reason: string | null;
  interval_days: number;
  created_at: string;
  expires_at: string | null;
  next_check_at: string | null;
  last_check_at: string | null;
  last_outcome: CheckOutcome | null;
  last_summary: string | null;
  last_unverified: UnverifiedSection[];
  last_error_code: string | null;
  check_pending: boolean;
  unseen_changes: number;
  consecutive_failures: number;
  sections: string[];
};

export type WatchCreated = WatchInfo & { watch_token: string };

export type ChangeItem = {
  section: string;
  section_label: string;
  topic: "planning" | "risk" | "parcel" | "context";
  path: string;
  kind: "added" | "removed" | "changed";
  before: unknown;
  after: unknown;
  description: string;
};

export type WatchChangeEntry = {
  id: number;
  created_at: string;
  trigger: CheckTrigger;
  outcome: CheckOutcome;
  summary: string;
  change_count: number;
  changes: ChangeItem[];
  unverified: UnverifiedSection[];
  established_sections: string[];
  previous_analysis_id: number | null;
  new_analysis_id: number | null;
  error_code: string | null;
  seen: boolean;
};

export type WatchChangeList = { items: WatchChangeEntry[]; total: number; limit: number; offset: number };

type Call = {
  method?: string;
  watchToken?: string;
  analysisToken?: string;
  body?: unknown;
  signal?: AbortSignal;
};

function detailOf(body: unknown): string | null {
  if (body && typeof body === "object" && !Array.isArray(body)) {
    const detail = (body as Record<string, unknown>).detail;
    if (typeof detail === "string" && detail.trim()) return detail.trim();
  }
  return null;
}

function codeOf(body: unknown): string | null {
  if (body && typeof body === "object" && !Array.isArray(body)) {
    const code = (body as Record<string, unknown>).error;
    if (typeof code === "string" && code.trim()) return code.trim();
  }
  return null;
}

export const WATCH_DENIED_MESSAGE = "Ta obserwacja nie istnieje albo wygasła, albo klucz obserwacji jest nieprawidłowy.";

async function call<T>(path: string, options: Call = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (options.watchToken) headers[WATCH_TOKEN_HEADER] = options.watchToken;
  if (options.analysisToken) headers["X-Analysis-Token"] = options.analysisToken;
  let response: Response;
  try {
    response = await fetch(`${getApiBaseUrl()}${path}`, {
      method: options.method ?? "GET",
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(0, "Nie udało się połączyć z usługą. Sprawdź połączenie i spróbuj ponownie.");
  }
  if (response.status === 204) return undefined as T;
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    if (response.ok) throw new ApiError(response.status, "Serwer zwrócił odpowiedź w nieprawidłowym formacie.");
  }
  if (!response.ok) {
    const code = codeOf(body);
    const retryAfterSeconds = response.status === 429 ? parseRetryAfter(response.headers.get("retry-after")) : null;
    let message = detailOf(body) ?? "Nie udało się wykonać operacji na obserwacji.";
    if (response.status === 403) message = code === "WATCH_ACCESS_DENIED" ? WATCH_DENIED_MESSAGE : message;
    if (response.status === 429) {
      message = code === "WATCH_CHECK_TOO_SOON" || code === "WATCH_LIMIT_REACHED" ? message : rateLimitMessage(retryAfterSeconds);
    }
    throw new ApiError(response.status, message, { code, retryAfterSeconds });
  }
  return body as T;
}

export function createWatch(
  analysisId: number,
  analysisToken: string,
  options: { intervalDays?: number; label?: string | null; signal?: AbortSignal } = {},
): Promise<WatchCreated> {
  return call<WatchCreated>("/watches", {
    method: "POST",
    analysisToken,
    body: { analysis_id: analysisId, interval_days: options.intervalDays, label: options.label ?? undefined },
    signal: options.signal,
  });
}

export function getWatch(watchId: string, watchToken: string, signal?: AbortSignal): Promise<WatchInfo> {
  return call<WatchInfo>(`/watches/${watchId}`, { watchToken, signal });
}

export function listWatchChanges(
  watchId: string,
  watchToken: string,
  options: { changesOnly?: boolean; limit?: number; offset?: number; signal?: AbortSignal } = {},
): Promise<WatchChangeList> {
  const query = new URLSearchParams({
    changes_only: String(options.changesOnly ?? false),
    limit: String(options.limit ?? 20),
    offset: String(options.offset ?? 0),
  });
  return call<WatchChangeList>(`/watches/${watchId}/changes?${query.toString()}`, { watchToken, signal: options.signal });
}

export function markWatchSeen(watchId: string, watchToken: string, upToId?: number): Promise<{ marked: number }> {
  return call<{ marked: number }>(`/watches/${watchId}/changes/seen`, {
    method: "POST",
    watchToken,
    body: upToId ? { up_to_id: upToId } : {},
  });
}

export function requestWatchCheck(watchId: string, watchToken: string): Promise<{ status: "queued" | "already_pending" }> {
  return call(`/watches/${watchId}/check`, { method: "POST", watchToken });
}

export function updateWatch(
  watchId: string,
  watchToken: string,
  patch: { paused?: boolean; intervalDays?: number; label?: string | null },
): Promise<WatchInfo> {
  const body: Record<string, unknown> = {};
  if (patch.paused !== undefined) body.paused = patch.paused;
  if (patch.intervalDays !== undefined) body.interval_days = patch.intervalDays;
  if (patch.label !== undefined) body.label = patch.label;
  return call<WatchInfo>(`/watches/${watchId}`, { method: "PATCH", watchToken, body });
}

export function deleteWatch(watchId: string, watchToken: string): Promise<void> {
  return call<void>(`/watches/${watchId}`, { method: "DELETE", watchToken });
}

// --- lista obserwacji tej przeglądarki -----------------------------------------------------------------------------------

export type StoredWatch = {
  id: string;
  token: string;
  parcelIdentifier: string;
  label: string | null;
  createdAt: string;
};

function isStored(value: unknown): value is StoredWatch {
  if (!value || typeof value !== "object") return false;
  const item = value as Record<string, unknown>;
  return (
    typeof item.id === "string" &&
    typeof item.token === "string" &&
    typeof item.parcelIdentifier === "string" &&
    (item.label === null || typeof item.label === "string") &&
    typeof item.createdAt === "string"
  );
}

function storage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;
  }
}

export function loadStoredWatches(): StoredWatch[] {
  const store = storage();
  if (!store) return [];
  try {
    const parsed: unknown = JSON.parse(store.getItem(WATCH_STORAGE_KEY) ?? "[]");
    return Array.isArray(parsed) ? parsed.filter(isStored) : [];
  } catch {
    return [];
  }
}

function writeStored(items: StoredWatch[]): boolean {
  const store = storage();
  if (!store) return false;
  try {
    store.setItem(WATCH_STORAGE_KEY, JSON.stringify(items));
    return true;
  } catch {
    return false;
  }
}

/** Zapisuje obserwację w tej przeglądarce; `false`, gdy przeglądarka nie pozwala na zapis (wtedy token trzeba pokazać użytkownikowi). */
export function saveStoredWatch(created: WatchCreated): boolean {
  const items = loadStoredWatches().filter((item) => item.id !== created.watch_id);
  items.push({
    id: created.watch_id,
    token: created.watch_token,
    parcelIdentifier: created.parcel_identifier,
    label: created.label,
    createdAt: created.created_at,
  });
  return writeStored(items);
}

export function removeStoredWatch(watchId: string): void {
  writeStored(loadStoredWatches().filter((item) => item.id !== watchId));
}

export function findStoredWatch(parcelIdentifier: string): StoredWatch | undefined {
  return loadStoredWatches().find((item) => item.parcelIdentifier === parcelIdentifier);
}

// --- opisy ------------------------------------------------------------------------------------------------------------

export const OUTCOME_LABELS: Record<CheckOutcome, string> = {
  changed: "Wykryto zmiany",
  unchanged: "Bez zmian",
  unverified: "Bez zmian w sprawdzonych sekcjach",
  failed: "Sprawdzenie nie powiodło się",
};

export const TRIGGER_LABELS: Record<CheckTrigger, string> = {
  schedule: "zaplanowane",
  release: "po zmianie danych źródłowych",
  manual: "na żądanie",
};

export const UNVERIFIED_REASONS: Record<string, string> = {
  unavailable: "źródło niedostępne",
  unknown: "sekcji nie udało się ustalić",
  error: "błąd źródła",
};

export function unverifiedReason(reason: string): string {
  return UNVERIFIED_REASONS[reason] ?? reason;
}

export const INTERVAL_OPTIONS: { days: number; label: string }[] = [
  { days: 7, label: "co 7 dni" },
  { days: 14, label: "co 14 dni" },
  { days: 30, label: "co 30 dni" },
];

export function pausedReasonLabel(reason: string | null): string {
  if (reason === "repeated_failures") return "wstrzymana po kolejnych nieudanych sprawdzeniach";
  return "wstrzymana";
}

/** Nazwa wyświetlana: własna etykieta albo identyfikator działki. */
export function watchTitle(item: { label: string | null; parcel_identifier?: string; parcelIdentifier?: string }): string {
  return item.label || item.parcel_identifier || item.parcelIdentifier || "Działka";
}

export function formatWatchDate(iso: string | null): string {
  if (!iso) return "—";
  const date = new Date(iso);
  return Number.isNaN(date.getTime())
    ? "—"
    : date.toLocaleString("pl-PL", { day: "numeric", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit" });
}
