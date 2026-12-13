"use client";

import { useBasemap } from "@/hooks/useBasemap";
import { BASEMAP_LEGEND, BASEMAP_OPTIONS, parseBasemap } from "@/lib/basemap";

/**
 * Przełącznik podkładu mapy OSM / ortofoto (AU-305). Natywne przyciski radio dają strzałki, Spację i grupowanie dla
 * czytników ekranu bez własnej obsługi klawiatury; stan trzyma `useBasemap`, a mapa (`MapView`) tylko go odczytuje,
 * więc przełączenie nie przebudowuje mapy ani nie traci nakładek, działki i okien informacyjnych.
 */
export function BasemapSwitcher() {
  const [basemap, setBasemap] = useBasemap();

  return (
    <fieldset className="basemap-switcher">
      <legend className="visually-hidden">{BASEMAP_LEGEND}</legend>
      <span className="basemap-switcher-title" aria-hidden="true">
        {BASEMAP_LEGEND}
      </span>
      <div className="basemap-switcher-options">
        {BASEMAP_OPTIONS.map((option) => (
          <label
            key={option.id}
            className={
              basemap === option.id
                ? "basemap-switcher-option basemap-switcher-active"
                : "basemap-switcher-option"
            }
            title={option.description}
          >
            <input
              type="radio"
              name="basemap"
              value={option.id}
              checked={basemap === option.id}
              onChange={(event) => {
                const next = parseBasemap(event.target.value);
                if (next) setBasemap(next);
              }}
            />
            <span>{option.label}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
