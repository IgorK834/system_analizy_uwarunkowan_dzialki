"use client";

import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import type * as maplibregl from "maplibre-gl";

import { DrawPolygonControl } from "@/components/DrawPolygonControl";
import { LocateParcelControl } from "@/components/LocateParcelControl";
import { ParcelByUnitForm } from "@/components/ParcelByUnitForm";
import { ApiError, getAddressIndexStatus, searchAddresses } from "@/lib/api";
import { AREA_LIMITS, validateNewParcel } from "@/lib/area";
import type { AddressSearchResult, AnalyzeRequest } from "@/lib/types";

type Tab = "map" | "address" | "unit" | "parcel" | "area";
type AreaMode = "parcels" | "polygon";

type SearchPanelProps = {
  loading: boolean;
  onAnalyze: (payload: AnalyzeRequest) => void | Promise<void>;
  map?: maplibregl.Map | null;
  /** Rysowanie wielokąta trwa — rodzic wyłącza inspektor POG, by kliknięcia mapy nie otwierały go (AU-211). */
  onDrawingChange?: (active: boolean) => void;
};

const TABS: Array<{ id: Tab; label: string }> = [
  { id: "map", label: "Mapa" },
  { id: "address", label: "Adres" },
  { id: "unit", label: "Gmina i obręb" },
  { id: "parcel", label: "Identyfikator działki" },
  { id: "area", label: "Teren" },
];

const PARCEL_IDENTIFIER_PATTERN = /^[0-9._/]+$/;

const RESULT_TYPE_LABELS: Record<string, string> = {
  city: "Miejscowość",
  street: "Ulica",
  house_number: "Adres",
};

