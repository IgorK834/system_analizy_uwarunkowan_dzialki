import { getApiBaseUrl } from "@/lib/config";
import type {
  AddressSearchResponse,
  AnalysisJobAccepted,
  AnalysisJobError,
  AnalysisJobStatus,
  AnalysisLinkPurpose,
  AnalysisLinks,
  AnalyzeRequest,
  AnalyzeResponse,
  AnalyzeResumeRequest,
  GeocodeResponse,
  PogAreaSummary,
  PogAreaSummaryScope,
  PogCommuneLookup,
  PogCommuneStatus,
  PogCoverage,
  PogFeatureDetails,
  PogTileState,
  PreviewSource,
  PreviewSourceKey,
} from "@/lib/types";

export type AnalyzeOptions = {
  forceRefresh?: boolean;
  signal?: AbortSignal;
  /** Wywoływane przy każdej zmianie stanu zadania (postęp per sekcja, wyniki cząstkowe) — tylko dla odpowiedzi 202. */
  onProgress?: (job: AnalysisJobStatus) => void;
  /** Odstęp pollingu [ms]; domyślnie 500 ms przez pierwsze 10 s, potem 1 s. */
  pollIntervalMs?: number;
};

type RequestOptions = RequestInit & {
  signal?: AbortSignal;
};

/** Metadane błędu HTTP przekazywane z odpowiedzi serwera (kontrakt `ErrorResponse`, AU-003). */
export type ApiErrorDetails = {
  /** Kod błędu API, np. `INTERNAL_ERROR`, `PERSISTENCE_FAILED`, `RATE_LIMITED`. */
  code?: string | null;
  /** Identyfikator żądania (`request_id`/`X-Request-ID`) do zgłoszenia operatorowi. */
  requestId?: string | null;
  /** Czas oczekiwania z nagłówka `Retry-After` (429), w sekundach. */
  retryAfterSeconds?: number | null;
};

export class ApiError extends Error {
  readonly status: number;
  readonly code: string | null;
  readonly requestId: string | null;
  readonly retryAfterSeconds: number | null;

  constructor(status: number, message: string, details: ApiErrorDetails = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = details.code ?? null;
    this.requestId = details.requestId ?? null;
    this.retryAfterSeconds = details.retryAfterSeconds ?? null;
  }
}

function extractDetail(value: unknown): string | null {
  if (typeof value === "string" && value.trim()) {
    // Komunikaty walidatorów Pydantic (422) zaczynają się od „Value error, ” — to szum techniczny.
    return value.trim().replace(/^Value error,\s*/i, "");
  }

  if (Array.isArray(value)) {
    for (const item of value) {
      const detail = extractDetail(item);
      if (detail) return detail;
    }
    return null;
  }

  if (value && typeof value === "object") {
    const object = value as Record<string, unknown>;
    return (
      extractDetail(object.detail) ??
      extractDetail(object.message) ??
      extractDetail(object.msg)
    );
  }

  return null;
}

const REQUEST_ID_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._-]{7,63}$/;

function extractString(body: unknown, key: string): string | null {
  if (body && typeof body === "object" && !Array.isArray(body)) {
    const value = (body as Record<string, unknown>)[key];
    if (typeof value === "string" && value.trim()) return value.trim();
  }
  return null;
}

/** Identyfikator żądania z ciała `ErrorResponse` albo nagłówka `X-Request-ID` (odrzuca śmieci). */
function extractRequestId(body: unknown, response: Response): string | null {
  for (const candidate of [
    extractString(body, "request_id"),
    response.headers.get("x-request-id"),
  ]) {
    if (candidate && REQUEST_ID_PATTERN.test(candidate.trim())) return candidate.trim();
  }
  return null;
}

/** `Retry-After` jako liczba sekund albo data HTTP; `null`, gdy brak lub nieczytelny. */
export function parseRetryAfter(value: string | null, now: number = Date.now()): number | null {
  if (!value) return null;
  const trimmed = value.trim();
  if (/^\d+$/.test(trimmed)) return Number.parseInt(trimmed, 10);
  // Data HTTP zawiera nazwy dni i miesięcy; liczby z innymi znakami (np. „-5”) nie są poprawnym czasem.
  if (!/[A-Za-z]/.test(trimmed)) return null;
  const date = Date.parse(trimmed);
  if (Number.isNaN(date)) return null;
  return Math.max(0, Math.ceil((date - now) / 1000));
}

/** Komunikat 429 z odliczaniem; używany przez `api.ts` i hook (aktualizacja co sekundę). */
export function rateLimitMessage(retryAfterSeconds: number | null): string {
  if (retryAfterSeconds === null) {
    return "Zbyt wiele żądań. Spróbuj ponownie za chwilę.";
  }
  return retryAfterSeconds > 0
    ? `Zbyt wiele żądań. Spróbuj ponownie za ${retryAfterSeconds} s.`
    : "Limit żądań został odnowiony — możesz ponowić próbę.";
}

