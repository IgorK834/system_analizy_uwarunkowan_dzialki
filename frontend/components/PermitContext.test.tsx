import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { PermitContext } from "@/components/PermitContext";
import { buildPermitsResult } from "@/test/optionalFixtures";

describe("PermitContext", () => {
  it("bez potwierdzonego kanału: urzędowy link, ograniczenia i komunikat, że to nie brak pozwoleń", () => {
    render(<PermitContext value={buildPermitsResult()} />);
    expect(screen.getByTestId("permit-status")).toHaveTextContent("źródło niedostępne — kanał plików GUNB nie jest potwierdzony w katalogu źródeł");
    expect(screen.getByTestId("permit-status")).toHaveTextContent("to nie jest brak pozwoleń");
    const link = screen.getByTestId("permit-official-link");
    expect(link).toHaveAttribute("href", "https://wyszukiwarka.gunb.gov.pl/");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByText("Ograniczenia")).toBeInTheDocument();
    expect(screen.getByText(/rozstrzygnięcia I instancji/)).toBeInTheDocument();
    expect(screen.getAllByText(/Niedostępność źródła nie oznacza braku pozwoleń/, { selector: "p.manual-review" }).length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("rekordy: wniosek, decyzja i uchylenie osobno, z metodą dopasowania i linkiem urzędowym", () => {
    const common = { authority: "Prezydent Miasta Kraków", parcel_identifier: null, location: null };
    render(
      <PermitContext
        value={buildPermitsResult({
          status: "available", reason_code: null, contract_status: "confirmed",
          items: [
            { ...common, permit_id: "W1", document_kind: "application", document_kind_label: "wniosek o pozwolenie na budowę", status: "pending", status_label: "w trakcie rozpatrywania", document_date: "2025-01-10", official_url: "https://wyszukiwarka.gunb.gov.pl/wniosek/1", match_method: "parcel_id", confidence: "high", match_note: "zgodny identyfikator działki" },
            { ...common, permit_id: "D1", document_kind: "decision", document_kind_label: "decyzja o pozwoleniu na budowę", status: "revoked", status_label: "uchylone (wyeliminowane z obiegu prawnego)", document_date: "2025-09-01", official_url: null, match_method: "address_candidate", confidence: "low", match_note: "zgodny adres — kandydat, nie pewna zgodność" },
          ],
          warnings: [],
        })}
      />,
    );
    expect(screen.getByTestId("permit-W1")).toHaveTextContent("wniosek o pozwolenie na budowę");
    expect(screen.getByTestId("permit-W1")).toHaveTextContent("w trakcie rozpatrywania");
    expect(screen.getByTestId("permit-W1")).toHaveTextContent("zgodny identyfikator działki (pewne)");
    expect(screen.getByTestId("permit-W1").querySelector("a")).toHaveAttribute("href", "https://wyszukiwarka.gunb.gov.pl/wniosek/1");
    expect(screen.getByTestId("permit-D1")).toHaveTextContent("uchylone");
    expect(screen.getByTestId("permit-D1")).toHaveTextContent("zgodny adres (kandydat, niepewne)");
    expect(screen.getByTestId("permit-D1")).toHaveTextContent("nie określono"); // brak linku nie jest wymyślany
  });

  it("wielokąt jest „nie dotyczy”, a starsza odpowiedź „nie ustalono”; niebezpieczny link nie jest klikalny", () => {
    const { rerender } = render(
      <PermitContext value={buildPermitsResult({ status: "no_coverage", reason_code: "PERMITS_NOT_APPLICABLE_NO_PARCEL", warnings: [] })} />,
    );
    expect(screen.getByTestId("permit-status")).toHaveTextContent("nie dotyczy");
    expect(screen.queryByText(/Pozwoleń nie ustalono w pełni/)).not.toBeInTheDocument();
    rerender(<PermitContext value={null} />);
    expect(screen.getByTestId("permit-status")).toHaveTextContent("nie ustalono — zapis sprzed tej sekcji — brak informacji (nie oznacza braku obiektów)");
    rerender(<PermitContext value={buildPermitsResult({ official_url: "javascript:alert(1)" })} />);
    expect(screen.queryByTestId("permit-official-link")).not.toBeInTheDocument();
  });

  it("kanał plików GUNB: zakres, kategoria, kubatura, użyte pliki z datą stanu i niepełne pokrycie", () => {
    const common = { authority: "Starosta Powiatu Wadowice", parcel_identifier: "121801_5.0007.1552/32", location: null, official_url: null };
    render(
      <PermitContext
        value={buildPermitsResult({
          status: "available", reason_code: null, contract_status: "confirmed",
          items: [
            {
              ...common, permit_id: "ST-MA-WA/WNIOSEK/12804/2025", document_kind: "decision", document_kind_label: "decyzja o pozwoleniu na budowę",
              status: "registered", status_label: "decyzja zarejestrowana w pliku GUNB (plik nie rozróżnia pozwolenia, odmowy ani uchylenia)",
              document_date: "2025-08-18", match_method: "parcel_id", confidence: "high", match_note: "zgodny identyfikator działki",
              scope: "budowa nowego/nowych obiektów budowlanych", category: "I", volume_m3: 802.2,
            },
            {
              ...common, permit_id: "Z-2", document_kind: "notification", document_kind_label: "zgłoszenie zamierzenia budowlanego",
              status: "no_objection", status_label: "brak sprzeciwu", document_date: null, match_method: "parcel_id", confidence: "high",
              match_note: "zgodny identyfikator działki", scope: null, category: null, volume_m3: null,
            },
          ],
          documents_total: 61,
          coverage: [
            { partition_key: "woj-12", label: "decyzje województwa (TERYT 12)", source_file: "wynik_malopolskie.zip", source_last_modified: "2026-11-04T22:35:36Z", imported_at: "2026-11-05T09:00:00Z", rows_stored: 525200, latest_document_date: "2026-11-04" },
          ],
          missing_partitions: ["zgl-2016-2021"],
          warnings: [],
        })}
      />,
    );
    const decision = screen.getByTestId("permit-ST-MA-WA/WNIOSEK/12804/2025");
    expect(decision).toHaveTextContent("budowa nowego/nowych obiektów budowlanych");
    expect(decision).toHaveTextContent("kategoria I");
    expect(decision).toHaveTextContent("802 m³");
    expect(decision).toHaveTextContent("nie rozróżnia pozwolenia, odmowy ani uchylenia");
    const notification = screen.getByTestId("permit-Z-2");
    expect(notification).not.toHaveTextContent("m³"); // brak kubatury to „nie określono”, nie 0 m³
    expect(notification).toHaveTextContent("nie określono");
    expect(screen.getByText(/pokazano 2 z 61/)).toBeInTheDocument();
    expect(screen.getByTestId("permit-coverage")).toHaveTextContent("wynik_malopolskie.zip, stan pliku 2026-11-04, rekordów 525");
    expect(screen.getByTestId("permit-missing")).toHaveTextContent("zgl-2016-2021");
  });

  it.each([
    ["no_coverage", "PERMITS_PARTITION_NOT_IMPORTED", "plik GUNB dla tego województwa nie został zaimportowany"],
    ["no_match", "PERMITS_NO_DOCUMENTS_FOR_PARCEL", "nie oznacza braku pozwoleń"],
    ["unavailable", "PERMITS_STORE_UNAVAILABLE", "baza zaimportowanych plików jest niedostępna"],
  ] as const)("status %s (%s) nigdy nie znaczy „brak pozwoleń”", (status, reason, text) => {
    render(<PermitContext value={buildPermitsResult({ status, reason_code: reason, contract_status: "confirmed", warnings: [] })} />);
    expect(screen.getByTestId("permit-status")).toHaveTextContent(text);
    expect(screen.getByText(/Pozwoleń nie ustalono w pełni/)).toBeInTheDocument();
  });
});
