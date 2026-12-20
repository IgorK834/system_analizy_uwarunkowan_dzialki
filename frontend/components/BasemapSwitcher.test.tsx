import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { BasemapSwitcher } from "@/components/BasemapSwitcher";
import {
  BASEMAP_STORAGE_KEY,
  getBasemap,
  getEffectiveBasemap,
  markOrtoUnavailable,
  resetBasemapStore,
  setBasemap,
} from "@/lib/basemap";

const toggle = () => screen.getByRole("button", { name: /Ortofoto/ });

describe("BasemapSwitcher", () => {
  beforeEach(() => {
    resetBasemapStore();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    resetBasemapStore();
  });

  it("jest grupą z nazwą dostępną dla czytnika ekranu; domyślnie OSM (przycisk niewciśnięty)", () => {
    render(<BasemapSwitcher />);

    expect(screen.getByRole("group", { name: "Podkład mapy" })).toBeInTheDocument();
    expect(toggle()).toHaveAttribute("aria-pressed", "false");
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("w trybie deweloperskim pokazuje notatkę o kafelkach bezpośrednio z OSM (#343)", () => {
    render(<BasemapSwitcher />);

    expect(screen.getByTestId("basemap-dev-note")).toHaveTextContent(/bezpośrednio z OpenStreetMap/);
  });

  it("w trybie proxy (produkcja) nie pokazuje notatki", async () => {
    vi.resetModules();
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "https://dzialki.example.pl");
    vi.stubEnv("NEXT_PUBLIC_BASEMAP_MODE", "proxy");
    const { BasemapSwitcher: ProductionSwitcher } = await import("@/components/BasemapSwitcher");
    render(<ProductionSwitcher />);

    expect(screen.queryByTestId("basemap-dev-note")).not.toBeInTheDocument();
    vi.unstubAllEnvs();
    vi.resetModules();
  });

  it("kliknięcie przełącza podkład i zapisuje wybór w localStorage", async () => {
    const user = userEvent.setup();
    render(<BasemapSwitcher />);

    await user.click(toggle());
    expect(toggle()).toHaveAttribute("aria-pressed", "true");
    expect(getBasemap()).toBe("orto");
    expect(window.localStorage.getItem(BASEMAP_STORAGE_KEY)).toBe("orto");

    await user.click(toggle());
    expect(toggle()).toHaveAttribute("aria-pressed", "false");
    expect(window.localStorage.getItem(BASEMAP_STORAGE_KEY)).toBe("osm");
  });

  it("działa z klawiatury: Tab dochodzi do przycisku, Enter i Spacja przełączają", async () => {
    const user = userEvent.setup();
    render(<BasemapSwitcher />);

    await user.tab();
    expect(toggle()).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(toggle()).toHaveAttribute("aria-pressed", "true");
    await user.keyboard(" ");
    expect(toggle()).toHaveAttribute("aria-pressed", "false");
  });

  it("odtwarza zapamiętany wybór, a uszkodzony zapis daje OSM", () => {
    window.localStorage.setItem(BASEMAP_STORAGE_KEY, "orto");
    const { unmount } = render(<BasemapSwitcher />);
    expect(toggle()).toHaveAttribute("aria-pressed", "true");
    unmount();

    resetBasemapStore();
    window.localStorage.setItem(BASEMAP_STORAGE_KEY, "{oops");
    render(<BasemapSwitcher />);
    expect(toggle()).toHaveAttribute("aria-pressed", "false");
  });

  it("odświeża się, gdy wybór zmieni inny komponent (np. inna karta)", () => {
    render(<BasemapSwitcher />);

    act(() => setBasemap("orto"));

    expect(toggle()).toHaveAttribute("aria-pressed", "true");
  });

  it("awaria ortofotomapy: komunikat, powrót do OSM bez zmiany zapisanego wyboru, ponowienie", async () => {
    const user = userEvent.setup();
    window.localStorage.setItem(BASEMAP_STORAGE_KEY, "orto");
    render(<BasemapSwitcher />);
    expect(toggle()).toHaveAttribute("aria-pressed", "true");

    act(() => markOrtoUnavailable());

    expect(screen.getByRole("status")).toHaveTextContent("Ortofotomapa niedostępna");
    expect(toggle()).toHaveAttribute("aria-pressed", "false");
    expect(getEffectiveBasemap()).toBe("osm");
    expect(getBasemap()).toBe("orto");
    expect(window.localStorage.getItem(BASEMAP_STORAGE_KEY)).toBe("orto");

    await user.click(screen.getByRole("button", { name: "Spróbuj ponownie" }));

    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    expect(toggle()).toHaveAttribute("aria-pressed", "true");
    expect(getEffectiveBasemap()).toBe("orto");
  });
});
