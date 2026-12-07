import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { Terrain3DControls } from "@/components/Terrain3DControls";
import type { Terrain3dController } from "@/hooks/useTerrain3d";
import { UNAVAILABLE_MESSAGES } from "@/lib/terrain3d";
import { buildPogState } from "@/test/pogFixtures";
import { buildTerrainMetadata } from "@/test/terrain3dFixtures";

function controller(overrides: Partial<Terrain3dController> = {}): Terrain3dController {
  return {
    mode: "2d",
    status: "off",
    unavailableReason: null,
    metadata: buildTerrainMetadata(),
    metadataLoading: false,
    webgl: true,
    webglChecked: true,
    insideRegion: true,
    pitch: 60,
    exaggeration: 1,
    setMode: vi.fn(),
    setPitch: vi.fn(),
    setExaggeration: vi.fn(),
    reset: vi.fn(),
    ...overrides,
  };
}

describe("Terrain3DControls", () => {
  it("w 2D pokazuje przełącznik i panel źródeł, ale nie suwaki ani etykietę wizualizacji", async () => {
    const user = userEvent.setup();
    const c = controller();
    render(<Terrain3DControls controller={c} pogState={buildPogState()} />);
    const group = screen.getByRole("group", { name: "Widok mapy" });
    expect(within(group).getByRole("radio", { name: /2D/ })).toBeChecked();
    expect(screen.queryByRole("slider")).not.toBeInTheDocument();
    await user.click(within(group).getByRole("radio", { name: /3D/ }));
    expect(c.setMode).toHaveBeenCalledWith("3d");
    expect(screen.getByText("Źródła i wersje danych widoku 3D")).toBeInTheDocument();
  });

  it("w 3D pokazuje etykietę „wizualizacja parametrów planu”, skalę pionową, suwaki, reset i powrót do 2D", async () => {
    const user = userEvent.setup();
    const c = controller({ mode: "3d", status: "ready", exaggeration: 1.5 });
    render(<Terrain3DControls controller={c} pogState={buildPogState()} />);
    expect(screen.getByText(/Wizualizacja parametrów planu/)).toBeInTheDocument();
    expect(screen.getByText(/Skala pionowa terenu: ×1,5/)).toBeInTheDocument();
    expect(screen.getByText(/Wysokość względna ekstruzji stref: 1:1/)).toBeInTheDocument();
    expect(screen.getByText(/Brak parametru nie oznacza wysokości 0 m/)).toBeInTheDocument();

    const pitch = screen.getByRole("slider", { name: /Pochylenie kamery: 60°/ });
    const exaggeration = screen.getByRole("slider", { name: /Przewyższenie terenu: ×1,5/ });
    expect(pitch).toHaveAttribute("max", "75");
    expect(exaggeration).toHaveAttribute("min", "1");
    expect(exaggeration).toHaveAttribute("max", "3");
    expect(pitch).toHaveAttribute("aria-valuetext", "60 stopni");

    await user.click(screen.getByRole("button", { name: "Resetuj widok" }));
    expect(c.reset).toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Wróć do 2D" }));
    expect(c.setMode).toHaveBeenCalledWith("2d");

    fireEvent.change(pitch, { target: { value: "45" } });
    expect(c.setPitch).toHaveBeenCalledWith(45);
    fireEvent.change(exaggeration, { target: { value: "2.2" } });
    expect(c.setExaggeration).toHaveBeenCalledWith(2.2);
  });

  it("panel źródeł podaje źródło NMT, wydanie, jednostkę, rozróżnienie wysokości, stan POG i gminy demonstracji", () => {
    render(<Terrain3DControls controller={controller()} pogState={buildPogState({ state_id: 42 })} />);
    const panel = screen.getByText("Źródła i wersje danych widoku 3D").closest("details") as HTMLElement;
    expect(panel).toHaveTextContent("Numeryczny Model Terenu (NMT)");
    expect(panel).toHaveTextContent("gugik-nmt-rest-2026-11");
    expect(panel).toHaveTextContent("kodowanie terrarium");
    expect(panel).toHaveTextContent("jednostka m");
    expect(panel).toHaveTextContent("układ wysokości nie jest potwierdzony");
    expect(panel).toHaveTextContent("max_building_height_m od terenu");
    expect(panel).toHaveTextContent("brak ≠ 0 m");
    expect(panel).toHaveTextContent("stan krajowy nr 42");
    expect(panel).toHaveTextContent("Kraków, Pisz");
  });

  it("podaje układ wysokości, gdy jest potwierdzony, i informuje o braku stanu POG", () => {
    render(
      <Terrain3DControls
        controller={controller({ metadata: buildTerrainMetadata({ vertical_datum: "PL-KRON86-NH" }) })}
        pogState={null}
      />,
    );
    const panel = screen.getByText("Źródła i wersje danych widoku 3D").closest("details") as HTMLElement;
    expect(panel).toHaveTextContent("układ wysokości PL-KRON86-NH");
    expect(panel).toHaveTextContent("Brak wczytanego stanu POG");
  });

  it("przed sprawdzeniem WebGL (render serwera i pierwszy render klienta) nie twierdzi, że WebGL brak", () => {
    // Regresja React #418: tekst „brak WebGL” w renderze serwera różnił się od pierwszego renderu klienta.
    render(<Terrain3DControls controller={controller({ webgl: false, webglChecked: false })} pogState={null} />);
    expect(screen.queryByText(UNAVAILABLE_MESSAGES.no_webgl)).toBeNull();
    expect(screen.getByRole("group", { name: "Widok mapy" })).toBeDisabled();
  });

  it("bez WebGL blokuje przełącznik i pokazuje komunikat, a 2D pozostaje dostępne", () => {
    render(<Terrain3DControls controller={controller({ webgl: false })} pogState={null} />);
    expect(screen.getByRole("group", { name: "Widok mapy" })).toBeDisabled();
    expect(screen.getByText(UNAVAILABLE_MESSAGES.no_webgl)).toBeInTheDocument();
  });

  it("w trakcie pobierania metadanych i po ich błędzie pokazuje odpowiedni stan", () => {
    const { rerender } = render(<Terrain3DControls controller={controller({ metadata: null, metadataLoading: true })} pogState={null} />);
    expect(screen.getByText("Pobieranie opisu danych NMT…")).toBeInTheDocument();
    rerender(<Terrain3DControls controller={controller({ metadata: null, metadataLoading: false })} pogState={null} />);
    expect(screen.getByText(UNAVAILABLE_MESSAGES.metadata_failed)).toBeInTheDocument();
    expect(screen.queryByText("Źródła i wersje danych widoku 3D")).not.toBeInTheDocument();
  });

  it("poza gminami korpusu podpowiada przesunięcie mapy, a po nieudanym włączeniu pokazuje alert", () => {
    const { rerender } = render(<Terrain3DControls controller={controller({ insideRegion: false })} pogState={null} />);
    expect(screen.getByText(/przesuń mapę/)).toBeInTheDocument();
    rerender(
      <Terrain3DControls
        controller={controller({ insideRegion: false, status: "unavailable", unavailableReason: "outside_demo_region" })}
        pogState={null}
      />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("ograniczony do gmin korpusu");
  });

  it("gdy kafle NMT nie wczytały się, ostrzega, że teren jest płaski, ale ekstruzja zostaje", () => {
    render(<Terrain3DControls controller={controller({ mode: "3d", status: "dem_unavailable" })} pogState={buildPogState()} />);
    expect(screen.getByRole("alert")).toHaveTextContent("teren jest płaski");
    expect(screen.getByText(/Wizualizacja parametrów planu/)).toBeInTheDocument();
  });
});
