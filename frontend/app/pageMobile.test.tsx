// AU-307 / D-20: układ mobilny strony — kompaktowy pasek wyszukiwania, arkusz wyniku i osobny arkusz warstw.
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import HomePage from "@/app/page";
import type { MapViewProps } from "@/components/MapView";
import { analyzeParcel, getPreviewSources } from "@/lib/api";
import { buildAnalyzeResponse } from "@/test/fixtures";

vi.mock("@/components/MapViewLoader", () => ({
  MapViewLoader: ({ onPogInspect }: MapViewProps) => (
    <button
      type="button"
      onClick={() => onPogInspect?.({ lon: 21.01, lat: 52.23, queried: false, hits: [], stateId: null })}
    >
      Testowy punkt mapy
    </button>
  ),
}));

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    ...actual,
    analyzeParcel: vi.fn(),
    getPreviewSources: vi.fn(),
    getCurrentPogTileState: vi.fn().mockResolvedValue(null),
    resumeAnalysis: vi.fn(),
  };
});

const analyzeParcelMock = vi.mocked(analyzeParcel);
const getPreviewSourcesMock = vi.mocked(getPreviewSources);

describe("strona główna — układ mobilny (< 768 px)", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "matchMedia",
      vi.fn(() => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() })),
    );
    analyzeParcelMock.mockReset();
    getPreviewSourcesMock.mockReset();
    getPreviewSourcesMock.mockResolvedValue([]);
    window.localStorage.clear();
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "https://api.example.test");
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it("domyślnie: kompaktowy pasek, panel wyszukiwania ukryty, brak arkuszy i stopki pulpitowej", () => {
    const { container } = render(<HomePage />);
    expect(screen.getByRole("button", { name: "Znajdź działkę" })).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByRole("button", { name: "Warstwy" })).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("tab", { name: "Adres" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Wynik analizy" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Warstwy mapy i panel POG" })).not.toBeInTheDocument();
    expect(container.querySelector("main > footer")).toBeNull();
    expect(container.querySelector(".workspace")).toHaveAttribute("data-sheet", "none");
    expect(container.querySelector(".map-controls:not(.map-controls-sheet)")).toBeNull();
  });

  it("pasek otwiera i zamyka panel wyszukiwania (aria-expanded, zachowany stan pola)", async () => {
    const user = userEvent.setup();
    render(<HomePage />);
    const toggle = screen.getByRole("button", { name: "Znajdź działkę" });
    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    await user.click(screen.getByRole("tab", { name: "Identyfikator działki" }));
    await user.type(screen.getByLabelText("Identyfikator działki", { selector: "input" }), "126105_9.0001.580/4");
    await user.click(toggle);
    expect(screen.queryByRole("tab", { name: "Adres" })).not.toBeInTheDocument();
    await user.click(toggle);
    expect(screen.getByLabelText("Identyfikator działki", { selector: "input" })).toHaveValue("126105_9.0001.580/4");
  });

  it("warstwy: osobny arkusz z panelem POG i uwagą prawną; fokus na uchwycie, po zamknięciu wraca na przycisk", async () => {
    const user = userEvent.setup();
    const { container } = render(<HomePage />);
    const layersButton = screen.getByRole("button", { name: "Warstwy" });
    await user.click(layersButton);

    const sheet = screen.getByRole("region", { name: "Warstwy mapy i panel POG" });
    expect(layersButton).toHaveAttribute("aria-expanded", "true");
    expect(within(sheet).getByRole("region", { name: /Plan ogólny gminy/ })).toBeInTheDocument();
    expect(within(sheet).getByText(/Brak obiektów na mapie nie potwierdza/)).toBeInTheDocument();
    expect(within(sheet).getByRole("button", { name: /Zwiń arkusz/ })).toHaveFocus();
    expect(container.querySelector(".workspace")).toHaveAttribute("data-sheet", "half");

    await user.click(within(sheet).getByRole("button", { name: "Rozwiń arkusz na całą wysokość" }));
    expect(container.querySelector(".workspace")).toHaveAttribute("data-sheet", "full");

    await user.click(within(sheet).getByRole("button", { name: "Zamknij warstwy" }));
    expect(screen.queryByRole("region", { name: "Warstwy mapy i panel POG" })).not.toBeInTheDocument();
    expect(layersButton).toHaveFocus();
    expect(container.querySelector(".workspace")).toHaveAttribute("data-sheet", "none");
  });

  it("klik mapy otwiera arkusz wyniku do połowy z inspektorem, a Escape w inspektorze go zamyka", async () => {
    const user = userEvent.setup();
    const { container } = render(<HomePage />);
    await user.click(screen.getByRole("button", { name: "Testowy punkt mapy" }));
    const sheet = await screen.findByRole("region", { name: "Wynik analizy" });
    expect(sheet).toHaveAttribute("data-state", "half");
    expect(within(sheet).getByTestId("pog-inspector")).toBeInTheDocument();
    expect(container.querySelector(".result-stack")).toBeNull();
    await user.click(within(sheet).getByRole("button", { name: "Zamknij inspektor (Escape)" }));
    expect(screen.queryByRole("region", { name: "Wynik analizy" })).not.toBeInTheDocument();
  });

  it("wynik z wyszukiwania trafia do arkusza, panel wyszukiwania się zamyka, a warstwy przykrywają arkusz wyniku", async () => {
    const user = userEvent.setup();
    analyzeParcelMock.mockResolvedValue(buildAnalyzeResponse({ analysis_id: 5 }));
    const { container } = render(<HomePage />);
    await user.click(screen.getByRole("button", { name: "Znajdź działkę" }));
    await user.click(screen.getByRole("tab", { name: "Identyfikator działki" }));
    await user.type(screen.getByLabelText("Identyfikator działki", { selector: "input" }), "126105_9.0001.580/4");
    await user.click(screen.getByRole("button", { name: "Analizuj działkę" }));

    const sheet = await screen.findByRole("region", { name: "Wynik analizy" });
    await waitFor(() => expect(screen.getByRole("button", { name: "Znajdź działkę" })).toHaveAttribute("aria-expanded", "false"));
    expect(screen.queryByRole("tab", { name: "Adres" })).not.toBeInTheDocument();
    expect(sheet).toHaveAttribute("data-state", "half");
    expect(within(sheet).getByRole("button", { name: "Wyczyść wynik" })).toBeInTheDocument();
    expect(container.querySelector(".workspace")).toHaveAttribute("data-sheet", "half");

    // Otwarcie warstw przykrywa wynik (inert), zamknięcie go przywraca.
    await user.click(screen.getByRole("button", { name: "Warstwy" }));
    expect(sheet).toHaveAttribute("inert");
    await user.click(screen.getByRole("button", { name: "Zamknij warstwy" }));
    expect(sheet).not.toHaveAttribute("inert");

    // Otwarcie wyszukiwania zwija wynik, żeby panel nie nachodził na arkusz.
    await user.click(screen.getByRole("button", { name: "Znajdź działkę" }));
    expect(sheet).toHaveAttribute("data-state", "collapsed");
    expect(container.querySelector(".workspace")).toHaveAttribute("data-sheet", "collapsed");
    await user.click(screen.getByRole("button", { name: /Rozwiń arkusz: Wynik analizy/ }));
    expect(sheet).toHaveAttribute("data-state", "half");
  });

  it("otwarcie warstw zamyka panel wyszukiwania", async () => {
    const user = userEvent.setup();
    render(<HomePage />);
    await user.click(screen.getByRole("button", { name: "Znajdź działkę" }));
    expect(screen.getByRole("tab", { name: "Adres" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Warstwy" }));
    expect(screen.queryByRole("tab", { name: "Adres" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Znajdź działkę" })).toHaveAttribute("aria-expanded", "false");
  });
});