/**
 * Dopisuje kod zgłoszenia do komunikatu błędu serwera. Komunikaty 5xx nie zachęcają do ponawiania:
 * żądanie zwykle padnie ponownie i zużyje limit.
 */
function withRequestId(message: string, requestId: string | null): string {
  return requestId ? `${message} Kod zgłoszenia: ${requestId}.` : message;
}

function messageForStatus(
  status: number,
  detail: string | null,
  meta: ApiErrorDetails = {},
): string {
  const suffix = detail ? ` ${detail}` : "";
  const requestId = meta.requestId ?? null;

  if (status === 0) {
    return "Nie udało się połączyć z usługą. Sprawdź połączenie i spróbuj ponownie.";
  }
  if (status === 422) {
    return `Nieprawidłowe dane wejściowe.${suffix}`;
  }
  if (status === 404) {
    return `Nie znaleziono działki lub adresu.${suffix}`;
  }
  if (status === 429) {
    return rateLimitMessage(meta.retryAfterSeconds ?? null);
  }
  if (meta.code === "PERSISTENCE_FAILED") {
    return withRequestId("Nie udało się zapisać wyniku analizy.", requestId);
  }
  if (status === 502) {
    return withRequestId(
      "Zewnętrzne źródło danych zwróciło odpowiedź, której nie da się odczytać.",
      requestId,
    );
  }
  if (status === 503 || status === 504) {
    return withRequestId(`Usługa analizy jest chwilowo niedostępna.${suffix}`, requestId);
  }
  if (status >= 500) {
    // Treść błędu serwera jest ogólna i dla użytkownika bezużyteczna — liczy się kod zgłoszenia.
    return withRequestId("Błąd po stronie serwera.", requestId);
  }

  return `Nie udało się wykonać żądania.${suffix}`;
}

function buildHttpError(response: Response, body: unknown): ApiError {
  const details: ApiErrorDetails = {
    code: extractString(body, "error"),
    requestId: extractRequestId(body, response),
    retryAfterSeconds:
      response.status === 429 ? parseRetryAfter(response.headers.get("retry-after")) : null,
  };
  return new ApiError(
    response.status,
    messageForStatus(response.status, extractDetail(body), details),
    details,
  );
}

async function requestJsonWithStatus<T>(
  url: string,
  options: RequestOptions,
): Promise<{ status: number; body: T }> {
  let response: Response;

  try {
    response = await fetch(url, options);
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error;
    }
    // Odpowiedzi 5xx mają nagłówki CORS (AU-003), więc odrzucony `fetch` oznacza naprawdę brak sieci.
    throw new ApiError(0, messageForStatus(0, null));
  }

  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    if (response.ok) {
      throw new ApiError(
        response.status,
        "Serwer zwrócił odpowiedź w nieprawidłowym formacie.",
      );
    }
  }

  if (!response.ok) {
    throw buildHttpError(response, body);
  }

  return { status: response.status, body: body as T };
}

async function requestJson<T>(url: string, options: RequestOptions): Promise<T> {
  return (await requestJsonWithStatus<T>(url, options)).body;
}

/** Tyle kolejnych nieudanych odczytów stanu zadania (sieć, 5xx) znosimy, zanim uznamy analizę za przerwaną. */
const JOB_POLL_MAX_TRANSIENT_FAILURES = 4;
const JOB_POLL_FAST_MS = 500;
const JOB_POLL_SLOW_MS = 1000;
const JOB_POLL_FAST_WINDOW_MS = 10_000;

function delay(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException("Aborted", "AbortError"));
      return;
    }
    const onAbort = () => {
      window.clearTimeout(timer);
      reject(new DOMException("Aborted", "AbortError"));
    };
    const timer = window.setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

function jobFailure(error: AnalysisJobError | null): ApiError {
  if (!error) {
    return new ApiError(500, messageForStatus(500, null));
  }
  const details: ApiErrorDetails = { code: error.error, requestId: error.request_id ?? null };
  return new ApiError(error.http_status, messageForStatus(error.http_status, error.detail, details), details);
}

/** Anulowanie na serwerze po przerwaniu przez użytkownika (nowa analiza, „Anuluj”); błędy sieci nie mają znaczenia. */
function cancelJob(accepted: AnalysisJobAccepted): void {
  void fetch(`${getApiBaseUrl()}${accepted.status_url}`, {
    method: "DELETE",
    headers: analysisTokenHeader(accepted.access_token),
    keepalive: true,
  }).catch(() => undefined);
}

