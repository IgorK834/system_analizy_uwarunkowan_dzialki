"use client";

import type { Terrain3dController } from "@/hooks/useTerrain3d";
import {
  EXAGGERATION_MAX,
  EXAGGERATION_MIN,
  PITCH_MAX,
  PITCH_MIN,
  UNAVAILABLE_MESSAGES,
  demoRegionNames,
  verticalScaleLabel,
} from "@/lib/terrain3d";
import type { PogTileState } from "@/lib/types";
import { label as codeLabel } from "@/lib/labels";

export type Terrain3DControlsProps = {
  controller: Terrain3dController;
  /** Stan krajowy POG użyty na mapie — jego identyfikator i źródło są częścią panelu źródeł. */
  pogState: PogTileState | null;
};

const MODE_LABELS = { "2d": "2D (z góry)", "3d": "3D (teren + ekstruzja)" } as const;

function formatExaggeration(value: number): string {
  return Number.isInteger(value) ? `×${value}` : `×${value.toFixed(1).replace(".", ",")}`;
}

/**
 * Kontrolki opcjonalnego widoku 3D (BK-801): przełącznik 2D/3D, pochylenie, przewyższenie terenu, reset, etykieta
 * wizualizacji z podaną skalą pionową oraz panel wszystkich użytych źródeł i wersji. Nie wprowadza żadnej oceny:
 * to wizualizacja parametrów planu, nie bryła inwestycji.
 */
export function Terrain3DControls({ controller, pogState }: Terrain3DControlsProps) {
  const { mode, status, metadata, unavailableReason, webgl, insideRegion } = controller;
  const is3d = mode === "3d";
  const max = metadata?.exaggeration_max ?? EXAGGERATION_MAX;
  const min = metadata?.exaggeration_min ?? EXAGGERATION_MIN;
  const pitchMax = metadata?.pitch_max ?? PITCH_MAX;
  const blocked = !webgl || controller.metadataLoading || !metadata;
  const regionHint =
    metadata && insideRegion === false && !is3d
      ? "Środek mapy leży poza gminami korpusu — przesuń mapę, aby włączyć 3D."
      : null;

  return (
    <section className="terrain-3d-panel" aria-label="Widok 3D stref planu i terenu (opcjonalny)">
      <h2 className="pog-map-panel-title">Widok 3D (demonstracja)</h2>

      <fieldset className="terrain-3d-mode" disabled={blocked}>
        <legend>Widok mapy</legend>
        {(["2d", "3d"] as const).map((value) => (
          <label key={value}>
            <input
              type="radio"
              name="terrain-3d-mode"
              value={value}
              checked={mode === value}
              onChange={() => controller.setMode(value)}
            />
            {MODE_LABELS[value]}
          </label>
        ))}
      </fieldset>

      {controller.webglChecked && !webgl && (
        <p className="terrain-3d-note" role="status">
          {UNAVAILABLE_MESSAGES.no_webgl}
        </p>
      )}
      {webgl && controller.metadataLoading && (
        <p className="terrain-3d-note" role="status">
          Pobieranie opisu danych NMT…
        </p>
      )}
      {webgl && !controller.metadataLoading && !metadata && (
        <p className="terrain-3d-note" role="status">
          {UNAVAILABLE_MESSAGES.metadata_failed}
        </p>
      )}
      {regionHint && (
        <p className="terrain-3d-note" role="status">
          {regionHint}
        </p>
      )}
      {status === "unavailable" && unavailableReason && unavailableReason !== "no_webgl" && (
        <p className="terrain-3d-note terrain-3d-warning" role="alert">
          {UNAVAILABLE_MESSAGES[unavailableReason]}
        </p>
      )}
      {status === "dem_unavailable" && (
        <p className="terrain-3d-note terrain-3d-warning" role="alert">
          Kafle terenu NMT nie wczytały się — teren jest płaski. Wysokości względne stref pozostają poprawne, ale nie
          odzwierciedlają rzeźby.
        </p>
      )}

      {is3d && metadata && (
        <div className="terrain-3d-active">
          <p className="terrain-3d-label">{metadata.label}</p>
          <p className="terrain-3d-scale">{verticalScaleLabel(controller.exaggeration)}</p>

          <label className="terrain-3d-slider">
            <span>Pochylenie kamery: {Math.round(controller.pitch)}°</span>
            <input
              type="range"
              min={PITCH_MIN}
              max={pitchMax}
              step={1}
              value={controller.pitch}
              aria-valuetext={`${Math.round(controller.pitch)} stopni`}
              onChange={(event) => controller.setPitch(Number(event.target.value))}
            />
          </label>
          <label className="terrain-3d-slider">
            <span>Przewyższenie terenu: {formatExaggeration(controller.exaggeration)}</span>
            <input
              type="range"
              min={min}
              max={max}
              step={0.1}
              value={controller.exaggeration}
              aria-valuetext={`przewyższenie ${formatExaggeration(controller.exaggeration)}`}
              onChange={(event) => controller.setExaggeration(Number(event.target.value))}
            />
          </label>
          <div className="terrain-3d-buttons">
            <button type="button" className="secondary-button" onClick={controller.reset}>
              Resetuj widok
            </button>
            <button type="button" className="secondary-button" onClick={() => controller.setMode("2d")}>
              Wróć do 2D
            </button>
          </div>

          <p className="terrain-3d-legend">
            <span className="terrain-3d-dashed" aria-hidden="true" /> Przerywany obrys: strefa bez parametru wysokości
            w planie — nie jest wyciągana. Brak parametru nie oznacza wysokości 0 m.
          </p>
        </div>
      )}

      {metadata && (
        <details className="terrain-3d-sources">
          <summary>Źródła i wersje danych widoku 3D</summary>
          <dl>
            <dt>Teren (NMT)</dt>
            <dd>
              {metadata.source.name} — {metadata.source.data_provider}. {metadata.source.attribution}
            </dd>
            <dt>Wydanie kafli</dt>
            <dd>
              {metadata.source.release} · kodowanie {metadata.encoding} · jednostka {metadata.vertical_unit}
              {metadata.vertical_datum ? ` · układ wysokości ${metadata.vertical_datum}` : " · układ wysokości nie jest potwierdzony dla tej usługi"}
            </dd>
            <dt>Próbkowanie</dt>
            <dd>
              {metadata.source.access}. {metadata.source.sampling}
            </dd>
            <dt>Licencja źródła</dt>
            <dd>{metadata.source.license}</dd>
            <dt>Wysokość terenu</dt>
            <dd>{metadata.heights.terrain}</dd>
            <dt>Wysokość ekstruzji</dt>
            <dd>{metadata.heights.extrusion}</dd>
            <dt>Brak parametru</dt>
            <dd>{metadata.heights.null_policy}</dd>
            <dt>Strefy planu</dt>
            <dd>
              {pogState
                ? `Plan ogólny — stan krajowy nr ${pogState.state_id}, źródło ${codeLabel("source", pogState.source_id)}${
                    pogState.created_at ? `, utworzony ${pogState.created_at.slice(0, 10)}` : ""
                  }; parametr „${codeLabel("parameter", "max_building_height_m")}” z kafli MVT tego stanu.`
                : "Brak wczytanego stanu POG — ekstruzji nie ma czego rysować."}
            </dd>
            <dt>Zakres demonstracji</dt>
            <dd>
              {metadata.demo_region_note} Gminy: {demoRegionNames(metadata.demo_communes)}.
            </dd>
          </dl>
        </details>
      )}
    </section>
  );
}
