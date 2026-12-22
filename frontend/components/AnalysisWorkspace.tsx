"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type * as maplibregl from "maplibre-gl";

import { AnalysisProgress } from "@/components/AnalysisProgress";
import { BasemapSwitcher } from "@/components/BasemapSwitcher";
import { BottomSheet, type SheetState } from "@/components/BottomSheet";
import { ManualZonePanel } from "@/components/ManualZonePanel";
import { MapViewLoader } from "@/components/MapViewLoader";
import { PogCoveragePanel } from "@/components/PogCoveragePanel";
import { PogFeatureInspector } from "@/components/PogFeatureInspector";
import { PogMapPanel, STATUS_FILTER_LABELS } from "@/components/PogMapPanel";
import { PreviewOverlays } from "@/components/PreviewOverlays";
import { ResultPanel } from "@/components/ResultPanel";
import { SearchPanel } from "@/components/SearchPanel";
import { ShareButton } from "@/components/ShareButton";
import { WatchButton } from "@/components/WatchButton";
import { Terrain3DControls } from "@/components/Terrain3DControls";
import { useAnalyzeParcel } from "@/hooks/useAnalyzeParcel";
import { usePogTileActivity } from "@/hooks/usePogTileActivity";
import { usePogMapPreferences, usePogTileState } from "@/hooks/usePogTileState";
import { useBasemap } from "@/hooks/useBasemap";
import { useIsMobile } from "@/hooks/useMediaQuery";
import { useResumeAnalysis } from "@/hooks/useResumeAnalysis";
import { useSavedAnalysis } from "@/hooks/useSavedAnalysis";
import { useTerrain3d } from "@/hooks/useTerrain3d";
import { useUrlState } from "@/hooks/useUrlState";
import { DEFAULT_BASEMAP } from "@/lib/basemap";
import { derivePogLayerStatus } from "@/lib/pogLayerState";
import { DEFAULT_POG_THEME } from "@/lib/pogThemes";
import type { AnalyzeRequest, PogPointQuery } from "@/lib/types";
import type { UrlState } from "@/lib/urlState";

const LEGAL_NOTE =
  "Warstwy MPZP, POG i uzbrojenia są podglądem oficjalnych usług publicznych, a wektorowa mapa POG pokazuje zapisany lokalny stan danych zaimportowanych gmin. Brak obiektów na mapie nie potwierdza braku planu ani sieci.";

export type AnalysisWorkspaceProps = {
  /** Zapisana analiza otwierana z linku `/a/{id}?t=…` (#332); bez niej to strona główna z analizą na żądanie. */
  savedAnalysisId?: number | null;
};