/**
 * Śledzi zadanie z odpowiedzi 202 (`GET /analyze/jobs/{id}` z ETagiem — 304 nie przesyła niezmienionych wyników cząstkowych)
 * aż do stanu końcowego i zwraca pełny wynik albo rzuca `ApiError` z kodem i statusem takim jak analiza synchroniczna.
 * Przerwanie (`signal`) anuluje zadanie na serwerze. Interfejs używa pollingu, a nie SSE: `EventSource` nie ustawia nagłówka
 * z tokenem, a token w adresie trafiałby do logów dostępu.
 */
async function followAnalysisJob(
  accepted: AnalysisJobAccepted,
  options: AnalyzeOptions,
): Promise<AnalyzeResponse> {
  const url = `${getApiBaseUrl()}${accepted.status_url}`;
  const startedAt = Date.now();
  let etag: string | null = null;
  let transientFailures = 0;

  try {
    for (;;) {
      const elapsed = Date.now() - startedAt;
      await delay(
        options.pollIntervalMs ?? (elapsed < JOB_POLL_FAST_WINDOW_MS ? JOB_POLL_FAST_MS : JOB_POLL_SLOW_MS),
        options.signal,
      );

      let response: Response;
      try {
        response = await fetch(url, {
          method: "GET",
          headers: {
            Accept: "application/json",
            ...analysisTokenHeader(accepted.access_token),
            ...(etag ? { "If-None-Match": etag } : {}),
          },
          signal: options.signal,
        });
      } catch (error) {
        if (error instanceof DOMException && error.name === "AbortError") throw error;
        transientFailures += 1;
        if (transientFailures >= JOB_POLL_MAX_TRANSIENT_FAILURES) {
          throw new ApiError(0, messageForStatus(0, null));
        }
        continue;
      }

      if (response.status === 304) {
        transientFailures = 0;
        continue;
      }

      let body: unknown = null;
      try {
        body = await response.json();
      } catch {
        // Poniżej: odpowiedź bez JSON jest błędem formatu (albo błędem HTTP bez treści).
      }

      if (response.status === 429 || response.status >= 500) {
        transientFailures += 1;
        if (transientFailures >= JOB_POLL_MAX_TRANSIENT_FAILURES) {
          throw buildHttpError(response, body);
        }
        if (response.status === 429) {
          const wait = parseRetryAfter(response.headers.get("retry-after"));
          await delay(Math.min(Math.max(wait ?? 1, 1), 10) * 1000, options.signal);
        }
        continue;
      }
      if (!response.ok) {
        throw buildHttpError(response, body);
      }
      if (body === null || typeof body !== "object") {
        throw new ApiError(response.status, "Serwer zwrócił odpowiedź w nieprawidłowym formacie.");
      }

      transientFailures = 0;
      etag = response.headers.get("etag");
      const job = body as AnalysisJobStatus;
      options.onProgress?.(job);

      if (job.status === "succeeded") {
        if (!job.result) {
          throw jobFailure(
            job.error ?? { error: "ANALYSIS_EXPIRED", detail: "Wynik analizy wygasł.", http_status: 404 },
          );
        }
        return job.result;
      }
      if (job.status === "failed") {
        throw jobFailure(job.error);
      }
      if (job.status === "cancelled") {
        throw new ApiError(409, "Analiza została anulowana.", { code: "ANALYSIS_CANCELLED" });
      }
    }
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      cancelJob(accepted);
    }
    throw error;
  }
}

/**
 * Uruchamia analizę. Serwer odpowiada 200 (gotowy wynik z cache) albo 202 (zadanie w kolejce) — w drugim przypadku
 * funkcja czeka na wynik, zgłaszając postęp per sekcja przez `onProgress`, więc wywołujący dostaje zawsze `AnalyzeResponse`.
 */
