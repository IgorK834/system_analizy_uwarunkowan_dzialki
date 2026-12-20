import { getApiResourceUrl } from "@/lib/config";

/** Panel operacyjny importów (BK-806): klucz administracyjny jest wysyłany wyłącznie w nagłówku i nie jest nigdzie zapisywany. */
export interface ReleaseSummary {
  id: number;
  stage: "pilot" | "region" | "national";
  status: string;
  is_active: boolean;
  complete: boolean;
  expected: number;
  succeeded: number;
  coverage_pct: number;
  manifest_sha256: string;
  note: string | null;
  created_at: string;
  previous_id: number | null;
}

export interface ImportDashboard {
  source: string;
  generated_at: string;
  expected_partitions: number;
  status_counts: Record<string, number>;
  coverage: { succeeded: number; expected: number; pct: number };
  freshness: {
    last_success_at: string | null;
    oldest_partition_success_at: string | null;
    lag_seconds: number | null;
    stale: boolean;
    refresh_interval_seconds: number;
  };
  failed_runs: { total: number; partitions_failing: number; top_errors: Array<{ code: string; count: number }> };
  counts: { items_total: number; bytes_total: number };
  active_release: ReleaseSummary | null;
  last_release: ReleaseSummary | null;
  releases: ReleaseSummary[];
  failing_partitions: Array<{
    teryt: string;
    status: string;
    error_code: string | null;
    consecutive_failures: number;
    next_attempt_at: string | null;
  }>;
  alerts: Array<{
    key: string;
    state: string;
    emit_count: number;
    last_emitted_at: string | null;
    /** Ostatnia obserwacja, która wywołała alert (np. pokrycie, liczba partycji z błędem); `null` dla starszych zapisów. */
    detail?: Record<string, unknown> | null;
  }>;
}

export class OperationsError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

/** Zamienia odpowiedź błędu (401/403 albo inna niepoprawna) na `OperationsError`; poprawna odpowiedź przechodzi bez zmian. */
export async function assertAdminResponse(response: Response): Promise<void> {
  if (response.status === 401 || response.status === 403) {
    throw new OperationsError("Brak dostępu: klucz administracyjny jest nieprawidłowy albo panel jest wyłączony.", response.status);
  }
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // odpowiedź bez JSON — zostaje kod HTTP
    }
    throw new OperationsError(detail, response.status);
  }
}

/** Żądanie z kluczem w nagłówku `X-Admin-Key` (nigdy w adresie); `init` nie może nadpisać nagłówków klucza. */
export function adminFetch(path: string, adminKey: string, init: RequestInit = {}): Promise<Response> {
  return fetch(getApiResourceUrl(path), {
    ...init,
    cache: "no-store",
    headers: { "X-Admin-Key": adminKey, ...(init.body ? { "Content-Type": "application/json" } : {}) },
  });
}

async function request<T>(path: string, adminKey: string, init: RequestInit = {}): Promise<T> {
  const response = await adminFetch(path, adminKey, init);
  await assertAdminResponse(response);
  return (await response.json()) as T;
}

export function fetchImportDashboard(adminKey: string, source: string): Promise<ImportDashboard> {
  return request<ImportDashboard>(`/api/v1/operations/imports?source=${encodeURIComponent(source)}`, adminKey);
}

export function publishRelease(adminKey: string, source: string, stage: string, note?: string) {
  return request<{ manifest_id: number; active: boolean; complete: boolean; coverage_pct: number; status: string; note: string | null }>(
    "/api/v1/operations/imports/publish",
    adminKey,
    { method: "POST", body: JSON.stringify({ source, stage, note: note || null }) },
  );
}

export function rollbackRelease(adminKey: string, source: string, reason: string) {
  return request<{ active_manifest_id: number; stage: string; complete: boolean }>(
    "/api/v1/operations/imports/rollback",
    adminKey,
    { method: "POST", body: JSON.stringify({ source, reason }) },
  );
}

/** Opóźnienie czytelnie: brak ukończonego importu to „brak”, a nie 0. */
export function formatLag(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "brak ukończonego importu";
  if (seconds < 90) return `${Math.round(seconds)} s`;
  if (seconds < 5400) return `${Math.round(seconds / 60)} min`;
  if (seconds < 172800) return `${(seconds / 3600).toFixed(1).replace(".", ",")} h`;
  return `${(seconds / 86400).toFixed(1).replace(".", ",")} dni`;
}

export function formatBytes(value: number): string {
  if (value < 1024) return `${value} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let size = value / 1024;
  let unit = 0;
  while (size >= 1024 && unit < units.length - 1) {
    size /= 1024;
    unit += 1;
  }
  return `${size.toFixed(1).replace(".", ",")} ${units[unit]}`;
}

export const STAGE_LABELS: Record<ReleaseSummary["stage"], string> = {
  pilot: "pilotaż",
  region: "region",
  national: "kraj",
};

export const RELEASE_STATUS_LABELS: Record<string, string> = {
  active: "aktywne",
  superseded: "zastąpione",
  partial: "niepełne (nieaktywne)",
  rolled_back: "wycofane",
};

/** Krótki opis przyczyny alertu z jego ostatniej obserwacji; pusty, gdy backend nie podał szczegółów. */
export function describeAlertDetail(detail: Record<string, unknown> | null | undefined): string {
  if (!detail) return "";
  const parts: string[] = [];
  const coverage = detail.coverage_pct;
  const expected = detail.expected;
  if (typeof coverage === "number") {
    parts.push(`pokrycie ${coverage.toLocaleString("pl-PL", { maximumFractionDigits: 2 })}%${typeof expected === "number" ? ` z ${expected} partycji` : ""}`);
  }
  const failing = detail.failing_partitions;
  if (typeof failing === "number") parts.push(`partycje z błędem: ${failing}`);
  const codes = detail.error_codes;
  if (Array.isArray(codes) && codes.length > 0) parts.push(`kody: ${codes.join(", ")}`);
  const lastSuccess = detail.last_success_at;
  if (typeof lastSuccess === "string") parts.push(`ostatni sukces ${lastSuccess}`);
  return parts.join("; ");
}