export function SearchPanel({ loading, onAnalyze, map = null, onDrawingChange }: SearchPanelProps) {
  const [activeTab, setActiveTab] = useState<Tab>("map");
  const [addressQuery, setAddressQuery] = useState("");
  const [suggestions, setSuggestions] = useState<AddressSearchResult[]>([]);
  const [activeSuggestion, setActiveSuggestion] = useState(-1);
  const [suggestionsLoading, setSuggestionsLoading] = useState(false);
  const [suggestionsError, setSuggestionsError] = useState<string | null>(null);
  const [indexReady, setIndexReady] = useState<boolean | null>(null);
  const [resolvedSuggestionQuery, setResolvedSuggestionQuery] = useState<
    string | null
  >(null);
  const [parcelIdentifier, setParcelIdentifier] = useState("");
  const [parcelError, setParcelError] = useState<string | null>(null);
  // Teren z kilku działek (AU-211): lista identyfikatorów budowana z zakładki „Identyfikator działki” albo tutaj.
  const [areaMode, setAreaMode] = useState<AreaMode>("parcels");
  const [areaIds, setAreaIds] = useState<string[]>([]);
  const [areaInput, setAreaInput] = useState("");
  const [areaLabel, setAreaLabel] = useState("");
  const [areaError, setAreaError] = useState<string | null>(null);
  const [unitSuggesting, setUnitSuggesting] = useState(false);
  const committedAddressRef = useRef<string | null>(null);
  const addressInputRef = useRef<HTMLInputElement | null>(null);
  const panelRef = useRef<HTMLElement | null>(null);
  const suggestionsOpen = (activeTab === "address" && suggestions.length > 0) || (activeTab === "unit" && unitSuggesting);

  useEffect(() => {
    if (activeTab !== "address") return;
    const controller = new AbortController();
    void getAddressIndexStatus(controller.signal).then(
      (status) => { if (!controller.signal.aborted) setIndexReady(status.ready); },
      () => { if (!controller.signal.aborted) setIndexReady(null); },
    );
    return () => controller.abort();
  }, [activeTab]);

  // Lista jest popoverem (AU-008): zamykamy ją kliknięciem poza panelem, żeby nie zasłaniała
  // kontrolek mapy, gdy użytkownik przestał z niej korzystać.
  useEffect(() => {
    if (!suggestionsOpen) return;
    const closeOnOutsidePointer = (event: PointerEvent) => {
      if (panelRef.current && !panelRef.current.contains(event.target as Node)) {
        setSuggestions([]);
        setActiveSuggestion(-1);
      }
    };
    document.addEventListener("pointerdown", closeOnOutsidePointer);
    return () => document.removeEventListener("pointerdown", closeOnOutsidePointer);
  }, [suggestionsOpen]);

  useEffect(() => {
    const query = addressQuery.trim();

    if (committedAddressRef.current === query) {
      committedAddressRef.current = null;
      setSuggestions([]);
      setSuggestionsLoading(false);
      setResolvedSuggestionQuery(null);
      return;
    }

    if (query.length < 3) {
      setSuggestions([]);
      setSuggestionsLoading(false);
      setSuggestionsError(null);
      setResolvedSuggestionQuery(null);
      return;
    }

    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setSuggestionsLoading(true);
      setSuggestionsError(null);
      setResolvedSuggestionQuery(null);

      try {
        const center = map?.getCenter();
        const bounds = map?.getBounds();
        const response = await searchAddresses(query, {
          signal: controller.signal,
          bias: center ? { lon: center.lng, lat: center.lat } : undefined,
          bbox: bounds
            ? [
                bounds.getWest(),
                bounds.getSouth(),
                bounds.getEast(),
                bounds.getNorth(),
              ]
            : undefined,
        });
        setSuggestions(response.results);
        setResolvedSuggestionQuery(query);
        setActiveSuggestion(-1);
      } catch (caught) {
        if (caught instanceof DOMException && caught.name === "AbortError") return;
        setSuggestions([]);
        setResolvedSuggestionQuery(null);
        setSuggestionsError(
          caught instanceof ApiError
            ? caught.message
            : "Nie udało się pobrać sugestii adresowych.",
        );
      } finally {
        if (!controller.signal.aborted) setSuggestionsLoading(false);
      }
    }, 300);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [addressQuery, map]);

  const chooseSuggestion = (suggestion: AddressSearchResult) => {
    const isCompleteAddress = suggestion.result_type === "house_number";
    const nextQuery = isCompleteAddress
      ? suggestion.label
      : suggestion.result_type === "city"
        ? `${suggestion.label}, `
        : `${suggestion.label} `;
    committedAddressRef.current = nextQuery.trim();
    setAddressQuery(nextQuery);
    setSuggestions([]);
    setResolvedSuggestionQuery(null);
    setActiveSuggestion(-1);
    if (!isCompleteAddress) {
      window.requestAnimationFrame(() => {
        addressInputRef.current?.focus();
        addressInputRef.current?.setSelectionRange(
          nextQuery.length,
          nextQuery.length,
        );
      });
      return;
    }
    // Wysyłamy DOKŁADNIE wybraną sugestię (współrzędne WGS84 + jej identyfikator),
    // dzięki czemu backend nie geokoduje ponownie i nie wybiera pierwszego wyniku.
    const [lon, lat] = suggestion.point.coordinates;
    void onAnalyze({
      method: "address",
      query: suggestion.label,
      selected_lon: lon,
      selected_lat: lat,
      selected_result_id: suggestion.id,
    });
  };

  const handleAddressKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Escape" && suggestions.length) {
      event.preventDefault();
      setSuggestions([]);
      setActiveSuggestion(-1);
      return;
    }

    if (event.key === "ArrowDown" && suggestions.length) {
      event.preventDefault();
      setActiveSuggestion((current) =>
        current >= suggestions.length - 1 ? 0 : current + 1,
      );
      return;
    }

    if (event.key === "ArrowUp" && suggestions.length) {
      event.preventDefault();
      setActiveSuggestion((current) =>
        current <= 0 ? suggestions.length - 1 : current - 1,
      );
      return;
    }

    if (event.key === "Enter" && activeSuggestion >= 0) {
      event.preventDefault();
      chooseSuggestion(suggestions[activeSuggestion]);
    }
  };

  const submitParcel = () => {
    const value = parcelIdentifier.trim();
    if (value.length < 5 || !PARCEL_IDENTIFIER_PATTERN.test(value)) {
      setParcelError(
        "Wpisz co najmniej 5 znaków. Dozwolone są cyfry oraz znaki: kropka, podkreślenie i ukośnik.",
      );
      return;
    }

    setParcelError(null);
    void onAnalyze({ method: "parcel_id", parcel_identifier: value });
  };

  const addAreaParcel = (value: string): boolean => {
    const error = validateNewParcel(value, areaIds);
    if (error) {
      setAreaError(error);
      return false;
    }
    setAreaIds((current) => [...current, value.trim()]);
    setAreaInput("");
    setAreaError(null);
    return true;
  };

  const submitArea = () => {
    if (areaIds.length < AREA_LIMITS.minParcels) {
      setAreaError(`Dodaj co najmniej ${AREA_LIMITS.minParcels} działki albo użyj zakładki „Identyfikator działki”.`);
      return;
    }
    setAreaError(null);
    void onAnalyze({ method: "parcels", parcel_identifiers: areaIds, label: areaLabel.trim() || null });
  };

  // Z zakładki pojedynczej działki: wpisany identyfikator trafia na listę terenu i panel przechodzi na listę.
  const moveParcelToArea = () => {
    if (!addAreaParcel(parcelIdentifier)) {
      setParcelError(validateNewParcel(parcelIdentifier, areaIds));
      return;
    }
    setParcelIdentifier("");
    setParcelError(null);
    setAreaMode("parcels");
    setActiveTab("area");
  };

  return (
    <section
      ref={panelRef}
      className={
        suggestionsOpen
          ? "search-panel search-panel-suggesting"
          : // Zakładki, których treść może być wyższa niż miejsce nad panelem warstw (teren, gmina i obręb, wynik
            // „działka w moim położeniu” w zakładce Mapa), leżą nad nim i przewijają się wewnątrz (#330, AU-211).
            activeTab === "area" || activeTab === "unit" || activeTab === "map"
            ? "search-panel search-panel-area"
            : "search-panel"
      }
      aria-label="Wybór działki do analizy"
    >
      <h2>Znajdź działkę</h2>
      <div className="tabs" role="tablist" aria-label="Metoda wyszukiwania">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={activeTab === tab.id}
            aria-controls={`search-${tab.id}`}
            className={activeTab === tab.id ? "tab tab-active" : "tab"}
            onClick={() => setActiveTab(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {activeTab === "map" && (
        <div id="search-map" role="tabpanel" className="panel-content">
          <p className="instruction">
            Kliknij wybrane miejsce na mapie. Współrzędne WGS84 zostaną wysłane
            bezpośrednio do analizy.
          </p>
          <LocateParcelControl loading={loading} onAnalyze={onAnalyze} />
        </div>
      )}

      {activeTab === "address" && (
        <div id="search-address" role="tabpanel" className="panel-content">
          {indexReady === false && <p className="inline-status" role="status">
            Wyszukiwanie ograniczone: indeks adresowy niezaimportowany
          </p>}
          <label htmlFor="address-query">Adres</label>
          <div className="address-field">
            <input
              ref={addressInputRef}
              id="address-query"
              type="search"
              autoComplete="off"
              value={addressQuery}
              disabled={loading}
              aria-autocomplete="list"
              aria-controls="address-suggestions"
              aria-activedescendant={
                activeSuggestion >= 0
                  ? `address-suggestion-${activeSuggestion}`
                  : undefined
              }
              placeholder="Np. Warszawa, Marszałkowska 1"
              onChange={(event) => setAddressQuery(event.target.value)}
              onKeyDown={handleAddressKeyDown}
            />
            {suggestions.length > 0 && (
              <ul id="address-suggestions" className="suggestions" role="listbox">
                {suggestions.map((suggestion, index) => (
                  <li key={suggestion.id}>
                    <button
                      id={`address-suggestion-${index}`}
                      type="button"
                      role="option"
                      aria-selected={activeSuggestion === index}
                      className={
                        activeSuggestion === index
                          ? "suggestion suggestion-active"
                          : "suggestion"
                      }
                      onMouseEnter={() => setActiveSuggestion(index)}
                      onFocus={() => setActiveSuggestion(index)}
                      onClick={() => chooseSuggestion(suggestion)}
                    >
                      <span>{suggestion.label}</span>
                      <small>
                        {RESULT_TYPE_LABELS[suggestion.result_type] ?? "Lokalizacja"}
                        {suggestion.address_parts.voivodeship
                          ? ` · ${suggestion.address_parts.voivodeship}`
                          : ""}
                      </small>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <p className="field-hint">
            Wybierz konkretną sugestię — samo wpisywanie nie uruchamia analizy.
          </p>
          {suggestionsLoading && <p className="inline-status">Szukam adresów…</p>}
          {suggestionsError && <p className="field-error">{suggestionsError}</p>}
          {!suggestionsLoading &&
            !suggestionsError &&
            suggestions.length === 0 &&
            resolvedSuggestionQuery === addressQuery.trim() && (
              <p className="inline-status" role="status">
                Brak podpowiedzi. Dopisz miejscowość, ulicę albo numer, aby
                zawęzić wyszukiwanie.
              </p>
            )}
        </div>
      )}

      {activeTab === "unit" && (
        <ParcelByUnitForm loading={loading} onAnalyze={onAnalyze} onSuggestingChange={setUnitSuggesting} />
      )}

      {activeTab === "parcel" && (
        <form
          id="search-parcel"
          role="tabpanel"
          className="panel-content"
          onSubmit={(event) => {
            event.preventDefault();
            submitParcel();
          }}
        >
          <label htmlFor="parcel-identifier">Identyfikator działki</label>
          <input
            id="parcel-identifier"
            value={parcelIdentifier}
            disabled={loading}
            placeholder="Np. 122101_1.0001.1234/2"
            onChange={(event) => {
              setParcelIdentifier(event.target.value);
              setParcelError(null);
            }}
          />
          {parcelError && <p className="field-error">{parcelError}</p>}
          <button className="primary-button" type="submit" disabled={loading}>
            {loading ? "Analizuję…" : "Analizuj działkę"}
          </button>
          <button className="secondary-button" type="button" disabled={loading} onClick={moveParcelToArea}>
            Dodaj do terenu{areaIds.length > 0 ? ` (${areaIds.length})` : ""}
          </button>
        </form>
      )}

      {activeTab === "area" && (
        <div id="search-area" role="tabpanel" className="panel-content">
          <div className="tabs" role="radiogroup" aria-label="Sposób wskazania terenu">
            <button
              type="button"
              role="radio"
              aria-checked={areaMode === "parcels"}
              className={areaMode === "parcels" ? "tab tab-active" : "tab"}
              onClick={() => setAreaMode("parcels")}
            >
              Kilka działek
            </button>
            <button
              type="button"
              role="radio"
              aria-checked={areaMode === "polygon"}
              className={areaMode === "polygon" ? "tab tab-active" : "tab"}
              onClick={() => setAreaMode("polygon")}
            >
              Rysuj wielokąt
            </button>
          </div>

          {areaMode === "parcels" && (
            <form
              onSubmit={(event) => {
                event.preventDefault();
                submitArea();
              }}
            >
              <p className="instruction">
                Dodaj {AREA_LIMITS.minParcels}–{AREA_LIMITS.maxParcels} działek (do {AREA_LIMITS.maxAreaHa} ha). Analiza
                obejmie sumę ich geometrii, a wynik zostanie rozbity na działki składowe.
              </p>
              <label htmlFor="area-parcel-identifier">Identyfikator kolejnej działki</label>
              <div className="area-add-row">
                <input
                  id="area-parcel-identifier"
                  value={areaInput}
                  disabled={loading}
                  placeholder="Np. 141801_4.0701.23/7"
                  onChange={(event) => {
                    setAreaInput(event.target.value);
                    setAreaError(null);
                  }}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") {
                      event.preventDefault();
                      addAreaParcel(areaInput);
                    }
                  }}
                />
                <button type="button" className="secondary-button" disabled={loading} onClick={() => addAreaParcel(areaInput)}>
                  Dodaj działkę
                </button>
              </div>
              {areaIds.length > 0 && (
                <ul className="area-parcel-list" aria-label="Działki terenu">
                  {areaIds.map((identifier) => (
                    <li key={identifier}>
                      <span>{identifier}</span>
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={loading}
                        aria-label={`Usuń działkę ${identifier}`}
                        onClick={() => setAreaIds((current) => current.filter((item) => item !== identifier))}
                      >
                        Usuń
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              <p className="field-hint" data-testid="area-count">
                Działek: {areaIds.length} / {AREA_LIMITS.maxParcels}
              </p>
              <label htmlFor="area-label">Nazwa terenu (opcjonalnie)</label>
              <input
                id="area-label"
                value={areaLabel}
                maxLength={120}
                disabled={loading}
                onChange={(event) => setAreaLabel(event.target.value)}
              />
              {areaError && (
                <p className="field-error" role="alert">
                  {areaError}
                </p>
              )}
              <button className="primary-button" type="submit" disabled={loading || areaIds.length < AREA_LIMITS.minParcels}>
                {loading ? "Analizuję…" : "Analizuj teren"}
              </button>
            </form>
          )}

          {areaMode === "polygon" && (
            <DrawPolygonControl map={map} loading={loading} onAnalyze={onAnalyze} onActiveChange={onDrawingChange} />
          )}
        </div>
      )}
    </section>
  );
}
