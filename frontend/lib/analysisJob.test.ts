import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { analyzeParcel, ANALYSIS_TOKEN_HEADER, ApiError } from "@/lib/api";
import type { AnalysisJobAccepted, AnalysisJobStatus } from "@/lib/types";
import { buildAnalyzeResponse } from "@/test/fixtures";

const fetchMock = vi.fn<typeof fetch>();

const JOB_ID = "0b6f3a4e-2f4d-4c6e-9e0a-5d3f4a1b2c3d";
const JOB_URL = `https://api.example.test/analyze/jobs/${JOB_ID}`;

function json(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

const accepted: AnalysisJobAccepted = {
  job_id: JOB_ID,
  status: "queued",
  access_token: "job-token",
  expires_at: "2026-12-20T13:00:00Z",
  status_url: `/analyze/jobs/${JOB_ID}`,
  events_url: `/analyze/jobs/${JOB_ID}/events`,
  created_at: "2026-12-20T12:00:00Z",
};

function job(overrides: Partial<AnalysisJobStatus> = {}): AnalysisJobStatus {
  return {
    job_id: JOB_ID,
    status: "running",
    sections: [
      { key: "parcel", label: "Działka i geometria", status: "done", started_at: null, finished_at: null },
      { key: "environment", label: "Uzbrojenie, ryzyka i rzeźba terenu", status: "running", started_at: null, finished_at: null },
    ],
    partial_results: {},
    version: 1,
    analysis_id: null,
    result: null,
    error: null,
    cancel_requested: false,
    attempts: 1,
    created_at: "2026-12-20T12:00:00Z",
    started_at: null,
    first_section_at: null,
    finished_at: null,
    ...overrides,
  };
}

const OPTIONS = { pollIntervalMs: 1 };
const REQUEST = { method: "parcel_id", parcel_identifier: "146510_8.0502.1/3" } as const;

describe("analiza asynchroniczna (#338)", () => {
  beforeEach(() => {
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "https://api.example.test/");
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockReset();
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it("odpowiedź 200 (cache) wraca od razu, bez pollingu", async () => {
    const response = buildAnalyzeResponse();
    fetchMock.mockResolvedValueOnce(json(response));
    const onProgress = vi.fn();

    await expect(analyzeParcel(REQUEST, { ...OPTIONS, onProgress })).resolves.toEqual(response);

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(onProgress).not.toHaveBeenCalled();
  });

  it("odpowiedź 202: odpytuje zadanie z tokenem w nagłówku, zgłasza postęp i zwraca wynik", async () => {
    const result = buildAnalyzeResponse();
    fetchMock
      .mockResolvedValueOnce(json(accepted, 202))
      .mockResolvedValueOnce(json(job(), 200, { ETag: 'W/"1"' }))
      .mockResolvedValueOnce(new Response(null, { status: 304, headers: { ETag: 'W/"1"' } }))
      .mockResolvedValueOnce(json(job({ status: "succeeded", version: 4, result, analysis_id: 7 }), 200, { ETag: 'W/"4"' }));
    const onProgress = vi.fn();

    await expect(analyzeParcel(REQUEST, { ...OPTIONS, onProgress })).resolves.toEqual(result);

    expect(onProgress.mock.calls.map(([update]) => (update as AnalysisJobStatus).status)).toEqual(["running", "succeeded"]);
    const polls = fetchMock.mock.calls.slice(1);
    expect(polls.map(([url]) => url)).toEqual([JOB_URL, JOB_URL, JOB_URL]);
    expect(polls[0][1]?.headers).toMatchObject({ [ANALYSIS_TOKEN_HEADER]: "job-token" });
    expect(polls[0][1]?.headers).not.toHaveProperty("If-None-Match");
    expect(polls[1][1]?.headers).toMatchObject({ "If-None-Match": 'W/"1"' });
    expect(String(polls[0][0])).not.toContain("job-token"); // token nie trafia do adresu
  });

  it.each([
    [{ error: "PARCEL_NOT_FOUND", detail: "Nie znaleziono działki.", request_id: "req-1", http_status: 404 }, 404, "PARCEL_NOT_FOUND"],
    [{ error: "INTERNAL_ERROR", detail: "Błąd.", request_id: "req-2", http_status: 500 }, 500, "INTERNAL_ERROR"],
    [{ error: "QUEUE_TIMEOUT", detail: "Zadanie nie zostało podjęte.", request_id: null, http_status: 503 }, 503, "QUEUE_TIMEOUT"],
  ])("porażka zadania %# daje ApiError o statusie i kodzie analizy synchronicznej", async (error, status, code) => {
    fetchMock
      .mockResolvedValueOnce(json(accepted, 202))
      .mockResolvedValueOnce(json(job({ status: "failed", error })));

    const failure = await analyzeParcel(REQUEST, OPTIONS).catch((caught: unknown) => caught);

    expect(failure).toBeInstanceOf(ApiError);
    expect(failure).toMatchObject({ status, code, requestId: error.request_id });
    expect((failure as ApiError).message.length).toBeGreaterThan(0);
  });

  it("porażka bez opisu błędu to ogólny błąd serwera", async () => {
    fetchMock
      .mockResolvedValueOnce(json(accepted, 202))
      .mockResolvedValueOnce(json(job({ status: "failed", error: null })));

    await expect(analyzeParcel(REQUEST, OPTIONS)).rejects.toMatchObject({ status: 500 });
  });

  it("anulowane zadanie kończy się ApiError ANALYSIS_CANCELLED", async () => {
    fetchMock
      .mockResolvedValueOnce(json(accepted, 202))
      .mockResolvedValueOnce(json(job({ status: "cancelled" })));

    await expect(analyzeParcel(REQUEST, OPTIONS)).rejects.toMatchObject({ code: "ANALYSIS_CANCELLED" });
  });

  it("sukces bez wyniku (analiza usunięta przez retencję) to błąd ANALYSIS_EXPIRED", async () => {
    fetchMock
      .mockResolvedValueOnce(json(accepted, 202))
      .mockResolvedValueOnce(json(job({ status: "succeeded", result: null, error: null })));

    await expect(analyzeParcel(REQUEST, OPTIONS)).rejects.toMatchObject({ status: 404, code: "ANALYSIS_EXPIRED" });
  });

  it("przerwanie anuluje zadanie na serwerze (DELETE z tokenem) i odrzuca AbortError", async () => {
    const controller = new AbortController();
    fetchMock
      .mockResolvedValueOnce(json(accepted, 202))
      .mockImplementationOnce(async () => {
        controller.abort();
        throw new DOMException("Aborted", "AbortError");
      })
      .mockResolvedValue(json(job({ status: "cancelled" })));

    await expect(analyzeParcel(REQUEST, { ...OPTIONS, signal: controller.signal })).rejects.toMatchObject({
      name: "AbortError",
    });

    const cancel = fetchMock.mock.calls.find(([, init]) => init?.method === "DELETE");
    expect(cancel?.[0]).toBe(JOB_URL);
    expect(cancel?.[1]?.headers).toMatchObject({ [ANALYSIS_TOKEN_HEADER]: "job-token" });
  });

  it("przerwanie w trakcie oczekiwania między odpytaniami też anuluje zadanie", async () => {
    const controller = new AbortController();
    fetchMock.mockResolvedValueOnce(json(accepted, 202)).mockResolvedValue(json(job({ status: "cancelled" })));

    const pending = analyzeParcel(REQUEST, { pollIntervalMs: 5000, signal: controller.signal });
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    controller.abort();

    await expect(pending).rejects.toMatchObject({ name: "AbortError" });
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "DELETE")).toBe(true);
  });

  it("już przerwany sygnał nie czeka na pierwszy polling", async () => {
    const controller = new AbortController();
    fetchMock.mockImplementation(async (_url, init) => {
      if (init?.method === "POST") {
        controller.abort();
        return json(accepted, 202);
      }
      return json(job({ status: "cancelled" }));
    });

    await expect(analyzeParcel(REQUEST, { pollIntervalMs: 5000, signal: controller.signal })).rejects.toMatchObject({
      name: "AbortError",
    });
  });

  it("znosi chwilowe błędy sieci i 5xx podczas pollingu", async () => {
    const result = buildAnalyzeResponse();
    fetchMock
      .mockResolvedValueOnce(json(accepted, 202))
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(json({ error: "SERVICE_UNAVAILABLE", detail: "x" }, 503))
      .mockResolvedValueOnce(json(job({ status: "succeeded", result })));

    await expect(analyzeParcel(REQUEST, OPTIONS)).resolves.toEqual(result);
  });

  it("po kilku kolejnych błędach sieci zgłasza utratę połączenia", async () => {
    fetchMock.mockResolvedValueOnce(json(accepted, 202)).mockRejectedValue(new TypeError("Failed to fetch"));

    await expect(analyzeParcel(REQUEST, OPTIONS)).rejects.toMatchObject({ status: 0 });
  });

  it("po kilku kolejnych 5xx zgłasza błąd serwera z requestId", async () => {
    fetchMock
      .mockResolvedValueOnce(json(accepted, 202))
      .mockImplementation(async () => json({ error: "INTERNAL_ERROR", detail: "x", request_id: "req-90000000" }, 500));

    await expect(analyzeParcel(REQUEST, OPTIONS)).rejects.toMatchObject({ status: 500, requestId: "req-90000000" });
  });

  it("429 podczas pollingu czeka zgodnie z Retry-After i kontynuuje", async () => {
    vi.useFakeTimers();
    try {
      const result = buildAnalyzeResponse();
      fetchMock
        .mockResolvedValueOnce(json(accepted, 202))
        .mockResolvedValueOnce(json({ error: "RATE_LIMITED", detail: "x" }, 429, { "Retry-After": "2" }))
        .mockResolvedValueOnce(json(job({ status: "succeeded", result })));

      const pending = analyzeParcel(REQUEST, OPTIONS);
      await vi.advanceTimersByTimeAsync(10_000);

      await expect(pending).resolves.toEqual(result);
    } finally {
      vi.useRealTimers();
    }
  });

  it.each([
    [403, "Brak dostępu do tej analizy."],
    [404, "Zadanie analizy nie istnieje albo zostało usunięte."],
  ])("błąd %s przy odczycie zadania kończy analizę bez ponowień", async (status, detail) => {
    fetchMock.mockResolvedValueOnce(json(accepted, 202)).mockResolvedValueOnce(json({ detail }, status));

    await expect(analyzeParcel(REQUEST, OPTIONS)).rejects.toMatchObject({ status });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("odpowiedź zadania bez JSON jest błędem formatu", async () => {
    fetchMock.mockResolvedValueOnce(json(accepted, 202)).mockResolvedValueOnce(new Response("nie json", { status: 200 }));

    await expect(analyzeParcel(REQUEST, OPTIONS)).rejects.toMatchObject({
      message: "Serwer zwrócił odpowiedź w nieprawidłowym formacie.",
    });
  });

  it("domyślny odstęp pollingu to 500 ms na początku (bez pollIntervalMs)", async () => {
    vi.useFakeTimers();
    try {
      const result = buildAnalyzeResponse();
      fetchMock
        .mockResolvedValueOnce(json(accepted, 202))
        .mockResolvedValueOnce(json(job({ status: "succeeded", result })));

      const pending = analyzeParcel(REQUEST);
      await vi.advanceTimersByTimeAsync(0);
      expect(fetchMock).toHaveBeenCalledTimes(1);
      await vi.advanceTimersByTimeAsync(499);
      expect(fetchMock).toHaveBeenCalledTimes(1);
      await vi.advanceTimersByTimeAsync(2);

      await expect(pending).resolves.toEqual(result);
    } finally {
      vi.useRealTimers();
    }
  });
});
