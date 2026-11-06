import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  OperationsError,
  describeAlertDetail,
  fetchImportDashboard,
  formatBytes,
  formatLag,
  publishRelease,
  rollbackRelease,
} from "@/lib/operations";
import { buildDashboard } from "@/test/operationsFixtures";

describe("operations", () => {
  beforeEach(() => {
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.example.test");
  });

  it("opisuje przyczynę alertu z jego ostatniej obserwacji i nie zmyśla przy braku szczegółów", () => {
    expect(describeAlertDetail(null)).toBe("");
    expect(describeAlertDetail(undefined)).toBe("");
    expect(describeAlertDetail({})).toBe("");
    expect(describeAlertDetail({ coverage_pct: 1.08, expected: 462, failing_partitions: 0, error_codes: [] })).toBe(
      "pokrycie 1,08% z 462 partycji; partycje z błędem: 0",
    );
    expect(describeAlertDetail({ failing_partitions: 4, error_codes: ["qa_rejected", "http_503"] })).toBe(
      "partycje z błędem: 4; kody: qa_rejected, http_503",
    );
    expect(describeAlertDetail({ last_success_at: "2026-11-04T22:59:55Z" })).toBe("ostatni sukces 2026-11-04T22:59:55Z");
  });

  it("formatuje opóźnienie i rozmiary; brak importu nie jest zerem", () => {
    expect(formatLag(null)).toBe("brak ukończonego importu");
    expect(formatLag(30)).toBe("30 s");
    expect(formatLag(3600)).toBe("60 min");
    expect(formatLag(7200)).toBe("2,0 h");
    expect(formatLag(3 * 86400)).toBe("3,0 dni");
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(5 * 1024 * 1024)).toBe("5,0 MB");
    expect(formatBytes(3 * 1024 ** 4)).toBe("3,0 TB");
  });

  it("wysyła klucz tylko w nagłówku i koduje źródło w adresie", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify(buildDashboard()), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    const result = await fetchImportDashboard("sekret-klucz", "pog app/../x");
    expect(result.coverage.pct).toBe(90);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("http://api.example.test/api/v1/operations/imports?source=pog%20app%2F..%2Fx");
    expect((init.headers as Record<string, string>)["X-Admin-Key"]).toBe("sekret-klucz");
    expect(url).not.toContain("sekret-klucz");
  });

  it("403 to brak dostępu, a błąd walidacji niesie szczegół serwera", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 403 })));
    await expect(fetchImportDashboard("x", "pog_app")).rejects.toMatchObject({ status: 403, message: expect.stringContaining("Brak dostępu") });
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "Brak wcześniejszego kompletnego wydania" }), { status: 409 })));
    await expect(rollbackRelease("k", "pog_app", "powód")).rejects.toThrow("Brak wcześniejszego kompletnego wydania");
    vi.stubGlobal("fetch", vi.fn(async () => new Response("nie json", { status: 500 })));
    const error = await publishRelease("k", "pog_app", "pilot").catch((exc: unknown) => exc);
    expect(error).toBeInstanceOf(OperationsError);
    expect((error as OperationsError).message).toBe("HTTP 500");
  });

  it("publikacja i wycofanie wysyłają JSON z nagłówkiem Content-Type", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ manifest_id: 3, active: true, complete: true, coverage_pct: 100, status: "active", note: null }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await publishRelease("k", "pog_app", "region", "uwaga");
    const [, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ source: "pog_app", stage: "region", note: "uwaga" });
    expect((init.headers as Record<string, string>)["Content-Type"]).toBe("application/json");
  });
});
