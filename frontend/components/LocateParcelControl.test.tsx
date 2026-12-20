import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LocateParcelControl, geolocationErrorMessage } from "@/components/LocateParcelControl";
import { ApiError, locateParcel } from "@/lib/api";
import type { LocateParcelResponse } from "@/lib/types";

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return { ...actual, locateParcel: vi.fn() };
});

const SOURCE = { source_id: "uldk", attribution: "ULDK, GUGiK" };
const located: LocateParcelResponse = {
  status: "available",
  parcel_identifier: "141801_4.0701.23/8",
  teryt: "1418014",
  obreb: { code: "141801_4.0701", number: "0701", name: "07-01", label: "0701" },
  accuracy_m: 12.4,
  low_accuracy: false,
  source: SOURCE,
};

type Success = (position: GeolocationPosition) => void;
type Failure = (error: GeolocationPositionError) => void;

function stubGeolocation(behaviour: (success: Success, failure: Failure) => void) {
  const getCurrentPosition = vi.fn((success: Success, failure: Failure, _options?: PositionOptions) => behaviour(success, failure));
  Object.defineProperty(navigator, "geolocation", { configurable: true, value: { getCurrentPosition } });
  return getCurrentPosition;
}

const fix = (accuracy = 12.4) =>
  ({ coords: { latitude: 51.98913, longitude: 21.21648, accuracy } }) as unknown as GeolocationPosition;

describe("LocateParcelControl", () => {
  beforeEach(() => {
    vi.mocked(locateParcel).mockReset().mockResolvedValue(located);
  });
  afterEach(() => {
    Reflect.deleteProperty(navigator, "geolocation");
  });

  it("prosi o zgodę dopiero po kliknięciu, pokazuje wynik do potwierdzenia i analizuje po zatwierdzeniu", async () => {
    const user = userEvent.setup();
    const onAnalyze = vi.fn();
    const getCurrentPosition = stubGeolocation((success) => success(fix()));
    render(<LocateParcelControl loading={false} onAnalyze={onAnalyze} />);
    expect(getCurrentPosition).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Znajdź działkę w moim położeniu" }));
    const result = await screen.findByTestId("locate-result");
    expect(result).toHaveAttribute("role", "status");
    expect(result).toHaveTextContent("141801_4.0701.23/8");
    expect(result).toHaveTextContent("dokładność położenia ±12 m");
    expect(getCurrentPosition.mock.calls[0][2]).toMatchObject({ enableHighAccuracy: true, maximumAge: 0 });
    expect(locateParcel).toHaveBeenCalledWith({ lat: 51.98913, lon: 21.21648, accuracyM: 12.4 }, expect.any(AbortSignal));
    expect(onAnalyze).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Analizuj tę działkę" }));
    expect(onAnalyze).toHaveBeenCalledWith({ method: "parcel_id", parcel_identifier: "141801_4.0701.23/8" });
  });

  it("ostrzega przy niskiej dokładności położenia", async () => {
    vi.mocked(locateParcel).mockResolvedValue({ ...located, accuracy_m: 4000, low_accuracy: true });
    stubGeolocation((success) => success(fix(4000)));
    render(<LocateParcelControl loading={false} onAnalyze={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: /moim położeniu/ }));
    expect(await screen.findByText(/Dokładność położenia jest niska/)).toBeVisible();
  });

  it.each([
    [1, /nie ma zgody/],
    [2, /Nie udało się ustalić położenia/],
    [3, /trwało zbyt długo/],
  ])("odmowa lub błąd geolokalizacji (kod %i) daje komunikat i nie woła serwera", async (code, message) => {
    stubGeolocation((_, failure) => failure({ code } as GeolocationPositionError));
    render(<LocateParcelControl loading={false} onAnalyze={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: /moim położeniu/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(locateParcel).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: /moim położeniu/ })).toBeEnabled();
  });

  it("brak Geolocation API wyłącza przycisk i wyjaśnia dlaczego", () => {
    render(<LocateParcelControl loading={false} onAnalyze={vi.fn()} />);
    expect(screen.getByRole("button", { name: /moim położeniu/ })).toBeDisabled();
    expect(screen.getByText(/nie udostępnia ustalania położenia/)).toBeVisible();
  });

  it("brak działki w położeniu i położenie poza Polską to osobne, czytelne komunikaty", async () => {
    stubGeolocation((success) => success(fix()));
    render(<LocateParcelControl loading={false} onAnalyze={vi.fn()} />);
    vi.mocked(locateParcel).mockResolvedValueOnce({ ...located, status: "no_match", parcel_identifier: null, obreb: null });
    await userEvent.click(screen.getByRole("button", { name: /moim położeniu/ }));
    expect(await screen.findByText(/ULDK nie zwrócił działki w tym położeniu/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Analizuj tę działkę" })).not.toBeInTheDocument();

    vi.mocked(locateParcel).mockResolvedValueOnce({ ...located, status: "no_coverage", parcel_identifier: null, obreb: null });
    await userEvent.click(screen.getByRole("button", { name: /moim położeniu/ }));
    expect(await screen.findByText(/poza Polską/)).toBeVisible();
  });

  it("awaria ULDK (503) jest błędem, nie „brakiem działki”", async () => {
    vi.mocked(locateParcel).mockRejectedValue(new ApiError(503, "Usługa analizy jest chwilowo niedostępna."));
    stubGeolocation((success) => success(fix()));
    render(<LocateParcelControl loading={false} onAnalyze={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: /moim położeniu/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("chwilowo niedostępna");
    expect(screen.queryByTestId("locate-result")).not.toBeInTheDocument();
  });

  it("nie zostawia współrzędnych w interfejsie ani w adresie strony", async () => {
    stubGeolocation((success) => success(fix()));
    const { container } = render(<LocateParcelControl loading={false} onAnalyze={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: /moim położeniu/ }));
    await screen.findByTestId("locate-result");
    expect(container.textContent).not.toContain("51.98913");
    expect(container.textContent).not.toContain("21.21648");
    expect(window.location.href).not.toContain("51.98913");
  });

  it("zatrzymuje się na etapie ustalania położenia z przyciskiem zablokowanym", async () => {
    stubGeolocation(() => undefined);
    render(<LocateParcelControl loading={false} onAnalyze={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: /moim położeniu/ }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Ustalam położenie…" })).toBeDisabled());
  });

  it("komunikaty błędów geolokalizacji są polskie dla każdego kodu", () => {
    expect(geolocationErrorMessage(null)).toMatch(/Nie udało się ustalić położenia/);
    expect(geolocationErrorMessage(1)).toMatch(/zgody/);
  });
});
