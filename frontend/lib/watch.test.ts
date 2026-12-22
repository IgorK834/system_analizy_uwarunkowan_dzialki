import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api";
import {
  createWatch,
  deleteWatch,
  findStoredWatch,
  formatWatchDate,
  getWatch,
  listWatchChanges,
  loadStoredWatches,
  markWatchSeen,
  pausedReasonLabel,
  removeStoredWatch,
  requestWatchCheck,
  saveStoredWatch,
  unverifiedReason,
  updateWatch,
  WATCH_DENIED_MESSAGE,
  WATCH_STORAGE_KEY,
  watchTitle,
  type WatchCreated,
} from "@/lib/watch";

const created: WatchCreated = {
  watch_id: "11111111-1111-1111-1111-111111111111",
  watch_token: "dzw_secret",
  parcel_identifier: "146510_8.0502.1/3",
  label: null,
  status: "active",
  paused_reason: null,
  interval_days: 7,
  created_at: "2026-12-22T10:00:00Z",
  expires_at: null,
  next_check_at: null,
  last_check_at: null,
  last_outcome: null,
  last_summary: null,
  last_unverified: [],
  last_error_code: null,
  check_pending: false,
  unseen_changes: 0,
  consecutive_failures: 0,
  sections: ["mpzp"],
};


function denyStorageWrites(): () => void {
  const original = Object.getOwnPropertyDescriptor(window, "localStorage");
  const fake = { getItem: () => null, setItem: () => { throw new Error("quota"); }, removeItem: () => undefined, clear: () => undefined };
  Object.defineProperty(window, "localStorage", { configurable: true, value: fake });
  return () => {
    if (original) Object.defineProperty(window, "localStorage", original);
  };
}

function respond(status: number, body: unknown, headers: Record<string, string> = {}) {
  return new Response(body === null ? null : JSON.stringify(body), { status, headers });
}

const fetchMock = vi.fn();
beforeEach(() => {
  fetchMock.mockReset();
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "https://api.example.test");
  vi.stubGlobal("fetch", fetchMock);
  window.localStorage.clear();
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("klient obserwacji (#347)", () => {
  it("zakłada obserwację z tokenem analizy w nagłówku, a token obserwacji nie trafia do adresu", async () => {
    fetchMock.mockResolvedValue(respond(201, created));
    const result = await createWatch(5, "atok", { intervalDays: 14, label: "Dom" });
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toMatch(/\/watches$/);
    expect(init.method).toBe("POST");
    expect(init.headers["X-Analysis-Token"]).toBe("atok");
    expect(JSON.parse(init.body)).toEqual({ analysis_id: 5, interval_days: 14, label: "Dom" });
    expect(result.watch_token).toBe("dzw_secret");
  });

  it("wysyła token obserwacji wyłącznie w nagłówku i składa zapytania listy zmian", async () => {
    fetchMock.mockResolvedValue(respond(200, { items: [], total: 0, limit: 20, offset: 0 }));
    await listWatchChanges("id1", "dzw_t", { changesOnly: true, limit: 5, offset: 10 });
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toContain("/watches/id1/changes?changes_only=true&limit=5&offset=10");
    expect(String(url)).not.toContain("dzw_t");
    expect(init.headers["X-Watch-Token"]).toBe("dzw_t");
  });

  it("obsługuje GET, PATCH, POST i DELETE (204)", async () => {
    fetchMock.mockResolvedValueOnce(respond(200, created));
    await getWatch("id1", "t");
    fetchMock.mockResolvedValueOnce(respond(200, created));
    await updateWatch("id1", "t", { paused: true, intervalDays: 30, label: null });
    expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({ paused: true, interval_days: 30, label: null });
    fetchMock.mockResolvedValueOnce(respond(202, { status: "queued" }));
    expect(await requestWatchCheck("id1", "t")).toEqual({ status: "queued" });
    fetchMock.mockResolvedValueOnce(respond(200, { marked: 2 }));
    expect(await markWatchSeen("id1", "t", 7)).toEqual({ marked: 2 });
    expect(JSON.parse(fetchMock.mock.calls[3][1].body)).toEqual({ up_to_id: 7 });
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));
    await expect(deleteWatch("id1", "t")).resolves.toBeUndefined();
  });

  it("jednolity 403 daje czytelny komunikat, a 429 niesie Retry-After", async () => {
    fetchMock.mockResolvedValueOnce(respond(403, { detail: "x", error: "WATCH_ACCESS_DENIED" }));
    await expect(getWatch("id1", "zly")).rejects.toMatchObject({ status: 403, message: WATCH_DENIED_MESSAGE });
    fetchMock.mockResolvedValueOnce(
      respond(429, { detail: "Za wcześnie na kolejne sprawdzenie.", error: "WATCH_CHECK_TOO_SOON" }, { "retry-after": "120" }),
    );
    await expect(requestWatchCheck("id1", "t")).rejects.toMatchObject({
      status: 429,
      message: "Za wcześnie na kolejne sprawdzenie.",
      retryAfterSeconds: 120,
    });
    fetchMock.mockResolvedValueOnce(respond(500, null));
    await expect(getWatch("id1", "t")).rejects.toBeInstanceOf(ApiError);
    fetchMock.mockResolvedValueOnce(new Response("nie json", { status: 200 }));
    await expect(getWatch("id1", "t")).rejects.toMatchObject({ message: expect.stringContaining("nieprawidłowym formacie") });
    fetchMock.mockRejectedValueOnce(new TypeError("offline"));
    await expect(getWatch("id1", "t")).rejects.toMatchObject({ status: 0 });
  });
});

describe("lokalna lista obserwacji", () => {
  it("zapisuje, odnajduje i usuwa obserwacje; uszkodzone dane są ignorowane", () => {
    expect(loadStoredWatches()).toEqual([]);
    expect(saveStoredWatch(created)).toBe(true);
    expect(saveStoredWatch(created)).toBe(true); // bez duplikatów
    expect(loadStoredWatches()).toHaveLength(1);
    expect(findStoredWatch("146510_8.0502.1/3")?.token).toBe("dzw_secret");
    expect(findStoredWatch("inna")).toBeUndefined();
    removeStoredWatch(created.watch_id);
    expect(loadStoredWatches()).toEqual([]);
    window.localStorage.setItem(WATCH_STORAGE_KEY, "{nie json");
    expect(loadStoredWatches()).toEqual([]);
    window.localStorage.setItem(WATCH_STORAGE_KEY, JSON.stringify([{ id: 1 }, "x"]));
    expect(loadStoredWatches()).toEqual([]);
  });

  it("gdy przeglądarka odmawia zapisu, zwraca false (token trzeba pokazać użytkownikowi)", () => {
    const restore = denyStorageWrites();
    expect(saveStoredWatch(created)).toBe(false);
    restore();
  });
});

describe("opisy", () => {
  it("nazwa, daty i powody", () => {
    expect(watchTitle({ label: "Dom", parcel_identifier: "x" })).toBe("Dom");
    expect(watchTitle({ label: null, parcelIdentifier: "x" })).toBe("x");
    expect(watchTitle({ label: null })).toBe("Działka");
    expect(formatWatchDate(null)).toBe("—");
    expect(formatWatchDate("nie data")).toBe("—");
    expect(formatWatchDate("2026-12-22T10:00:00Z")).toContain("2026");
    expect(unverifiedReason("unavailable")).toBe("źródło niedostępne");
    expect(unverifiedReason("inny")).toBe("inny");
    expect(pausedReasonLabel("repeated_failures")).toContain("nieudanych");
    expect(pausedReasonLabel("user")).toBe("wstrzymana");
  });
});
