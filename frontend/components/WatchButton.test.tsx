import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { WatchButton } from "@/components/WatchButton";
import * as watch from "@/lib/watch";

vi.mock("@/lib/watch", async () => {
  const actual = await vi.importActual<typeof import("@/lib/watch")>("@/lib/watch");
  return { ...actual, createWatch: vi.fn() };
});
const createMock = vi.mocked(watch.createWatch);
const created = {
  watch_id: "w1",
  watch_token: "dzw_tok",
  parcel_identifier: "P1",
  label: null,
  interval_days: 14,
  created_at: "2026-12-22T10:00:00Z",
} as watch.WatchCreated;

beforeEach(() => {
  createMock.mockReset();
  window.localStorage.clear();
});
afterEach(cleanup);

describe("WatchButton (#347)", () => {
  it("zakłada obserwację z wybranym interwałem i zapisuje klucz lokalnie", async () => {
    createMock.mockResolvedValue(created);
    render(<WatchButton analysisId={9} accessToken="tok" parcelIdentifier="P1" />);
    await userEvent.selectOptions(screen.getByLabelText(/Częstość sprawdzania/), "14");
    await userEvent.click(screen.getByRole("button", { name: "Obserwuj działkę" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Klucz obserwacji zapisano w tej przeglądarce");
    expect(createMock).toHaveBeenCalledWith(9, "tok", expect.objectContaining({ intervalDays: 14 }));
    expect(watch.loadStoredWatches()[0]).toMatchObject({ id: "w1", token: "dzw_tok" });
    expect(screen.getByRole("button", { name: "Obserwuj ponownie" })).toBeInTheDocument();
  });

  it("gdy przeglądarka nie zapisze klucza, pokazuje go do ręcznego zachowania", async () => {
    createMock.mockResolvedValue(created);
    const original = Object.getOwnPropertyDescriptor(window, "localStorage");
    Object.defineProperty(window, "localStorage", {
      configurable: true,
      value: { getItem: () => null, setItem: () => { throw new Error("quota"); }, removeItem: () => undefined },
    });
    render(<WatchButton analysisId={9} accessToken="tok" parcelIdentifier="P1" />);
    await userEvent.click(screen.getByRole("button", { name: "Obserwuj działkę" }));
    expect(await screen.findByTestId("watch-token")).toHaveTextContent("dzw_tok");
    if (original) Object.defineProperty(window, "localStorage", original);
  });

  it("pokazuje błąd serwera i informację o istniejącej obserwacji", async () => {
    createMock.mockRejectedValue(new Error("Limit obserwacji został osiągnięty."));
    window.localStorage.setItem(
      watch.WATCH_STORAGE_KEY,
      JSON.stringify([{ id: "w0", token: "t", parcelIdentifier: "P1", label: null, createdAt: "x" }]),
    );
    render(<WatchButton analysisId={9} accessToken="tok" parcelIdentifier="P1" />);
    expect(await screen.findByText(/już obserwowana/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Obserwuj ponownie" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Limit obserwacji"));
  });
});
