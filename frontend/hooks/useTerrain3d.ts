"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type * as maplibregl from "maplibre-gl";

import type { PogStatusFilter } from "@/lib/pogLayers";
import type { PogThemeId } from "@/lib/pogThemes";
import {
  EXAGGERATION_DEFAULT,
  PITCH_DEFAULT,
  type Terrain3dMetadata,
  type Terrain3dMode,
  type Terrain3dStatus,
  type Terrain3dUnavailableReason,
  canUseWebGl,
  clamp,
  disable3d,
  enable3d,
  fetchTerrain3dMetadata,
  insideDemoRegion,
  isDemTileFailure,
  resetView,
  updateExaggeration,
  updatePitch,
} from "@/lib/terrain3d";
import { addPogExtrusionLayers } from "@/lib/pogLayers";
import type { PogTileState } from "@/lib/types";

export type Terrain3dController = {
  mode: Terrain3dMode;
  status: Terrain3dStatus;
  unavailableReason: Terrain3dUnavailableReason | null;
  metadata: Terrain3dMetadata | null;
  metadataLoading: boolean;
  webgl: boolean;
  /** `false` do pierwszego efektu po zamontowaniu (render serwera i pierwszy render klienta są takie same). */
  webglChecked: boolean;
  /** Czy środek mapy leży w gminie obszaru demonstracyjnego (null — nie wiadomo, brak mapy/metadanych). */
  insideRegion: boolean | null;
  pitch: number;
  exaggeration: number;
  setMode: (mode: Terrain3dMode) => void;
  setPitch: (pitch: number) => void;
  setExaggeration: (exaggeration: number) => void;
  reset: () => void;
};

type Params = {
  map: maplibregl.Map | null;
  pogState: PogTileState | null;
  theme: PogThemeId;
  statusFilter: PogStatusFilter;
};

/**
 * Stan widoku 3D (BK-801). Przełączenie 2D/3D zmienia wyłącznie teren, ekstruzję i pochylenie kamery — wybrana działka,
 * edycja danych (filtr statusu), tryb tematyczny i warstwy 2D są własnością innych hooków i pozostają nietknięte.
 * Każda awaria (brak WebGL, obszar poza korpusem, błąd metadanych lub renderu) kończy się widokiem 2D z komunikatem.
 */
