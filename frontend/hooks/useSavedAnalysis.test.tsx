import { renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useSavedAnalysis } from "@/hooks/useSavedAnalysis";
import { ApiError, getSavedAnalysis, SAVED_ANALYSIS_DENIED_MESSAGE } from "@/lib/api";
import { buildAnalyzeResponse } from "@/test/fixtures";

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return { ...actual, getSavedAnalysis: vi.fn() };
});

const getMock = vi.mocked(getSavedAnalysis);

describe("useSavedAnalysis (#332)", () => {
  beforeEach(() => {
    getMock.mockReset();
    window.history.replaceState(null, "", "/a/5?t=tok-5");
  });
  afterEach(() => window.history.replaceState(null, "", "/"));

  it("wczytuje wynik ze snapshotu jednym odczytem z tokenem z adresu", async () => {
    const result = buildAnalyzeResponse();
    getMock.mockResolvedValue({ result, snapshotHash: "h" });
    const onLoaded = vi.fn();
    const { result: hook } = renderHook(() => useSavedAnalysis(5, onLoaded));

    await waitFor(() => expect(hook.current).toEqual({ status: "ready", snapshotHash: "h" }));
    expect(onLoaded).toHaveBeenCalledWith(result);
    expect(getMock).toHaveBeenCalledTimes(1);
    expect(getMock.mock.calls[0].slice(0, 2)).toEqual([5, "tok-5"]);
  });

  it("brak tokenu albo zły identyfikator to komunikat bez żądania do API", async () => {
    window.history.replaceState(null, "", "/a/5");
    const { result: noToken } = renderHook(() => useSavedAnalysis(5, vi.fn()));
    await waitFor(() => expect(noToken.current.status).toBe("error"));
    window.history.replaceState(null, "", "/a/0?t=x");
    const { result: badId } = renderHook(() => useSavedAnalysis(0, vi.fn()));
    await waitFor(() => expect(badId.current.status).toBe("error"));
    expect(getMock).not.toHaveBeenCalled();
  });

  it("wygasły token pokazuje komunikat i nie wywołuje onLoaded", async () => {
    getMock.mockRejectedValue(new ApiError(403, SAVED_ANALYSIS_DENIED_MESSAGE));
    const onLoaded = vi.fn();
    const { result: hook } = renderHook(() => useSavedAnalysis(5, onLoaded));
    await waitFor(() =>
      expect(hook.current).toEqual({ status: "error", message: SAVED_ANALYSIS_DENIED_MESSAGE }),
    );
    expect(onLoaded).not.toHaveBeenCalled();
  });

  it("nieoczekiwany wyjątek daje ogólny komunikat; brak id to stan idle", async () => {
    getMock.mockRejectedValue(new Error("sekret"));
    const { result: hook } = renderHook(() => useSavedAnalysis(5, vi.fn()));
    await waitFor(() => expect(hook.current.status).toBe("error"));
    expect(JSON.stringify(hook.current)).not.toContain("sekret");
    const { result: idle } = renderHook(() => useSavedAnalysis(null, vi.fn()));
    expect(idle.current).toEqual({ status: "idle" });
  });
});