export async function analyzeParcel(
  payload: AnalyzeRequest,
  options: AnalyzeOptions = {},
): Promise<AnalyzeResponse> {
  const forceRefreshQuery =
    options.forceRefresh === undefined
      ? ""
      : `?force_refresh=${String(options.forceRefresh)}`;

  const { status, body } = await requestJsonWithStatus<AnalyzeResponse | AnalysisJobAccepted>(
    `${getApiBaseUrl()}/analyze${forceRefreshQuery}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: options.signal,
    },
  );
  if (status === 202) {
    return followAnalysisJob(body as AnalysisJobAccepted, options);
  }
  return body as AnalyzeResponse;
}


export async function resumeAnalysis(
  payload: AnalyzeResumeRequest,
  options: { signal?: AbortSignal } = {},
): Promise<AnalyzeResponse> {
  return requestJson<AnalyzeResponse>(`${getApiBaseUrl()}/analyze/resume`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal: options.signal,
  });
}

const OVERLAY_SOURCE_KEYS: readonly PreviewSourceKey[] = ["mpzp", "pog", "kiut"];

export async function getPreviewSources(
  options: { signal?: AbortSignal } = {},
): Promise<PreviewSource[]> {
  const sources = await requestJson<Array<Omit<PreviewSource, "source_key" | "kind"> & { source_key: string; kind?: string }>>(
    `${getApiBaseUrl()}/api/v1/map/preview-sources`,
    {
      method: "GET",
      signal: options.signal,
    },
  );
  // Rejestr zawiera też podkład ortofotomapy (`kind: "basemap"`, AU-305) — obsługuje go przełącznik podkładów, a nie
  // lista nakładek. Nieznany klucz jest pomijany, żeby nowe źródło backendu nie psuło panelu warstw.
  return sources.filter(
    (source): source is PreviewSource =>
      source.kind !== "basemap" && OVERLAY_SOURCE_KEYS.includes(source.source_key as PreviewSourceKey),
  );
}

/**
 * Metadane bieżącego stanu krajowego POG (BK-401, ADR-026) z URL-ami kafli przypiętymi do `state_id`. Zwraca `null`,
 * gdy backend nie ma lokalnych danych POG (404) — to brak zaimportowanych gmin, a nie brak planów ogólnych.
 */
export async function getCurrentPogTileState(
  options: { signal?: AbortSignal } = {},
): Promise<PogTileState | null> {
  try {
    return await requestJson<PogTileState>(`${getApiBaseUrl()}/api/v1/map/pog/state`, {
      method: "GET",
      signal: options.signal,
    });
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

/**
 * Pokrycie krajowe POG (issue 301): które gminy są zaimportowane (data, wersja) i które mają plan w RU bez importu.
 * Filtry są opcjonalne i wykonywane po stronie serwera.
 */
export async function getPogCoverage(
  options: {
    status?: PogCommuneStatus;
    q?: string;
    voivodeship?: string;
    signal?: AbortSignal;
  } = {},
): Promise<PogCoverage> {
  const parameters = new URLSearchParams();
  if (options.status) parameters.set("status", options.status);
  if (options.q?.trim()) parameters.set("q", options.q.trim());
  if (options.voivodeship) parameters.set("voivodeship", options.voivodeship);
  const query = parameters.toString();
  return requestJson<PogCoverage>(
    `${getApiBaseUrl()}/api/v1/coverage/pog${query ? `?${query}` : ""}`,
    { method: "GET", signal: options.signal },
  );
}

/** Stan jednej gminy po kodzie TERC (6 cyfr): zaimportowana, plan w RU, brak aktu w wykazie RU albo nieustalone. */
export async function getPogCommuneState(
  terc: string,
  options: { signal?: AbortSignal } = {},
): Promise<PogCommuneLookup> {
  return requestJson<PogCommuneLookup>(
    `${getApiBaseUrl()}/api/v1/coverage/pog/commune/${encodeURIComponent(terc.trim())}`,
    { method: "GET", signal: options.signal },
  );
}

/**
 * Szczegóły obiektu POG, których kafel MVT nie mieści (BK-404) — przypięte do
 * stanu krajowego, z którego pochodzi kliknięta cecha. Identyfikator APP zawiera
 * ukośniki, więc jest kodowany jako jeden segment ścieżki.
 */
export async function getPogFeatureDetails(
  stateId: number,
  featureId: string,
  options: { signal?: AbortSignal } = {},
): Promise<PogFeatureDetails> {
  return requestJson<PogFeatureDetails>(
    `${getApiBaseUrl()}/api/v1/map/pog/states/${stateId}/features/${encodeURIComponent(featureId)}`,
    { method: "GET", signal: options.signal },
  );
}

/**
 * Gotowy agregat powierzchniowy stref aktu albo gminy (BK-405) policzony przy
 * imporcie. Zwraca `null`, gdy agregatu nie ma (404) — np. dane sprzed BK-405 albo wycofany akt — co nie oznacza
 * braku stref ani planu.
 */
export async function getPogAreaSummary(
  stateId: number,
  scope: PogAreaSummaryScope,
  options: { signal?: AbortSignal } = {},
): Promise<PogAreaSummary | null> {
  const parameters = new URLSearchParams(
    "actId" in scope
      ? { act_id: scope.actId }
      : { teryt: scope.teryt, edition: scope.edition },
  );
  try {
    return await requestJson<PogAreaSummary>(
      `${getApiBaseUrl()}/api/v1/map/pog/states/${stateId}/summary?${parameters.toString()}`,
      { method: "GET", signal: options.signal },
    );
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

/** Nagłówek tokenu analizy (AU-012): w przeciwieństwie do `?access_token=` nie trafia do logów ani do `Referer`. */
export const ANALYSIS_TOKEN_HEADER = "X-Analysis-Token";

function analysisTokenHeader(accessToken?: string | null): Record<string, string> {
  return accessToken ? { [ANALYSIS_TOKEN_HEADER]: accessToken } : {};
}

/**
 * Wydaje krótkotrwały link do raportu PDF i pakietu audytowego (`POST /analyze/{id}/links`, AU-012).
 * `download` — 15 min, `share` — 30 dni (nigdy dłużej niż token użyty do wydania). Ścieżki z tokenem
 * rozwiąż przez `getApiResourceUrl`.
 */
export async function createAnalysisLinks(
  analysisId: number,
  accessToken: string,
  options: { purpose?: AnalysisLinkPurpose; signal?: AbortSignal } = {},
): Promise<AnalysisLinks> {
  return requestJson<AnalysisLinks>(`${getApiBaseUrl()}/analyze/${analysisId}/links`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...analysisTokenHeader(accessToken) },
    body: JSON.stringify({ purpose: options.purpose ?? "download" }),
    signal: options.signal,
  });
}

export const SNAPSHOT_HASH_HEADER = "X-Snapshot-SHA256";

/** Komunikat dla linku do zapisanej analizy; jednolite 403 nie zdradza, czy analiza istnieje. */
export const SAVED_ANALYSIS_DENIED_MESSAGE =
  "Ten link jest nieprawidłowy albo wygasł. Poproś autora o nowy link albo uruchom analizę ponownie.";
export const SAVED_ANALYSIS_EXPIRED_MESSAGE =
  "Ta analiza wygasła i została usunięta zgodnie z polityką retencji danych. Uruchom analizę ponownie.";

export type SavedAnalysis = { result: AnalyzeResponse; snapshotHash: string | null };

/**
 * Odczytuje zapisaną analizę (`GET /analyze/{id}`, #332) wyłącznie ze snapshotu — bez ponownej analizy. Token idzie
 * w nagłówku (nie w adresie), więc nie trafia do logów ani do `Referer`.
 */
export async function getSavedAnalysis(
  analysisId: number,
  accessToken: string,
  options: { signal?: AbortSignal } = {},
): Promise<SavedAnalysis> {
  let response: Response;
  try {
    response = await fetch(`${getApiBaseUrl()}/analyze/${analysisId}`, {
      method: "GET",
      headers: { Accept: "application/json", ...analysisTokenHeader(accessToken) },
      signal: options.signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(0, messageForStatus(0, null));
  }

  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    // Brak JSON: błąd HTTP mapowany niżej, odpowiedź 200 odrzucana jako nieprawidłowa.
  }

  if (!response.ok) {
    const failure = buildHttpError(response, body);
    if (response.status === 403) {
      throw new ApiError(403, SAVED_ANALYSIS_DENIED_MESSAGE, failure);
    }
    if (response.status === 404) {
      throw new ApiError(
        404,
        failure.code === "ANALYSIS_EXPIRED"
          ? SAVED_ANALYSIS_EXPIRED_MESSAGE
          : "Nie znaleziono zapisanej analizy. Uruchom analizę ponownie.",
        failure,
      );
    }
    throw failure;
  }
  if (!body || typeof body !== "object") {
    throw new ApiError(response.status, "Serwer zwrócił odpowiedź w nieprawidłowym formacie.");
  }
  return {
    result: body as AnalyzeResponse,
    snapshotHash: response.headers.get(SNAPSHOT_HASH_HEADER),
  };
}

async function fetchAnalysisPdf(
  path: string,
  documentLabel: string,
  analysisId: number,
  options: { accessToken?: string | null; signal?: AbortSignal } = {},
): Promise<Blob> {
  let response: Response;

  try {
    response = await fetch(`${getApiBaseUrl()}/report/${analysisId}${path}`, {
      method: "GET",
      headers: { Accept: "application/pdf", ...analysisTokenHeader(options.accessToken) },
      signal: options.signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error;
    }
    throw new ApiError(
      0,
      "Nie udało się połączyć z usługą raportów. Spróbuj ponownie.",
    );
  }

  if (!response.ok) {
    let body: unknown = null;
    try {
      body = await response.json();
    } catch {
      // Błąd HTTP bez JSON nadal mapujemy na bezpieczny komunikat poniżej.
    }
    const detail = extractDetail(body);
    const failure = buildHttpError(response, body);
    const message =
      response.status === 404
        ? `Nie znaleziono zapisanej analizy.${detail ? ` ${detail}` : ""}`
        : response.status === 403
          ? `Dostęp do ${documentLabel} tej analizy wygasł lub jest nieprawidłowy. Uruchom analizę ponownie.`
          : response.status === 429
            ? "Zbyt wiele żądań raportu. Spróbuj ponownie za chwilę."
            : response.status >= 500
              ? withRequestId(`Nie udało się wygenerować ${documentLabel} PDF.`, failure.requestId)
              : `Nie udało się wygenerować ${documentLabel} PDF.${detail ? ` ${detail}` : ""}`;
    throw new ApiError(response.status, message, failure);
  }

  const contentType = response.headers.get("content-type")?.toLowerCase() ?? "";
  if (!contentType.includes("application/pdf")) {
    throw new ApiError(
      response.status,
      "Serwer zwrócił raport w nieprawidłowym formacie.",
    );
  }

  const blob = await response.blob();
  const signature = new Uint8Array(await blob.slice(0, 4).arrayBuffer());
  if (
    blob.size === 0 ||
    signature.length !== 4 ||
    signature[0] !== 0x25 ||
    signature[1] !== 0x50 ||
    signature[2] !== 0x44 ||
    signature[3] !== 0x46
  ) {
    throw new ApiError(
      response.status,
      "Wygenerowany plik nie jest prawidłowym dokumentem PDF.",
    );
  }

  return blob;
}

export async function getAnalysisReport(
  analysisId: number,
  options: { accessToken?: string | null; signal?: AbortSignal } = {},
): Promise<Blob> {
  return fetchAnalysisPdf("", "raportu", analysisId, options);
}

/** Załącznik techniczny (#334): rejestr źródeł, provenance map i mapowanie pól API — osobny PDF z tego samego snapshotu. */
export async function getAnalysisAnnex(
  analysisId: number,
  options: { accessToken?: string | null; signal?: AbortSignal } = {},
): Promise<Blob> {
  return fetchAnalysisPdf("/annex", "załącznika technicznego", analysisId, options);
}

export type AuditPackageDownload = {
  blob: Blob;
  /** SHA-256 całej paczki podany przez serwer poza archiwum (nagłówek). */
  sha256: string | null;
  exporterVersion: string | null;
};

async function sha256Hex(blob: Blob): Promise<string | null> {
  const subtle = globalThis.crypto?.subtle;
  if (!subtle) return null;
  const digest = await subtle.digest("SHA-256", await blob.arrayBuffer());
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

/**
 * Pobiera pakiet audytowy zapisanej analizy (BK-505): ZIP z analysis.json,
 * sources.json, GeoJSON, README i manifestem SHA-256. Suma paczki z nagłówka jest
 * porównywana z sumą pobranych bajtów, gdy przeglądarka udostępnia SubtleCrypto.
 */
export async function getAnalysisAuditPackage(
  analysisId: number,
  options: { accessToken?: string | null; signal?: AbortSignal } = {},
): Promise<AuditPackageDownload> {
  let response: Response;

  try {
    response = await fetch(`${getApiBaseUrl()}/report/${analysisId}/audit.zip`, {
      method: "GET",
      headers: { Accept: "application/zip", ...analysisTokenHeader(options.accessToken) },
      signal: options.signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error;
    }
    throw new ApiError(
      0,
      "Nie udało się połączyć z usługą pakietów audytowych. Spróbuj ponownie.",
    );
  }

  if (!response.ok) {
    let body: unknown = null;
    try {
      body = await response.json();
    } catch {
      // Błąd HTTP bez JSON nadal mapujemy na bezpieczny komunikat poniżej.
    }
    const detail = extractDetail(body);
    const failure = buildHttpError(response, body);
    const message =
      response.status === 404
        ? `Nie znaleziono zapisanej analizy.${detail ? ` ${detail}` : ""}`
        : response.status === 403
          ? "Dostęp do pakietu audytowego tej analizy wygasł lub jest nieprawidłowy. Uruchom analizę ponownie."
          : response.status === 413
            ? "Pakiet audytowy tej analizy przekracza dopuszczalny rozmiar."
            : response.status === 429
              ? "Zbyt wiele żądań pakietu. Spróbuj ponownie za chwilę."
              : response.status >= 500
                ? withRequestId("Nie udało się przygotować pakietu audytowego.", failure.requestId)
                : `Nie udało się przygotować pakietu audytowego.${detail ? ` ${detail}` : ""}`;
    throw new ApiError(response.status, message, failure);
  }

  const contentType = response.headers.get("content-type")?.toLowerCase() ?? "";
  if (!contentType.includes("application/zip")) {
    throw new ApiError(
      response.status,
      "Serwer zwrócił pakiet audytowy w nieprawidłowym formacie.",
    );
  }

  const blob = await response.blob();
  const signature = new Uint8Array(await blob.slice(0, 4).arrayBuffer());
  if (
    blob.size === 0 ||
    signature.length !== 4 ||
    signature[0] !== 0x50 ||
    signature[1] !== 0x4b ||
    signature[2] !== 0x03 ||
    signature[3] !== 0x04
  ) {
    throw new ApiError(
      response.status,
      "Pobrany plik nie jest prawidłowym archiwum ZIP.",
    );
  }

  const declared = response.headers.get("x-audit-package-sha256")?.toLowerCase() ?? null;
  const actual = await sha256Hex(blob);
  if (declared && actual && declared !== actual) {
    throw new ApiError(
      response.status,
      "Suma SHA-256 pobranego pakietu różni się od sumy podanej przez serwer — pobierz pakiet ponownie.",
    );
  }
  return {
    blob,
    sha256: declared ?? actual,
    exporterVersion: response.headers.get("x-audit-exporter-version"),
  };
}

export async function getAddressSuggestions(
  query: string,
  options: { signal?: AbortSignal } = {},
): Promise<GeocodeResponse> {
  const parameters = new URLSearchParams({ q: query });
  return requestJson<GeocodeResponse>(
    `${getApiBaseUrl()}/geocode/suggest?${parameters.toString()}`,
    {
      method: "GET",
      signal: options.signal,
    },
  );
}

/**
 * Wyszukiwarka adresów (Faza 11.1). Zwraca wyniki z punktem GeoJSON w WGS84 i
 * stabilnym identyfikatorem, dzięki czemu analiza używa dokładnie wybranej
 * sugestii zamiast ponownego geokodowania tekstu.
 */
export async function searchAddresses(
  query: string,
  options: {
    signal?: AbortSignal;
    limit?: number;
    bias?: { lon: number; lat: number };
    bbox?: [number, number, number, number];
  } = {},
): Promise<AddressSearchResponse> {
  const parameters = new URLSearchParams({ q: query });
  if (options.limit !== undefined) {
    parameters.set("limit", String(options.limit));
  }
  if (options.bias) {
    parameters.set("bias_lon", String(options.bias.lon));
    parameters.set("bias_lat", String(options.bias.lat));
  }
  if (options.bbox) {
    parameters.set("bbox", options.bbox.join(","));
  }
  return requestJson<AddressSearchResponse>(
    `${getApiBaseUrl()}/api/v1/search/addresses?${parameters.toString()}`,
    {
      method: "GET",
      signal: options.signal,
    },
  );
}

export function getCoverage(options: { signal?: AbortSignal } = {}): Promise<import("@/lib/types").CoverageResponse> {
  return requestJson<import("@/lib/types").CoverageResponse>(`${getApiBaseUrl()}/api/v1/coverage`, { method: "GET", signal: options.signal });
}

export function requestPogImport(terc: string): Promise<{ status: string; detail: string }> {
  return requestJson<{ status: string; detail: string }>(`${getApiBaseUrl()}/api/v1/coverage/pog/commune/${encodeURIComponent(terc)}/import`, { method: "POST" });
}

export function getAddressIndexStatus(signal?: AbortSignal): Promise<import("./types").AddressIndexStatus> {
  return requestJson<import("./types").AddressIndexStatus>(
    `${getApiBaseUrl()}/api/v1/search/addresses/status`, { signal },
  );
}

export function getUnitIndexStatus(signal?: AbortSignal): Promise<import("./types").UnitIndexStatus> {
  return requestJson<import("./types").UnitIndexStatus>(`${getApiBaseUrl()}/api/v1/search/units/status`, { signal });
}

export function searchUnits(query: string, signal?: AbortSignal): Promise<import("./types").UnitSearchResponse> {
  const parameters = new URLSearchParams({ q: query, limit: "10" });
  return requestJson<import("./types").UnitSearchResponse>(
    `${getApiBaseUrl()}/api/v1/search/units?${parameters.toString()}`,
    { method: "GET", signal },
  );
}

export function listUnitObreby(unitCode: string, signal?: AbortSignal): Promise<import("./types").ObrebListResponse> {
  return requestJson<import("./types").ObrebListResponse>(
    `${getApiBaseUrl()}/api/v1/search/units/${encodeURIComponent(unitCode)}/obreby`,
    { method: "GET", signal },
  );
}

/** Składa `TERYT_obręb.numer` i potwierdza go w ULDK; brak działki to odpowiedź `no_match` z numerami z sąsiedztwa. */
export function verifyParcelByUnit(
  obrebCode: string,
  number: string,
  signal?: AbortSignal,
): Promise<import("./types").ParcelByUnitResponse> {
  const parameters = new URLSearchParams({ obreb: obrebCode, number });
  return requestJson<import("./types").ParcelByUnitResponse>(
    `${getApiBaseUrl()}/api/v1/search/parcels/by-unit?${parameters.toString()}`,
    { method: "GET", signal },
  );
}

/**
 * Działka w położeniu z przeglądarki. Współrzędne idą wyłącznie w ciele POST (nie w adresie URL, który trafia do logów
 * dostępu); funkcja ich nie zapamiętuje.
 */
export function locateParcel(
  position: { lat: number; lon: number; accuracyM?: number | null },
  signal?: AbortSignal,
): Promise<import("./types").LocateParcelResponse> {
  return requestJson<import("./types").LocateParcelResponse>(`${getApiBaseUrl()}/api/v1/search/parcels/locate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ lat: position.lat, lon: position.lon, accuracy_m: position.accuracyM ?? null }),
    signal,
  });
}

