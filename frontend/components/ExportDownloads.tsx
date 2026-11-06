"use client";

import { useEffect, useRef, useState } from "react";

import { getAnalysisExport } from "@/lib/api";
import { saveBlob } from "@/lib/download";
import type { ExportCrs, ExportFormat } from "@/lib/types";

type ExportOption = { format: ExportFormat; label: string; crs: ExportCrs[] };

/** GPX i KML są zdefiniowane wyłącznie w WGS84 — backend odrzuca dla nich EPSG:2180. */
export const EXPORT_OPTIONS: readonly ExportOption[] = [
  { format: "gpx", label: "GPX", crs: [4326] },
  { format: "kml", label: "KML", crs: [4326] },
  { format: "csv", label: "CSV", crs: [4326, 2180] },
  { format: "txt", label: "TXT", crs: [4326, 2180] },
  { format: "geojson", label: "GeoJSON", crs: [4326, 2180] },
];

type Props = {
  analysisId: number | null;
  accessToken?: string | null;
};

/** Pliki z obrysem i numerowanymi wierzchołkami (AU-210), generowane ze snapshotu analizy. */
export function ExportDownloads({ analysisId, accessToken = null }: Props) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sha, setSha] = useState<string | null>(null);
  const controllerRef = useRef<AbortController | null>(null);

  useEffect(() => () => controllerRef.current?.abort(), []);

  if (analysisId == null) return null;

  async function download(format: ExportFormat, crs: ExportCrs) {
    if (analysisId == null) return;
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    const key = `${format}-${crs}`;
    setBusy(key);
    setError(null);
    setSha(null);
    try {
      const file = await getAnalysisExport(analysisId, format, crs, { accessToken, signal: controller.signal });
      if (controller.signal.aborted) return;
      saveBlob(file.blob, file.filename);
      setSha(file.sha256);
    } catch (caught) {
      if (caught instanceof DOMException && caught.name === "AbortError") return;
      setError(caught instanceof Error ? caught.message : "Nie udało się pobrać pliku.");
    } finally {
      if (controllerRef.current === controller) {
        controllerRef.current = null;
        setBusy(null);
      }
    }
  }

  return (
    <div className="export-downloads" role="group" aria-label="Pliki do pobrania z obrysem">
      <p className="field-hint">
        Pobierz obrys i numerowane wierzchołki jako plik (EPSG:4326 lub 2180; GPX i KML tylko w WGS84):
      </p>
      <div className="export-buttons">
        {EXPORT_OPTIONS.flatMap((option) =>
          option.crs.map((crs) => {
            const key = `${option.format}-${crs}`;
            return (
              <button
                key={key}
                type="button"
                className="secondary-button"
                disabled={busy !== null}
                onClick={() => void download(option.format, crs)}
                aria-label={`Pobierz ${option.label} w EPSG:${crs}`}
              >
                {busy === key ? "Przygotowanie…" : `${option.label} · ${crs}`}
              </button>
            );
          }),
        )}
      </div>
      {sha && (
        <p className="audit-package-hash" data-testid="export-hash">
          Suma SHA-256 pliku: <span className="mono">{sha}</span>
        </p>
      )}
      {error && (
        <p className="report-download-error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
