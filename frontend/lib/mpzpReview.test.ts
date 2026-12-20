import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  buildQueuePath,
  describeFailure,
  describeFlag,
  fetchEvidenceImage,
  fetchReviewQueue,
  formatConfidence,
  formatValue,
  isValidTerytPrefix,
  parseCorrectedValue,
  requiresReview,
  submitReviewDecision,
} from "@/lib/mpzpReview";
import { OperationsError } from "@/lib/operations";
import { buildEntry, buildQueue } from "@/test/mpzpReviewFixtures";

function stub(make: () => Response) {
  const mock = vi.fn(async (_url: string, _init?: RequestInit) => make());
  vi.stubGlobal("fetch", mock);
  return mock;
}

describe("mpzpReview", () => {
  beforeEach(() => {
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.example.test");
  });

  it("buduje adres kolejki z filtrem i sortowaniem, a klucz idzie tylko w nagłówku", async () => {
    const mock = stub(() => new Response(JSON.stringify(buildQueue()), { status: 200 }));
    await fetchReviewQueue("tajny-klucz", { limit: 25, offset: 50, terytPrefix: "1261", sort: "page_quality" });
    const [url, init] = mock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://api.example.test/api/v1/operations/mpzp-review/queue?limit=25&offset=50&sort=page_quality&teryt_prefix=1261");
    expect(url).not.toContain("tajny-klucz");
    expect((init.headers as Record<string, string>)["X-Admin-Key"]).toBe("tajny-klucz");
    expect(init.cache).toBe("no-store");
    expect(buildQueuePath({ limit: 5, offset: 0, terytPrefix: "", sort: "default" })).not.toContain("teryt_prefix");
  });

  it("wysyła decyzję bez pól korekty, a korektę z wartością i jednostką", async () => {
    const mock = stub(() => new Response(JSON.stringify({ value_id: 11, from_status: "needs_review", to_status: "reviewed" }), { status: 200 }));
    await submitReviewDecision("k", 11, { action: "approve", reason: "zgodne z cytatem", normalizedValue: 5 });
    expect(JSON.parse((mock.mock.calls[0] as [string, RequestInit])[1].body as string)).toEqual({ action: "approve", reason: "zgodne z cytatem" });
    await submitReviewDecision("k", 11, { action: "correct", reason: "OCR pomylił cyfry", normalizedValue: 14, unit: "m" });
    const [url, init] = mock.mock.calls[1] as [string, RequestInit];
    expect(url).toBe("http://api.example.test/api/v1/operations/mpzp-review/values/11/decision");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ action: "correct", reason: "OCR pomylił cyfry", normalized_value: 14, unit: "m" });
    await submitReviewDecision("k", 11, { action: "correct", reason: "bez jednostki", normalizedValue: "tekst" });
    expect(JSON.parse((mock.mock.calls[2] as [string, RequestInit])[1].body as string)).toEqual({ action: "correct", reason: "bez jednostki", normalized_value: "tekst" });
  });

  it("pobiera obraz dowodu jako blob z nagłówkiem klucza i zgłasza błąd 404 z treścią serwera", async () => {
    const mock = stub(() => new Response(new Uint8Array([1, 2, 3]), { status: 200, headers: { "Content-Type": "image/png" } }));
    const blob = await fetchEvidenceImage("k", 7);
    expect(blob.size).toBe(3);
    expect((mock.mock.calls[0] as [string, RequestInit])[0]).toMatch(/values\/7\/evidence\.png$/);
    stub(() => new Response(JSON.stringify({ detail: "Wartość nie pochodzi ze skanu." }), { status: 404 }));
    await expect(fetchEvidenceImage("k", 7)).rejects.toMatchObject({ status: 404, message: "Wartość nie pochodzi ze skanu." });
  });

  it("każda przyczyna błędu ma osobny komunikat", () => {
    const kinds = [
      describeFailure(new TypeError("Failed to fetch"), "queue"),
      describeFailure(new OperationsError("Brak dostępu: klucz", 403), "queue"),
      describeFailure(new OperationsError("Brak dostępu: klucz", 401), "decision"),
      describeFailure(new OperationsError("Nie ma wartości", 404), "evidence"),
      describeFailure(new OperationsError("Nie ma wartości", 404), "queue"),
      describeFailure(new OperationsError("Wersja nieaktywna", 409), "decision"),
      describeFailure(new OperationsError("Za krótkie", 422), "decision"),
      describeFailure(new OperationsError("HTTP 503", 503), "queue"),
      describeFailure(new OperationsError("Za dużo", 429), "queue"),
    ];
    expect(kinds.map((item) => item.kind)).toEqual(["network", "auth", "auth", "not_found", "not_found", "conflict", "invalid", "server", "other"]);
    expect(new Set(kinds.map((item) => item.message)).size).toBe(kinds.length - 1 + (kinds[1].message === kinds[2].message ? 0 : 1));
    expect(kinds[0].message).toContain("To nie oznacza pustej kolejki");
    expect(kinds[3].message).toContain("obrazu dowodu (404)");
    expect(kinds[7].message).toContain("Błąd serwera (503)");
  });

  it("formatuje wartości, pewność i powody; wartość ze skanu wymaga przeglądu", () => {
    expect(formatValue(buildEntry({ value: 1.25, unit: null }))).toBe("1,25");
    expect(formatValue(buildEntry({ value: "teren zieleni", unit: null }))).toBe("teren zieleni");
    expect(formatValue(buildEntry({ value: null }))).toBe("brak wartości");
    expect(formatValue(buildEntry({ value: 0, unit: "%" }))).toBe("0 %");
    expect(formatConfidence(0.624)).toBe("62%");
    expect(formatConfidence(null)).toBe("brak");
    expect(describeFlag("ocr_page_weak")).toBe("słaba jakość strony skanu");
    expect(describeFlag("nowa_flaga")).toBe("nowa_flaga");
    expect(requiresReview(buildEntry({ review_flags: [], extraction_method: "ocr" }))).toBe(true);
    expect(requiresReview(buildEntry({ review_flags: ["manual_review_required"], extraction_method: null }))).toBe(true);
    expect(requiresReview(buildEntry({ review_flags: ["conflict"], extraction_method: "pdfplumber" }))).toBe(false);
  });

  it("waliduje prefiks TERYT i parsuje poprawioną wartość (puste to nie zero)", () => {
    expect(isValidTerytPrefix("")).toBe(true);
    expect(isValidTerytPrefix("1261011")).toBe(true);
    expect(isValidTerytPrefix("12610111")).toBe(false);
    expect(isValidTerytPrefix("12a")).toBe(false);
    expect(parseCorrectedValue("  ")).toBeNull();
    expect(parseCorrectedValue("0")).toBe(0);
    expect(parseCorrectedValue("1,25")).toBe(1.25);
    expect(parseCorrectedValue("-3.5")).toBe(-3.5);
    expect(parseCorrectedValue("tekst 12")).toBe("tekst 12");
  });
});