export function requestBdotImport(powiat: string): Promise<{ job_id: number; status: string; detail: string }> {
  return requestJson(`${getApiBaseUrl()}/api/v1/coverage/bdot10k/county/${encodeURIComponent(powiat)}/import`, { method: "POST" });
}


export type ExportDownload = {
  blob: Blob;
  filename: string;
  /** SHA-256 bajtów pliku z nagłówka `X-Export-SHA256`; null, gdy serwer go nie podał. */
  sha256: string | null;
};

const EXPORT_CONTENT_TYPES: Record<string, string> = {
  gpx: "application/gpx+xml",
  kml: "application/vnd.google-earth.kml+xml",
  csv: "text/csv",
  txt: "text/plain",
  geojson: "application/geo+json",
};

/** Adres pliku do pobrania (bez tokenu — token idzie nagłówkiem `X-Analysis-Token`). */
export function getAnalysisExportPath(
  analysisId: number,
  format: import("@/lib/types").ExportFormat,
  crs: import("@/lib/types").ExportCrs,
): string {
  return `/analyze/${analysisId}/export/${format}?crs=${crs}`;
}

/**
 * Pobiera plik z obrysem i numerowanymi wierzchołkami zapisanej analizy (AU-210): GPX, CSV, TXT, KML albo GeoJSON,
 * w EPSG:4326 lub 2180 (GPX i KML tylko w 4326). Plik powstaje ze snapshotu — bez odpytywania źródeł.
 */