export function useTerrain3d({ map, pogState, theme, statusFilter }: Params): Terrain3dController {
  const [metadata, setMetadata] = useState<Terrain3dMetadata | null>(null);
  const [metadataLoading, setMetadataLoading] = useState(true);
  const [mode, setModeState] = useState<Terrain3dMode>("2d");
  const [status, setStatus] = useState<Terrain3dStatus>("off");
  const [reason, setReason] = useState<Terrain3dUnavailableReason | null>(null);
  const [pitch, setPitchState] = useState(PITCH_DEFAULT);
  const [exaggeration, setExaggerationState] = useState(EXAGGERATION_DEFAULT);
  const [center, setCenter] = useState<{ lon: number; lat: number } | null>(null);
  // Wykrycie WebGL dopiero po zamontowaniu: na serwerze nie ma `document` (wynik `false`), więc liczenie w renderze
  // dawało inny tekst po stronie klienta i błąd hydratacji (React #418) przy każdym wejściu na stronę.
  const [webglState, setWebglState] = useState<boolean | null>(null);
  useEffect(() => {
    setWebglState(canUseWebGl());
  }, []);
  const webgl = webglState === true;
  const webglChecked = webglState !== null;
  const latest = useRef({ pogState, theme, statusFilter, pitch, exaggeration });
  latest.current = { pogState, theme, statusFilter, pitch, exaggeration };

  useEffect(() => {
    const controller = new AbortController();
    fetchTerrain3dMetadata({ signal: controller.signal })
      .then((value) => {
        if (controller.signal.aborted) return;
        setMetadata(value);
        setPitchState(value.pitch_default);
        setExaggerationState(value.exaggeration_default);
      })
      .catch(() => {
        if (!controller.signal.aborted) setMetadata(null);
      })
      .finally(() => {
        if (!controller.signal.aborted) setMetadataLoading(false);
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!map) return;
    const update = () => {
      const { lng, lat } = map.getCenter();
      setCenter({ lon: lng, lat });
    };
    update();
    map.on("moveend", update);
    return () => {
      map.off("moveend", update);
    };
  }, [map]);

  const insideRegion = useMemo(
    () => (metadata && center ? insideDemoRegion(center.lon, center.lat, metadata.demo_communes) : null),
    [metadata, center],
  );

  const fallbackTo2d = useCallback(
    (why: Terrain3dUnavailableReason) => {
      if (map) {
        try {
          disable3d(map);
        } catch {
          // Mapa mogła zostać usunięta — stan UI i tak wraca do 2D.
        }
      }
      setModeState("2d");
      setReason(why);
      setStatus("unavailable");
    },
    [map],
  );

  const setMode = useCallback(
    (next: Terrain3dMode) => {
      if (next === "2d") {
        if (map) {
          try {
            disable3d(map);
          } catch {
            // patrz fallbackTo2d
          }
        }
        setModeState("2d");
        setReason(null);
        setStatus("off");
        return;
      }
      if (!webgl) return fallbackTo2d("no_webgl");
      if (!map || !metadata) return fallbackTo2d("metadata_failed");
      if (!metadata.enabled) return fallbackTo2d("disabled");
      const { lng, lat } = map.getCenter();
      if (!insideDemoRegion(lng, lat, metadata.demo_communes)) return fallbackTo2d("outside_demo_region");
      try {
        const current = latest.current;
        enable3d(map, {
          metadata,
          pogState: current.pogState,
          theme: current.theme,
          statusFilter: current.statusFilter,
          pitch: current.pitch,
          exaggeration: current.exaggeration,
        });
        setModeState("3d");
        setReason(null);
        setStatus("ready");
      } catch {
        fallbackTo2d("render_failed");
      }
    },
    [map, metadata, webgl, fallbackTo2d],
  );

  // Warstwy POG są odtwarzane przy zmianie stanu krajowego (dzieci przed rodzicem): ekstruzję dodajemy ponownie.
  useEffect(() => {
    if (mode !== "3d" || !map || !pogState) return;
    try {
      addPogExtrusionLayers(map, pogState, theme, statusFilter);
    } catch {
      fallbackTo2d("render_failed");
    }
  }, [mode, map, pogState, theme, statusFilter, fallbackTo2d]);

  // Brak kafli NMT (503/429/sieć) nie psuje ekstruzji — informujemy, że teren jest płaski.
  useEffect(() => {
    if (mode !== "3d" || !map) return;
    const onError = (event: { sourceId?: string; error?: { status?: number } | null }) => {
      if (isDemTileFailure(event)) setStatus("dem_unavailable");
    };
    map.on("error", onError as never);
    return () => {
      map.off("error", onError as never);
    };
  }, [mode, map]);

  // Pochylenie zmienione myszą na mapie synchronizuje suwak.
  useEffect(() => {
    if (mode !== "3d" || !map) return;
    const onPitchEnd = () => setPitchState(Math.round(map.getPitch()));
    map.on("pitchend", onPitchEnd);
    return () => {
      map.off("pitchend", onPitchEnd);
    };
  }, [mode, map]);

  const setPitch = useCallback(
    (value: number) => {
      const max = metadata?.pitch_max ?? 75;
      const next = clamp(value, 0, max);
      setPitchState(next);
      if (mode === "3d" && map) updatePitch(map, next, max);
    },
    [map, metadata, mode],
  );

  const setExaggeration = useCallback(
    (value: number) => {
      const min = metadata?.exaggeration_min ?? 1;
      const max = metadata?.exaggeration_max ?? 3;
      const next = clamp(value, min, max);
      setExaggerationState(next);
      if (mode === "3d" && map) updateExaggeration(map, next, max);
    },
    [map, metadata, mode],
  );

  const reset = useCallback(() => {
    if (!metadata) return;
    setPitchState(metadata.pitch_default);
    setExaggerationState(metadata.exaggeration_default);
    if (mode === "3d" && map) resetView(map, metadata);
  }, [map, metadata, mode]);

  return {
    mode,
    status,
    unavailableReason: reason,
    metadata,
    metadataLoading,
    webgl,
    webglChecked,
    insideRegion,
    pitch,
    exaggeration,
    setMode,
    setPitch,
    setExaggeration,
    reset,
  };
}
