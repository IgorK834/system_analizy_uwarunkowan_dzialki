import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { EXPORT_OPTIONS, ExportDownloads } from "@/components/ExportDownloads";
import { ApiError, getAnalysisExport } from "@/lib/api";
import { saveBlob } from "@/lib/download";

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return { ...actual, getAnalysisExport: vi.fn() };
});
vi.mock("@/lib/download", () => ({ saveBlob: vi.fn() }));

const exportMock = vi.mocked(getAnalysisExport);
afterEach(cleanup);
beforeEach(() => {
  exportMock.mockReset();
  vi.mocked(saveBlob).mockReset();
});

describe("ExportDownloads", () => {
  it("oferuje GPX i KML tylko w WGS84, a CSV/TXT/GeoJSON w obu układach", () => {
    render(<ExportDownloads analysisId={7} accessToken="t" />);
    expect(screen.getAllByRole("button")).toHaveLength(8);
    expect(screen.getByRole("button", { name: "Pobierz GPX w EPSG:4326" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Pobierz GPX w EPSG:2180" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Pobierz KML w EPSG:2180" })).not.toBeInTheDocument();
    for (const format of ["CSV", "TXT", "GeoJSON"]) {
      expect(screen.getByRole("button", { name: `Pobierz ${format} w EPSG:2180` })).toBeInTheDocument();
    }
    expect(EXPORT_OPTIONS.map((o) => o.format)).toEqual(["gpx", "kml", "csv", "txt", "geojson"]);
  });

  it("nic nie pokazuje dla niezapisanej analizy", () => {
    const { container } = render(<ExportDownloads analysisId={null} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("pobiera plik z tokenem, zapisuje go i pokazuje sumę SHA-256", async () => {
    const blob = new Blob(["a"]);
    exportMock.mockResolvedValue({ blob, filename: "analiza_7_obrys_punkty_2180.csv", sha256: "a".repeat(64) });
    render(<ExportDownloads analysisId={7} accessToken="tok" />);
    await userEvent.click(screen.getByRole("button", { name: "Pobierz CSV w EPSG:2180" }));
    await waitFor(() => expect(saveBlob).toHaveBeenCalledWith(blob, "analiza_7_obrys_punkty_2180.csv"));
    expect(exportMock).toHaveBeenCalledWith(7, "csv", 2180, expect.objectContaining({ accessToken: "tok" }));
    expect(screen.getByTestId("export-hash")).toHaveTextContent("a".repeat(64));
  });

  it("pokazuje błąd serwera i nie zapisuje pliku", async () => {
    exportMock.mockRejectedValue(new ApiError(403, "Dostęp do plików tej analizy wygasł lub jest nieprawidłowy."));
    render(<ExportDownloads analysisId={7} />);
    await userEvent.click(screen.getByRole("button", { name: "Pobierz GPX w EPSG:4326" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("wygasł");
    expect(saveBlob).not.toHaveBeenCalled();
    exportMock.mockRejectedValue("nie-błąd");
    await userEvent.click(screen.getByRole("button", { name: "Pobierz GPX w EPSG:4326" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Nie udało się pobrać pliku.");
  });

  it("ciche przerwanie żądania nie jest błędem", async () => {
    exportMock.mockRejectedValue(new DOMException("przerwano", "AbortError"));
    render(<ExportDownloads analysisId={7} />);
    await userEvent.click(screen.getByRole("button", { name: "Pobierz TXT w EPSG:4326" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Pobierz TXT w EPSG:4326" })).toBeEnabled());
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