export async function getAnalysisExport(
  analysisId: number,
  format: import("@/lib/types").ExportFormat,
  crs: import("@/lib/types").ExportCrs,
  options: { accessToken?: string | null; signal?: AbortSignal } = {},
): Promise<ExportDownload> {
  let response: Response;
  try {
    response = await fetch(`${getApiBaseUrl()}${getAnalysisExportPath(analysisId, format, crs)}`, {
      method: "GET",
      headers: { Accept: EXPORT_CONTENT_TYPES[format], ...analysisTokenHeader(options.accessToken) },
      signal: options.signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(0, "Nie udało się połączyć z usługą plików. Spróbuj ponownie.");
  }

  if (!response.ok) {
    let body: unknown = null;
    try {
      body = await response.json();
    } catch {
      // Błąd HTTP bez JSON mapujemy na bezpieczny komunikat poniżej.
    }
    const detail = extractDetail(body);
    const failure = buildHttpError(response, body);
    const message =
      response.status === 404
        ? "Nie znaleziono zapisanej analizy."
        : response.status === 403
          ? "Dostęp do plików tej analizy wygasł lub jest nieprawidłowy. Uruchom analizę ponownie."
          : response.status === 422
            ? `Ten format nie jest dostępny w wybranym układzie.${detail ? ` ${detail}` : ""}`
            : response.status === 429
              ? "Zbyt wiele żądań plików. Spróbuj ponownie za chwilę."
              : response.status >= 500
                ? withRequestId("Nie udało się przygotować pliku.", failure.requestId)
                : `Nie udało się przygotować pliku.${detail ? ` ${detail}` : ""}`;
    throw new ApiError(response.status, message, failure);
  }

  const blob = await response.blob();
  if (blob.size === 0) {
    throw new ApiError(response.status, "Serwer zwrócił pusty plik.");
  }
  const declared = response.headers.get("x-export-sha256")?.toLowerCase() ?? null;
  const actual = await sha256Hex(blob);
  if (declared && actual && declared !== actual) {
    throw new ApiError(
      response.status,
      "Suma SHA-256 pobranego pliku różni się od sumy podanej przez serwer — pobierz plik ponownie.",
    );
  }
  const disposition = response.headers.get("content-disposition") ?? "";
  const match = /filename="([^"]+)"/.exec(disposition);
  return {
    blob,
    filename: match?.[1] ?? `analiza_${analysisId}_obrys_punkty_${crs}.${format}`,
    sha256: declared ?? actual,
  };
}
