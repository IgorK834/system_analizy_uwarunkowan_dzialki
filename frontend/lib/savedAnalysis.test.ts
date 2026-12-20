import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  ANALYSIS_TOKEN_HEADER,
  ApiError,
  getSavedAnalysis,
  SAVED_ANALYSIS_DENIED_MESSAGE,
  SAVED_ANALYSIS_EXPIRED_MESSAGE,
  SNAPSHOT_HASH_HEADER,
} from "@/lib/api";
import { buildAnalyzeResponse } from "@/test/fixtures";

const fetchMock = vi.fn<typeof fetch>();

function json(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

describe("getSavedAnalysis (#332)", () => {
  beforeEach(() => {
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "https://api.example.test");
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockReset();
  });
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it("czyta snapshot z tokenem w nagłówku (nie w adresie) i zwraca skrót", async () => {
    const result = buildAnalyzeResponse();
    fetchMock.mockResolvedValue(json(result, 200, { [SNAPSHOT_HASH_HEADER]: "abc123" }));

    await expect(getSavedAnalysis(7, "tok-7")).resolves.toEqual({ result, snapshotHash: "abc123" });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("https://api.example.test/analyze/7");
    expect(String(url)).not.toContain("tok-7");
    expect((init?.headers as Record<string, string>)[ANALYSIS_TOKEN_HEADER]).toBe("tok-7");
  });

  it("403 daje jednolity komunikat o nieprawidłowym lub wygasłym linku, bez szczegółów serwera", async () => {
    fetchMock.mockResolvedValue(json({ error: "HTTP_ERROR", detail: "Brak dostępu do tej analizy." }, 403));
    await expect(getSavedAnalysis(7, "stary")).rejects.toMatchObject({
      status: 403,
      message: SAVED_ANALYSIS_DENIED_MESSAGE,
    });
  });

  it("404 ANALYSIS_EXPIRED daje komunikat o retencji, zwykłe 404 — o braku analizy", async () => {
    fetchMock.mockResolvedValueOnce(json({ error: "ANALYSIS_EXPIRED", detail: "x" }, 404));
    await expect(getSavedAnalysis(7, "t")).rejects.toMatchObject({ message: SAVED_ANALYSIS_EXPIRED_MESSAGE });
    fetchMock.mockResolvedValueOnce(json({ detail: "nie istnieje" }, 404));
    await expect(getSavedAnalysis(7, "t")).rejects.toMatchObject({ status: 404 });
  });

  it("błędy serwera i sieci są ApiError; nie-JSON w odpowiedzi 200 jest odrzucany", async () => {
    fetchMock.mockResolvedValueOnce(json({ detail: "boom" }, 500));
    await expect(getSavedAnalysis(7, "t")).rejects.toBeInstanceOf(ApiError);
    fetchMock.mockRejectedValueOnce(new TypeError("offline"));
    await expect(getSavedAnalysis(7, "t")).rejects.toMatchObject({ status: 0 });
    fetchMock.mockResolvedValueOnce(new Response("nie json", { status: 200 }));
    await expect(getSavedAnalysis(7, "t")).rejects.toMatchObject({ status: 200 });
    fetchMock.mockRejectedValueOnce(new DOMException("abort", "AbortError"));
    await expect(getSavedAnalysis(7, "t")).rejects.toMatchObject({ name: "AbortError" });
  });
});
