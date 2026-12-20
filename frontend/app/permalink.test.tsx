import { Suspense } from "react";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import SavedAnalysisPage from "@/app/a/[id]/page";
import HomePage from "@/app/page";
import { AnalysisWorkspace } from "@/components/AnalysisWorkspace";
import {
  analyzeParcel,
  ApiError,
  getPreviewSources,
  getSavedAnalysis,
  SAVED_ANALYSIS_EXPIRED_MESSAGE,
} from "@/lib/api";
import { resetBasemapStore } from "@/lib/basemap";
import { buildAnalyzeResponse } from "@/test/fixtures";
import { waitingResponse } from "@/test/manualZoneFixtures";

vi.mock("@/components/MapViewLoader", () => ({ MapViewLoader: () => <div data-testid="map" /> }));

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    ...actual,
    analyzeParcel: vi.fn(),
    getPreviewSources: vi.fn(),
    getCurrentPogTileState: vi.fn().mockResolvedValue(null),
    getSavedAnalysis: vi.fn(),
  };
});

const analyzeMock = vi.mocked(analyzeParcel);
const savedMock = vi.mocked(getSavedAnalysis);

describe("permalink i udostępnianie (#332)", () => {
  beforeEach(() => {
    analyzeMock.mockReset();
    savedMock.mockReset();
    vi.mocked(getPreviewSources).mockResolvedValue([]);
    window.localStorage.clear();
    resetBasemapStore();
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "https://api.example.test");
  });
  afterEach(() => {
    vi.unstubAllEnvs();
    window.history.replaceState(null, "", "/");
  });

  it("strona główna z ?parcel= uruchamia analizę tej działki", async () => {
    window.history.replaceState(null, "", "/?parcel=126101_1.0001.AR_1.23%2F4");
    analyzeMock.mockResolvedValue(buildAnalyzeResponse());
    render(<HomePage />);

    await waitFor(() =>
      expect(analyzeMock).toHaveBeenCalledWith(
        { method: "parcel_id", parcel_identifier: "126101_1.0001.AR_1.23/4" },
        expect.anything(),
      ),
    );
    expect(await screen.findByRole("button", { name: "Udostępnij" })).toBeInTheDocument();
  });

  it("wynik analizy dopisuje parcelę do adresu, a „Wyczyść wynik” ją usuwa", async () => {
    const response = waitingResponse({ manual_zone_required: false, manual_zone_context: null });
    analyzeMock.mockResolvedValue(response);
    window.history.replaceState(null, "", "/?parcel=X.1");
    render(<HomePage />);
    await screen.findByRole("button", { name: "Wyczyść wynik" });

    const identifier = response.parcel?.parcel_identifier;
    expect(identifier).toBeTruthy();
    await waitFor(() =>
      expect(new URLSearchParams(window.location.search).get("parcel")).toBe(identifier),
    );

    await userEvent.click(screen.getByRole("button", { name: "Wyczyść wynik" }));
    await waitFor(() => expect(window.location.search).toBe(""));
  });

  it("/a/{id}?t= otwiera zapisaną analizę bez uruchamiania nowej i nie przepisuje adresu z tokenem", async () => {
    window.history.replaceState(null, "", "/a/42?t=tok-42");
    const result = buildAnalyzeResponse();
    savedMock.mockResolvedValue({ result, snapshotHash: "h" });
    render(<AnalysisWorkspace savedAnalysisId={42} />);

    expect(await screen.findByRole("button", { name: "Wyczyść wynik" })).toBeInTheDocument();
    expect(savedMock).toHaveBeenCalledWith(42, "tok-42", expect.anything());
    expect(analyzeMock).not.toHaveBeenCalled();
    expect(window.location.pathname + window.location.search).toBe("/a/42?t=tok-42");
  });

  it("wygasły link pokazuje komunikat bez danych analizy", async () => {
    window.history.replaceState(null, "", "/a/42?t=stary");
    savedMock.mockRejectedValue(new ApiError(404, SAVED_ANALYSIS_EXPIRED_MESSAGE));
    render(<AnalysisWorkspace savedAnalysisId={42} />);

    const alert = await screen.findByTestId("saved-analysis-error");
    expect(alert).toHaveTextContent(SAVED_ANALYSIS_EXPIRED_MESSAGE);
    expect(screen.getByRole("link", { name: "Uruchom nową analizę" })).toHaveAttribute("href", "/");
    expect(screen.queryByRole("button", { name: "Wyczyść wynik" })).toBeNull();
  });

  it("trasa /a/[id] przekazuje identyfikator z adresu; niepoprawny identyfikator to komunikat bez żądania", async () => {
    window.history.replaceState(null, "", "/a/42?t=tok-42");
    savedMock.mockResolvedValue({ result: buildAnalyzeResponse(), snapshotHash: null });
    const resolved = Promise.resolve({ id: "42" });
    let unmount = () => {};
    await act(async () => {
      unmount = render(
        <Suspense fallback={null}>
          <SavedAnalysisPage params={resolved} />
        </Suspense>,
      ).unmount;
      await resolved;
    });
    await waitFor(() => expect(savedMock).toHaveBeenCalledWith(42, "tok-42", expect.anything()));
    unmount();

    savedMock.mockClear();
    const invalid = Promise.resolve({ id: "abc" });
    await act(async () => {
      render(
        <Suspense fallback={null}>
          <SavedAnalysisPage params={invalid} />
        </Suspense>,
      );
      await invalid;
    });
    expect(await screen.findByTestId("saved-analysis-error")).toBeInTheDocument();
    expect(savedMock).not.toHaveBeenCalled();
  });
});
