"use client";

import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";

import {
  ApiError,
  getUnitIndexStatus,
  listUnitObreby,
  searchUnits,
  verifyParcelByUnit,
} from "@/lib/api";
import type { AnalyzeRequest, ObrebItem, ParcelByUnitResponse, UnitSearchItem } from "@/lib/types";

type ParcelByUnitFormProps = {
  loading: boolean;
  onAnalyze: (payload: AnalyzeRequest) => void | Promise<void>;
  /** Lista gmin jest popoverem: rodzic podnosi panel nad kontrolki mapy, dopóki jest otwarta (AU-008). */
  onSuggestingChange?: (open: boolean) => void;
};

const UNIT_QUERY_MIN_LENGTH = 2;
const UNIT_QUERY_DEBOUNCE_MS = 250;
// Numer jak w ULDK: liczba z opcjonalnymi członami po ukośniku („23”, „23/8”); spacje wokół ukośnika są tolerowane.
const PARCEL_NUMBER_PATTERN = /^\d{1,6}(\s*[/\\]\s*\d{1,6}){0,2}$/;

/**
 * Gmina → obręb → numer działki (#330, AU-304). Identyfikator `TERYT_obręb.numer` składa serwer, który potwierdza go
 * w ULDK; analiza startuje dopiero po potwierdzeniu. Gmina to jednostka ewidencyjna PRG (np. „Góra Kalwaria - miasto”).
 */
