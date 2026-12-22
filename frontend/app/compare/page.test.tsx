import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, getSavedAnalysis } from "@/lib/api";
import { NO_COVERAGE_TERRAIN, fullResult } from "@/test/summaryFixtures";

import ComparePage from "./page";

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return { ...actual, getSavedAnalysis: vi.fn() };
});
const getMock = vi.mocked(getSavedAnalysis);

beforeEach(() => getMock.mockReset());
afterEach(cleanup);

async function fill(slot: number, value: string) {
  const user = userEvent.setup();
  await user.click(screen.getByTestId(`compare-link-${slot}`));
  await user.paste(value);
}

describe("/compare", () => {
  it("czyta dwie analizy z własnymi tokenami i pokazuje porównanie bez tokenów w adresie", async () => {
    getMock.mockImplementation(async (id) => ({
      result: id === 11 ? fullResult() : { ...fullResult(), analysis_id: 12, terrain: NO_COVERAGE_TERRAIN },
      snapshotHash: null,
    }));
    render(<ComparePage />);
    await fill(0, "http://localhost/a/11?t=tok-a");
    await fill(1, "http://localhost/a/12?t=tok-b");
    await userEvent.setup().click(screen.getByRole("button", { name: "Porównaj" }));
    expect(await screen.findByTestId("compare-view")).toBeInTheDocument();
    expect(getMock).toHaveBeenCalledWith(11, "tok-a", expect.anything());
    expect(getMock).toHaveBeenCalledWith(12, "tok-b", expect.anything());
    expect(window.location.search).toBe("");
  });

  it("wymaga co najmniej dwóch linków i odrzuca link bez tokenu", async () => {
    render(<ComparePage />);
    await fill(0, "http://localhost/a/11");
    await userEvent.setup().click(screen.getByRole("button", { name: "Porównaj" }));
    expect(screen.getByTestId("compare-error-0")).toHaveTextContent("To nie jest link udostępnienia");
    expect(screen.getByTestId("compare-error-1")).toHaveTextContent("Podaj link");
    expect(getMock).not.toHaveBeenCalled();
    expect(screen.queryByTestId("compare-view")).not.toBeInTheDocument();
  });

  it("odmowa dostępu do jednej analizy nie daje porównania ani danych drugiej", async () => {
    getMock.mockImplementation(async (id) => {
      if (id === 12) throw new ApiError(403, "Ten link jest nieprawidłowy albo wygasł.");
      return { result: fullResult(), snapshotHash: null };
    });
    render(<ComparePage />);
    await fill(0, "/a/11?t=a");
    await fill(1, "/a/12?t=b");
    await fill(2, "/a/13?t=c");
    await userEvent.setup().click(screen.getByRole("button", { name: "Porównaj" }));
    await waitFor(() => expect(screen.getByTestId("compare-error-1")).toHaveTextContent("nieprawidłowy albo wygasł"));
    expect(screen.queryByTestId("compare-view")).not.toBeInTheDocument();
  });

  it("błąd sieci bez ApiError daje ogólny komunikat", async () => {
    getMock.mockImplementation(async (id) => {
      if (id === 12) throw new TypeError("network");
      return { result: fullResult(), snapshotHash: null };
    });
    render(<ComparePage />);
    await fill(0, "/a/11?t=a");
    await fill(1, "/a/12?t=b");
    await userEvent.setup().click(screen.getByRole("button", { name: "Porównaj" }));
    expect(await screen.findByTestId("compare-error-1")).toHaveTextContent("Nie udało się otworzyć zapisanej analizy.");
  });

  it("zmiana linku czyści poprzedni wynik", async () => {
    getMock.mockResolvedValue({ result: fullResult(), snapshotHash: null });
    render(<ComparePage />);
    await fill(0, "/a/11?t=a");
    await fill(1, "/a/12?t=b");
    await fill(2, "/a/13?t=c");
    await userEvent.setup().click(screen.getByRole("button", { name: "Porównaj" }));
    expect(await screen.findByTestId("compare-view")).toBeInTheDocument();
    expect(screen.getAllByRole("columnheader", { name: "126101_1.0001.2417/5" })).not.toHaveLength(0);
    await userEvent.setup().type(screen.getByTestId("compare-link-0"), "x");
    expect(screen.queryByTestId("compare-view")).not.toBeInTheDocument();
  });
});