export function AnalysisWorkspace({ savedAnalysisId = null }: AnalysisWorkspaceProps) {
  const { loading, progress, error, result, run, reset, setResult } = useAnalyzeParcel();
  const resumeAnalysis = useResumeAnalysis();
  // #332: strona zapisanej analizy odczytuje wynik ze snapshotu i nie przepisuje adresu (niesie token).
  const isSavedPage = savedAnalysisId !== null;
  const saved = useSavedAnalysis(savedAnalysisId, setResult);
  const [map, setMap] = useState<maplibregl.Map | null>(null);
  // Stan krajowy POG jest pobierany raz na sesję mapy i przypina URL-e kafli (BK-401, ADR-026);
  // nowszy stan (import kolejnych gmin) pojawia się tylko po jawnym ponowieniu (BK-406).
  const pogState = usePogTileState();
  const pogPreferences = usePogMapPreferences();
  const pogTiles = usePogTileActivity(map, pogState.state?.state_id ?? null);
  const pogLayerStatus = useMemo(
    () =>
      derivePogLayerStatus({
        state: pogState,
        tiles: pogTiles.tiles,
        viewport: pogTiles.viewport,
      }),
    [pogState, pogTiles.tiles, pogTiles.viewport],
  );
  // BK-801: opcjonalny widok 3D. Przełączenie nie dotyka wyniku analizy, edycji danych ani trybu mapy.
  const terrain3d = useTerrain3d({
    map,
    pogState: pogState.state,
    theme: pogPreferences.theme,
    statusFilter: pogPreferences.statusFilter,
  });
  // #332: stan widoku w adresie (parcela, podkład, motyw, widok mapy) z nawigacją wstecz/dalej.
  const [basemap, selectBasemap] = useBasemap();
  const resultParcel =
    result && !result.area_composition ? (result.parcel?.parcel_identifier ?? null) : null;
  const currentParcelRef = useRef<string | null>(null);
  useEffect(() => {
    currentParcelRef.current = resultParcel;
  }, [resultParcel]);
  const { setTheme: selectPogTheme } = pogPreferences;
  const handleUrlRestore = useCallback(
    (state: UrlState, absentMeansDefault: boolean) => {
      if (state.layer) selectBasemap(state.layer);
      else if (absentMeansDefault) selectBasemap(DEFAULT_BASEMAP);
      if (state.theme) selectPogTheme(state.theme);
      else if (absentMeansDefault) selectPogTheme(DEFAULT_POG_THEME);
      if (state.parcel) {
        if (state.parcel !== currentParcelRef.current) {
          void run({ method: "parcel_id", parcel_identifier: state.parcel });
        }
      } else if (absentMeansDefault) {
        reset();
      }
    },
    [selectBasemap, selectPogTheme, run, reset],
  );
  useUrlState({
    enabled: !isSavedPage,
    map,
    // `undefined` — trwa analiza albo błąd: parametr `parcel` w adresie zostaje (nie kasujemy go w trakcie odtwarzania).
    parcel: result ? resultParcel : loading || error ? undefined : null,
    basemap,
    theme: pogPreferences.theme,
    onRestore: handleUrlRestore,
  });

  // BK-404: kliknięcie mapy otwiera inspektor obiektu — nie uruchamia analizy.
  const [inspection, setInspection] = useState<PogPointQuery | null>(null);
  // AU-211: podczas rysowania wielokąta kliknięcia mapy dodają wierzchołki i nie otwierają inspektora.
  const [drawing, setDrawing] = useState(false);

  // AU-307: poniżej 768 px mapa jest pełnoekranowa, a wynik i warstwy leżą w arkuszach dolnych.
  const isMobile = useIsMobile();
  const [searchOpen, setSearchOpen] = useState(false);
  const [layersOpen, setLayersOpen] = useState(false);
  const [layersState, setLayersState] = useState<SheetState>("half");
  const [resultState, setResultState] = useState<SheetState>("half");
  // Nowy wynik albo nowy obiekt do sprawdzenia otwiera arkusz wyniku do połowy (ustawiane podczas renderu, bez efektu).
  const resultKey = `${result?.analysis_id ?? (result ? "result" : "")}|${inspection ? `${inspection.lon},${inspection.lat}` : ""}`;
  const [seenResultKey, setSeenResultKey] = useState(resultKey);
  if (seenResultKey !== resultKey) {
    setSeenResultKey(resultKey);
    if (resultKey !== "|") setResultState("half");
  }
  const layersButtonRef = useRef<HTMLButtonElement | null>(null);

  const toggleSearch = useCallback(() => {
    if (!searchOpen) {
      // Panel wyszukiwania nie może nachodzić na arkusze: otwarcie zwija wynik i zamyka warstwy.
      setResultState("collapsed");
      setLayersOpen(false);
    }
    setSearchOpen(!searchOpen);
  }, [searchOpen]);

  const toggleLayers = useCallback(() => {
    if (!layersOpen) setSearchOpen(false);
    setLayersOpen(!layersOpen);
  }, [layersOpen]);

  const closeLayers = useCallback(() => {
    setLayersOpen(false);
    layersButtonRef.current?.focus();
  }, []);

  const handleAnalyze = useCallback(
    (payload: AnalyzeRequest) => {
      setSearchOpen(false);
      return run(payload);
    },
    [run],
  );

  const { retry: retryState } = pogState;
  const { retry: retryTiles } = pogTiles;
  const handlePogRetry = useCallback(() => {
    retryState();
    retryTiles();
  }, [retryState, retryTiles]);

  const handleAnalyzePoint = useCallback(
    (lon: number, lat: number) => {
      void run({ method: "map", lon, lat });
    },
    [run],
  );

  const handleMapReady = useCallback((instance: maplibregl.Map) => {
    setMap(instance);
  }, []);

  const handleResumeSubmit = useCallback(
    async (zoneSymbol: string): Promise<boolean> => {
      // Bez tokenu z wyniku backend odpowie 403, więc nie wysyłamy żądania.
      if (!result?.analysis_id || !result.access_token) return false;
      const updated = await resumeAnalysis.run({
        analysis_id: result.analysis_id,
        access_token: result.access_token,
        zone_symbol: zoneSymbol,
      });
      if (updated) setResult(updated);
      return Boolean(updated);
    },
    [result, resumeAnalysis, setResult],
  );

  const hasResultContent = Boolean(inspection || result);

  const resultContent = (
    <>
      {inspection && (
        <PogFeatureInspector
          query={inspection}
          layerStatus={pogLayerStatus}
          statusFilter={pogPreferences.statusFilter}
          statusFilterLabel={STATUS_FILTER_LABELS[pogPreferences.statusFilter]}
          analyzing={loading}
          onAnalyze={handleAnalyzePoint}
          onClose={() => setInspection(null)}
        />
      )}

      {result && <ResultPanel result={result} map={map} />}

      {result?.manual_zone_required && (
        <ManualZonePanel
          key={result.analysis_id ?? "manual-zone"}
          result={result}
          loading={resumeAnalysis.loading}
          error={resumeAnalysis.error}
          onSubmit={handleResumeSubmit}
        />
      )}

      {result && (
        <div className="result-actions">
          {result.analysis_id != null && result.access_token && (
            <ShareButton analysisId={result.analysis_id} accessToken={result.access_token} />
          )}
          {result.analysis_id != null && result.access_token && !result.area_composition && (
            <WatchButton
              analysisId={result.analysis_id}
              accessToken={result.access_token}
              parcelIdentifier={result.parcel?.parcel_identifier ?? null}
            />
          )}
          <button type="button" className="secondary-button result-clear-button" onClick={reset}>
            Wyczyść wynik
          </button>
        </div>
      )}
    </>
  );

  const layerControls = (
    <>
      <PogMapPanel
        map={map}
        layerStatus={pogLayerStatus}
        theme={pogPreferences.theme}
        onThemeChange={pogPreferences.setTheme}
        statusFilter={pogPreferences.statusFilter}
        onStatusFilterChange={pogPreferences.setStatusFilter}
        onRetry={handlePogRetry}
        retrying={pogState.retrying}
      />
      <Terrain3DControls controller={terrain3d} pogState={pogState.state} />
      <PogCoveragePanel />
      <PreviewOverlays result={result} map={map} />
    </>
  );

  const resultSummary = result
    ? (result.area_composition?.display_name ?? result.parcel?.parcel_identifier ?? "Działka")
    : "Obiekt planu ogólnego";

  // Który arkusz jest teraz widoczny — od tego zależy, ile miejsca przy dolnej krawędzi mapy zajmuje arkusz
  // (atrybucja mapy i przełącznik podkładu leżą nad nim).
  const visibleSheet: SheetState | "none" = !isMobile
    ? "none"
    : layersOpen
      ? layersState
      : hasResultContent
        ? resultState
        : "none";

  return (
    <main className="app-shell">
      <header className="app-header">
        <div>
          <span className="eyebrow">Analiza przestrzenna</span>
          <h1>Uwarunkowania działki</h1>
        </div>
        <p>Wynik ma charakter informacyjny i wymaga weryfikacji.</p>
      </header>

      <div className="workspace" data-sheet={visibleSheet}>
        <MapViewLoader
          onMapReady={handleMapReady}
          onPogInspect={setInspection}
          inspectDisabled={drawing}
          pogState={pogState.state}
          pogTheme={pogPreferences.theme}
          pogStatusFilter={pogPreferences.statusFilter}
        />
        {isMobile && (
          <div className="mobile-bar">
            <button
              type="button"
              className="mobile-bar-search"
              aria-expanded={searchOpen}
              aria-controls="search-slot"
              onClick={toggleSearch}
            >
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" aria-hidden="true">
                <circle cx="10.5" cy="10.5" r="6.5" />
                <path d="M15.5 15.5 21 21" />
              </svg>
              <span>Znajdź działkę</span>
            </button>
            <button
              ref={layersButtonRef}
              type="button"
              className="mobile-bar-layers"
              aria-expanded={layersOpen}
              aria-controls="layers-sheet"
              onClick={toggleLayers}
            >
              Warstwy
            </button>
          </div>
        )}
        <div id="search-slot" className="search-slot" hidden={isMobile && !searchOpen}>
          <SearchPanel loading={loading} onAnalyze={handleAnalyze} map={map} onDrawingChange={setDrawing} />
        </div>
        <BasemapSwitcher />
        {!isMobile && <div className="map-controls">{layerControls}</div>}

        {saved.status === "loading" && (
          <div className="analysis-card analysis-loading" role="status">
            <span className="spinner" aria-hidden="true" />
            Otwieranie zapisanej analizy…
          </div>
        )}

        {saved.status === "error" && (
          <div className="analysis-card analysis-error" role="alert" data-testid="saved-analysis-error">
            <strong>Nie można otworzyć analizy</strong>
            <p>{saved.message}</p>
            <a className="secondary-button" href="/">
              Uruchom nową analizę
            </a>
          </div>
        )}

        {loading && <AnalysisProgress progress={progress} onCancel={reset} />}

        {error && (
          <div className="analysis-card analysis-error" role="alert">
            <strong>Analiza nie powiodła się</strong>
            <p>{error}</p>
            <button type="button" className="secondary-button" onClick={reset}>
              Zamknij
            </button>
          </div>
        )}

        {isMobile ? (
          <>
            {hasResultContent && (
              <BottomSheet
                className="result-sheet"
                title="Wynik analizy"
                summary={resultSummary}
                state={resultState}
                onStateChange={setResultState}
                suppressed={layersOpen}
              >
                <div className="result-stack-content">{resultContent}</div>
              </BottomSheet>
            )}
            <BottomSheet
              className="layers-sheet"
              title="Warstwy mapy i panel POG"
              state={layersState}
              onStateChange={setLayersState}
              onClose={closeLayers}
              closeLabel="Zamknij warstwy"
              hidden={!layersOpen}
              focusOnOpen
            >
              <div id="layers-sheet" className="map-controls map-controls-sheet">
                {layerControls}
              </div>
              <p className="preview-legal-footer">{LEGAL_NOTE}</p>
            </BottomSheet>
          </>
        ) : (
          hasResultContent && <div className="result-stack">{resultContent}</div>
        )}
      </div>
      {!isMobile && <footer className="preview-legal-footer">{LEGAL_NOTE}</footer>}
    </main>
  );
}
