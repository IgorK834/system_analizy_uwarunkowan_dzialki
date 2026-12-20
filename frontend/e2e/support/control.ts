// Klient API sterującego backendu E2E (`backend/tests/e2e_server.py`, port 9000): reset, awarie źródeł, lista naruszeń
// (żądań spoza zamrożonego zbioru), odczyt wierszy PostGIS i tekst PDF. Wywołania idą z procesu testów, nie z przeglądarki.
export const CONTROL_URL = process.env.E2E_CONTROL_URL ?? "http://localhost:9000";
export const API_URL = process.env.E2E_API_URL ?? "http://localhost:8000";

async function control<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${CONTROL_URL}${path}`, init);
  if (!response.ok) {
    throw new Error(`API sterujące ${path}: HTTP ${response.status} ${await response.text()}`);
  }
  return (await response.json()) as T;
}

export type DbAnalysis = {
  id: number;
  status: string;
  parcel_identifier: string;
  teryt: string | null;
  area_sqm: number | null;
  zone_symbols: string[];
  source_ids: string[];
};

export type DbReviewEvent = {
  value_id: number;
  actor: string;
  action: string;
  from_status: string;
  to_status: string;
  reason: string;
  correction: Record<string, unknown> | null;
  parameter_name: string;
};

/** Klucz recenzenta stosu E2E (`ADMIN_API_KEYS` w docker-compose.e2e.yml); nie działa nigdzie poza tym stosem. */
export const REVIEW_KEY = "e2e-review-key";

export const controlApi = {
  waitUntilReady: async (timeoutMs = 60_000): Promise<void> => {
    const deadline = Date.now() + timeoutMs;
    for (;;) {
      try {
        await control("/__e2e/health");
        return;
      } catch (error) {
        if (Date.now() > deadline) throw error;
        await new Promise((resolve) => setTimeout(resolve, 500));
      }
    }
  },
  reset: () => control<{ status: string }>("/__e2e/reset", { method: "POST" }),
  setFault: (source: string, scenario: string) =>
    control<{ route: string }>("/__e2e/faults", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ source, scenario }),
    }),
  calls: () => control<Record<string, number>>("/__e2e/calls"),
  violations: async () => (await control<{ violations: string[] }>("/__e2e/violations")).violations,
  clearViolations: () => control<{ cleared: number }>("/__e2e/violations", { method: "DELETE" }),
  probe: (url: string) =>
    control<{ status: number | null }>("/__e2e/probe", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ url }),
    }),
  seedMpzpReview: () => control<{ act_key: string; values: number }>("/__e2e/mpzp-review/seed", { method: "POST" }),
  mpzpReviewEvents: async () => (await control<{ events: DbReviewEvent[] }>("/__e2e/mpzp-review/events")).events,
  dbAnalysis: (id: number) => control<DbAnalysis>(`/__e2e/db/analysis/${id}`),
  pdfText: (pdf: Buffer) =>
    control<{ pages: number; text: string }>("/__e2e/pdf-text", {
      method: "POST",
      headers: { "content-type": "application/pdf" },
      body: new Uint8Array(pdf),
    }),
};

/** Identyfikatory działek z zamrożonym zestawem odpowiedzi (patrz docs/operations/e2e.md). */
export const PARCELS = {
  /** Kraków, Stare Miasto: akt MPZP z KIMPZP, strefa KP.1, dokument uchwały. */
  krakow: "126105_9.0001.580/4",
  /** Warszawa, Śródmieście: lokalny wektor MPZP z dwiema strefami (1MN, 2U). */
  warszawaMultiZone: "146510_8.0502.1/3",
  /** Gmina bez wektora stref MPZP: analiza czeka na ręczny symbol. */
  manualZone: "141801_4.0701.23/7",
  /** ULDK: realna odpowiedź „brak wyników”. */
  missing: "141801_4.0701.9999/9",
  /** ULDK: HTTP 503. */
  upstreamDown: "246101_1.0056.503/1",
} as const;
