"use client";

import { useBasemap, useOrtoUnavailable } from "@/hooks/useBasemap";
import {
  BASEMAP_CONFIG,
  BASEMAP_LEGEND,
  BASEMAP_OPTIONS,
  OSM_DEV_NOTE,
  ORTO_FALLBACK_INFO,
  ORTO_RETRY_LABEL,
  ORTO_UNAVAILABLE_MESSAGE,
} from "@/lib/basemap";

const ORTO_OPTION = BASEMAP_OPTIONS.find((option) => option.id === "orto")!;

/**
 * Przełącznik podkładu mapy (AU-305, #385): kompaktowa miniatura w prawym dolnym rogu mapy, nad atrybucją. To jeden
 * przycisk-przełącznik „Ortofoto” (`aria-pressed`) — natywny przycisk daje Tab/Enter/Spację bez własnej obsługi
 * klawiatury. Stan trzyma `useBasemap`, a mapa tylko go odczytuje, więc przełączenie nie przebudowuje mapy.
 *
 * Gdy kafle ortofotomapy zawodzą (D-06), mapa sama wraca do OSM, a przy przycisku pojawia się dyskretny komunikat z
 * możliwością ponowienia; zapamiętany wybór użytkownika nie zmienia się.
 */
export function BasemapSwitcher() {
  const [basemap, setBasemap] = useBasemap();
  const unavailable = useOrtoUnavailable();
  const ortoActive = basemap === "orto";

  return (
    <div className="basemap-corner" role="group" aria-label={BASEMAP_LEGEND}>
      {unavailable && (
        <div className="basemap-notice" role="status">
          <strong>{ORTO_UNAVAILABLE_MESSAGE}</strong>
          <span>{ORTO_FALLBACK_INFO}</span>
          <button type="button" className="secondary-button" onClick={() => setBasemap("orto")}>
            {ORTO_RETRY_LABEL}
          </button>
        </div>
      )}
      {BASEMAP_CONFIG.showDevNote && (
        <p className="basemap-dev-note" data-testid="basemap-dev-note">
          {OSM_DEV_NOTE}
        </p>
      )}
      <button
        type="button"
        className="basemap-toggle"
        aria-pressed={ortoActive}
        title={ORTO_OPTION.description}
        onClick={() => setBasemap(ortoActive ? "osm" : "orto")}
      >
        <span className="basemap-toggle-thumb" aria-hidden="true" />
        <span className="basemap-toggle-label">{ORTO_OPTION.label}</span>
      </button>
    </div>
  );
}
