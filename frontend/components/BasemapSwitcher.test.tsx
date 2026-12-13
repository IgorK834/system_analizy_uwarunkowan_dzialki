import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { BasemapSwitcher } from "@/components/BasemapSwitcher";
import { BASEMAP_STORAGE_KEY, getBasemap, resetBasemapStore, setBasemap } from "@/lib/basemap";

describe("BasemapSwitcher", () => {
  beforeEach(() => {
    resetBasemapStore();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    resetBasemapStore();
  });

  it("jest grupą z nazwą dostępną dla czytnika ekranu; domyślnie zaznaczony OSM", () => {
    render(<BasemapSwitcher />);

    const group = screen.getByRole("group", { name: "Podkład mapy" });
    expect(group).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Mapa/ })).toBeChecked();
    expect(screen.getByRole("radio", { name: /Ortofoto/ })).not.toBeChecked();
  });

  it("kliknięcie przełącza podkład i zapisuje wybór w localStorage", async () => {
    const user = userEvent.setup();
    render(<BasemapSwitcher />);

    await user.click(screen.getByRole("radio", { name: /Ortofoto/ }));

    expect(screen.getByRole("radio", { name: /Ortofoto/ })).toBeChecked();
    expect(getBasemap()).toBe("orto");
    expect(window.localStorage.getItem(BASEMAP_STORAGE_KEY)).toBe("orto");

    await user.click(screen.getByRole("radio", { name: /Mapa/ }));
    expect(getBasemap()).toBe("osm");
    expect(window.localStorage.getItem(BASEMAP_STORAGE_KEY)).toBe("osm");
  });

  it("działa z klawiatury: Tab dochodzi do grupy, strzałka zmienia podkład", async () => {
    const user = userEvent.setup();
    render(<BasemapSwitcher />);

    await user.tab();
    expect(screen.getByRole("radio", { name: /Mapa/ })).toHaveFocus();
    await user.keyboard("{ArrowRight}");

    expect(screen.getByRole("radio", { name: /Ortofoto/ })).toBeChecked();
    expect(getBasemap()).toBe("orto");
  });

  it("odtwarza zapamiętany wybór, a uszkodzony zapis daje OSM", () => {
    window.localStorage.setItem(BASEMAP_STORAGE_KEY, "orto");
    const { unmount } = render(<BasemapSwitcher />);
    expect(screen.getByRole("radio", { name: /Ortofoto/ })).toBeChecked();
    unmount();

    resetBasemapStore();
    window.localStorage.setItem(BASEMAP_STORAGE_KEY, "{oops");
    render(<BasemapSwitcher />);
    expect(screen.getByRole("radio", { name: /Mapa/ })).toBeChecked();
  });

  it("odświeża się, gdy wybór zmieni inny komponent (np. inna karta)", () => {
    render(<BasemapSwitcher />);

    act(() => setBasemap("orto"));

    expect(screen.getByRole("radio", { name: /Ortofoto/ })).toBeChecked();
  });
});