export function ParcelByUnitForm({ loading, onAnalyze, onSuggestingChange }: ParcelByUnitFormProps) {
  const ids = useId();
  const [indexReady, setIndexReady] = useState<boolean | null>(null);
  const [unitQuery, setUnitQuery] = useState("");
  const [units, setUnits] = useState<UnitSearchItem[]>([]);
  const [activeUnit, setActiveUnit] = useState(-1);
  const [unitsLoading, setUnitsLoading] = useState(false);
  const [unitsError, setUnitsError] = useState<string | null>(null);
  const [unitsSearched, setUnitsSearched] = useState<string | null>(null);
  const [selectedUnit, setSelectedUnit] = useState<UnitSearchItem | null>(null);
  const [obreby, setObreby] = useState<ObrebItem[]>([]);
  const [obrebCode, setObrebCode] = useState("");
  const [obrebLoading, setObrebLoading] = useState(false);
  const [obrebError, setObrebError] = useState<string | null>(null);
  const [number, setNumber] = useState("");
  const [numberError, setNumberError] = useState<string | null>(null);
  const [verifying, setVerifying] = useState(false);
  const [verifyError, setVerifyError] = useState<string | null>(null);
  const [miss, setMiss] = useState<ParcelByUnitResponse | null>(null);
  const committedUnitRef = useRef<string | null>(null);
  const numberRef = useRef<HTMLInputElement | null>(null);
  const unitInputRef = useRef<HTMLInputElement | null>(null);
  const formRef = useRef<HTMLFormElement | null>(null);

  const listboxId = `${ids}-units`;
  const suggestionsOpen = units.length > 0;

  useEffect(() => {
    onSuggestingChange?.(suggestionsOpen);
    return () => onSuggestingChange?.(false);
  }, [suggestionsOpen, onSuggestingChange]);

  // Lista gmin jest popoverem (AU-008): kliknięcie poza formularzem ją zamyka, żeby nie zasłaniała mapy.
  useEffect(() => {
    if (!suggestionsOpen) return;
    const closeOnOutsidePointer = (event: PointerEvent) => {
      if (formRef.current && !formRef.current.contains(event.target as Node)) {
        setUnits([]);
        setActiveUnit(-1);
      }
    };
    document.addEventListener("pointerdown", closeOnOutsidePointer);
    return () => document.removeEventListener("pointerdown", closeOnOutsidePointer);
  }, [suggestionsOpen]);

  useEffect(() => {
    const controller = new AbortController();
    void getUnitIndexStatus(controller.signal).then(
      (status) => { if (!controller.signal.aborted) setIndexReady(status.ready); },
      () => { if (!controller.signal.aborted) setIndexReady(null); },
    );
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const query = unitQuery.trim();
    if (committedUnitRef.current === query) {
      committedUnitRef.current = null;
      setUnits([]);
      return;
    }
    if (query.length < UNIT_QUERY_MIN_LENGTH) {
      setUnits([]);
      setUnitsLoading(false);
      setUnitsError(null);
      setUnitsSearched(null);
      return;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setUnitsLoading(true);
      setUnitsError(null);
      try {
        const response = await searchUnits(query, controller.signal);
        setUnits(response.results);
        setUnitsSearched(query);
        setActiveUnit(-1);
      } catch (caught) {
        if (caught instanceof DOMException && caught.name === "AbortError") return;
        setUnits([]);
        setUnitsSearched(null);
        setUnitsError(caught instanceof ApiError ? caught.message : "Nie udało się pobrać listy gmin.");
      } finally {
        if (!controller.signal.aborted) setUnitsLoading(false);
      }
    }, UNIT_QUERY_DEBOUNCE_MS);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [unitQuery]);

  const chooseUnit = async (unit: UnitSearchItem) => {
    committedUnitRef.current = unit.label.trim();
    setUnitQuery(unit.label);
    setUnits([]);
    setActiveUnit(-1);
    setSelectedUnit(unit);
    setObreby([]);
    setObrebCode("");
    setObrebError(null);
    setMiss(null);
    setVerifyError(null);
    setObrebLoading(true);
    try {
      const response = await listUnitObreby(unit.code);
      setObreby(response.obreby);
      if (response.obreby.length === 1) setObrebCode(response.obreby[0].code);
    } catch (caught) {
      setObrebError(caught instanceof ApiError ? caught.message : "Nie udało się pobrać listy obrębów.");
    } finally {
      setObrebLoading(false);
    }
  };

  const handleUnitKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Escape" && units.length) {
      event.preventDefault();
      setUnits([]);
      setActiveUnit(-1);
    } else if (event.key === "ArrowDown" && units.length) {
      event.preventDefault();
      setActiveUnit((current) => (current >= units.length - 1 ? 0 : current + 1));
    } else if (event.key === "ArrowUp" && units.length) {
      event.preventDefault();
      setActiveUnit((current) => (current <= 0 ? units.length - 1 : current - 1));
    } else if (event.key === "Enter" && activeUnit >= 0) {
      event.preventDefault();
      void chooseUnit(units[activeUnit]);
    }
  };

  const resetSelection = (value: string) => {
    setUnitQuery(value);
    if (selectedUnit) {
      setSelectedUnit(null);
      setObreby([]);
      setObrebCode("");
      setMiss(null);
    }
  };

  const submit = async () => {
    setVerifyError(null);
    setMiss(null);
    if (!selectedUnit) {
      setVerifyError("Wybierz gminę z listy podpowiedzi.");
      unitInputRef.current?.focus();
      return;
    }
    if (!obrebCode) {
      setVerifyError("Wybierz obręb.");
      return;
    }
    if (!PARCEL_NUMBER_PATTERN.test(number.trim())) {
      setNumberError("Wpisz numer działki, np. 23 albo 23/8.");
      numberRef.current?.focus();
      return;
    }
    setNumberError(null);
    setVerifying(true);
    try {
      const response = await verifyParcelByUnit(obrebCode, number.trim());
      if (response.status === "available") {
        await onAnalyze({ method: "parcel_id", parcel_identifier: response.parcel_identifier });
      } else {
        setMiss(response);
      }
    } catch (caught) {
      setVerifyError(
        caught instanceof ApiError ? caught.message : "Nie udało się sprawdzić numeru działki. Spróbuj ponownie.",
      );
    } finally {
      setVerifying(false);
    }
  };

  const busy = loading || verifying;
  const selectedObreb = obreby.find((item) => item.code === obrebCode) ?? null;

  if (indexReady === false) {
    return (
      <div id="search-unit" role="tabpanel" className="panel-content">
        <p className="inline-status" role="status">
          Rejestr gmin i obrębów nie został jeszcze zaimportowany. Użyj zakładki „Identyfikator działki” albo adresu.
        </p>
      </div>
    );
  }

  return (
    <form
      ref={formRef}
      id="search-unit"
      role="tabpanel"
      className="panel-content"
      onSubmit={(event) => {
        event.preventDefault();
        void submit();
      }}
    >
      <label htmlFor={`${ids}-unit`}>Gmina</label>
      <div className="address-field">
        <input
          ref={unitInputRef}
          id={`${ids}-unit`}
          type="text"
          role="combobox"
          autoComplete="off"
          value={unitQuery}
          disabled={busy}
          aria-autocomplete="list"
          aria-expanded={suggestionsOpen}
          aria-controls={listboxId}
          aria-activedescendant={activeUnit >= 0 ? `${ids}-unit-${activeUnit}` : undefined}
          placeholder="Np. Góra Kalwaria"
          onChange={(event) => resetSelection(event.target.value)}
          onKeyDown={handleUnitKeyDown}
        />
        {suggestionsOpen && (
          <ul id={listboxId} className="suggestions" role="listbox" aria-label="Podpowiedzi gmin">
            {units.map((unit, index) => (
              <li key={unit.code} role="presentation">
                <button
                  id={`${ids}-unit-${index}`}
                  type="button"
                  role="option"
                  aria-selected={activeUnit === index}
                  className={activeUnit === index ? "suggestion suggestion-active" : "suggestion"}
                  onMouseEnter={() => setActiveUnit(index)}
                  onClick={() => void chooseUnit(unit)}
                >
                  <span>{unit.name}</span>
                  <small>{[unit.county_name, unit.voivodeship_name].filter(Boolean).join(" · ")}</small>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <p className="field-hint">Wpisz co najmniej {UNIT_QUERY_MIN_LENGTH} litery i wybierz gminę z listy.</p>
      {unitsLoading && <p className="inline-status">Szukam gmin…</p>}
      {unitsError && (
        <p className="field-error" role="alert">
          {unitsError}
        </p>
      )}
      {!unitsLoading && !unitsError && !suggestionsOpen && unitsSearched === unitQuery.trim() && !selectedUnit && (
        <p className="inline-status" role="status">
          Nie znaleziono takiej gminy. Sprawdź pisownię albo wpisz początek nazwy.
        </p>
      )}

      <label htmlFor={`${ids}-obreb`}>Obręb</label>
      <select
        id={`${ids}-obreb`}
        value={obrebCode}
        disabled={busy || !selectedUnit || obrebLoading || obreby.length === 0}
        onChange={(event) => {
          setObrebCode(event.target.value);
          setMiss(null);
          setVerifyError(null);
        }}
      >
        <option value="">{obrebLoading ? "Wczytuję obręby…" : selectedUnit ? "Wybierz obręb" : "Najpierw wybierz gminę"}</option>
        {obreby.map((obreb) => (
          <option key={obreb.code} value={obreb.code}>
            {obreb.label}
          </option>
        ))}
      </select>
      {obrebError && (
        <p className="field-error" role="alert">
          {obrebError}
        </p>
      )}
      {selectedUnit && !obrebLoading && !obrebError && obreby.length === 0 && (
        <p className="inline-status" role="status">
          Rejestr nie zawiera obrębów tej gminy.
        </p>
      )}

      <label htmlFor={`${ids}-number`}>Numer działki</label>
      <input
        ref={numberRef}
        id={`${ids}-number`}
        type="text"
        inputMode="text"
        autoComplete="off"
        value={number}
        disabled={busy}
        aria-invalid={numberError ? true : undefined}
        aria-describedby={numberError ? `${ids}-number-error` : `${ids}-number-hint`}
        placeholder="Np. 23/8"
        onChange={(event) => {
          setNumber(event.target.value);
          setNumberError(null);
          setMiss(null);
          setVerifyError(null);
        }}
      />
      <p id={`${ids}-number-hint`} className="field-hint">
        Numer jak w ewidencji gruntów: liczba, a przy działkach po podziale także ukośnik (23/8).
      </p>
      {numberError && (
        <p id={`${ids}-number-error`} className="field-error" role="alert">
          {numberError}
        </p>
      )}

      {miss && (
        <div className="field-error" role="alert" data-testid="unit-no-match">
          <p>
            Nie znaleziono działki {number.trim()} w obrębie {selectedObreb?.label ?? ""}. ULDK nie zwrócił takiej
            działki — sprawdź numer.
          </p>
          {miss.suggestions.length > 0 && (
            <p>
              Najbliższe istniejące numery:{" "}
              {miss.suggestions.map((suggestion) => (
                <button
                  key={suggestion}
                  type="button"
                  className="secondary-button"
                  onClick={() => {
                    setNumber(suggestion);
                    setMiss(null);
                    numberRef.current?.focus();
                  }}
                >
                  {suggestion}
                </button>
              ))}
            </p>
          )}
          {miss.suggestions.length === 0 && !miss.suggestions_complete && (
            <p>Nie udało się sprawdzić numerów z sąsiedztwa — usługa ULDK odpowiada z opóźnieniem.</p>
          )}
        </div>
      )}
      {verifyError && (
        <p className="field-error" role="alert">
          {verifyError}
        </p>
      )}
      {!miss && verifying && (
        <p className="inline-status" role="status">
          Sprawdzam numer w ULDK…
        </p>
      )}

      <button className="primary-button" type="submit" disabled={busy}>
        {verifying ? "Sprawdzam…" : loading ? "Analizuję…" : "Analizuj działkę"}
      </button>
    </form>
  );
}
