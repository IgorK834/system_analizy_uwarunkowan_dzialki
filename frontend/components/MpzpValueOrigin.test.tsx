import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { MpzpZoneCard } from "@/components/MpzpZoneCard";
import type {
  MpzpDescriptiveProvision,
  MpzpParameterEvidence,
  MpzpParameterStatus,
  MpzpStatedValue,
  MpzpZoneResult,
} from "@/lib/types";
import { contrastRatio, declarations, resolveColor } from "@/test/contrast";
import { REFERENCE_TRACE, indexRef } from "@/test/mpzpSelectionFixtures";

function evidence(overrides: Partial<MpzpParameterEvidence> = {}): MpzpParameterEvidence {
  return {
    name: "max_building_height_m",
    normalized_value: 9,
    raw_value: "9 m",
    unit: "m",
    evidence_text: "maksymalna wysokość 9 m",
    page_number: 17,
    segment_id: null,
    legal_unit_id: null,
    document_sha256: "d".repeat(64),
    document_version_id: 1,
    parser_version: "mpzp-parser/3.0-det",
    extraction_method: "pdf_text",
    confidence: 0.8,
    conflict_group_id: null,
    manual_review_required: false,
    ...overrides,
  };
}

function stated(overrides: Partial<MpzpStatedValue> = {}): MpzpStatedValue {
  return {
    value: 9,
    unit: "m",
    raw_value: null,
    quote: "9 m",
    page_number: 17,
    conditions: [],
    value_kind: "unconditional",
    scope_kind: "zone_section",
    manual_review_required: false,
    review_status: null,
    parameter_index: 0,
    ...overrides,
  };
}

function status(overrides: Partial<MpzpParameterStatus> = {}): MpzpParameterStatus {
  return {
    parameter: "max_building_height_m",
    api_field: null,
    status: "stated",
    reason_code: null,
    reason: null,
    values: [stated()],
    basis_quote: null,
    basis_page_number: null,
    references_followed: true,
    manual_review_required: false,
    ...overrides,
  };
}

function zone(overrides: Partial<MpzpZoneResult> = {}): MpzpZoneResult {
  return {
    zone_symbol: "MN.1",
    primary_use: null,
    supplementary_use: null,
    max_building_height_m: null,
    max_floors: null,
    min_biologically_active_pct: null,
    max_floor_area_ratio: null,
    min_floor_area_ratio: null,
    max_building_coverage_pct: null,
    intersection_area_sqm: null,
    intersection_pct: null,
    is_dominant: false,
    source: {
      source_name: "MPZP_BIP",
      source_url: null,
      fetched_at: "2026-11-20T08:00:00Z",
      response_status: null,
      confidence: 0.8,
      manual_review_required: false,
    },
    assignment_method: "document_candidate",
    parameters: [],
    manual_review_required: false,
    ...overrides,
  };
}

function renderZone(value: MpzpZoneResult) {
  return render(
    <ul>
      <MpzpZoneCard zone={value} />
    </ul>,
  );
}

describe("MpzpZoneCard — pochodzenie wartości z indeksu aktów (MP-06, ADR-037)", () => {
  it.each([
    ["auto", "odczyt automatyczny", "odczyt automatyczny"],
    ["auto_agreed", "odczyt automatyczny", "odczyt automatyczny"],
    ["needs_review", "wymaga przeglądu", "wymaga przeglądu"],
    ["reviewed", "sprawdzone", "sprawdzone"],
  ] as const)("status %s ma etykietę „%s” z danymi odczytu w szczegółach", (reviewStatus, label, apiLabel) => {
    renderZone(
      zone({
        parameters: [evidence({ index_ref: indexRef({ review_status: reviewStatus, review_label: apiLabel }) })],
      }),
    );
    const mark = screen.getByTestId("index-ref");
    expect(mark).toHaveAttribute("data-review-status", reviewStatus);
    expect(within(mark).getByTestId("index-ref-label")).toHaveTextContent(label);
    // Szczegóły (data odczytu, wersja) są w zwiniętym <details>, nie w głównym widoku.
    const details = mark.querySelector("details");
    expect(details).not.toHaveAttribute("open");
    expect(within(mark).getByTestId("index-ref-facts")).toHaveTextContent("20.11.2026");
    expect(within(mark).getByTestId("index-ref-facts")).toHaveTextContent("#17");
    expect(within(mark).getByTestId("index-ref-facts")).toHaveTextContent("#903");
  });

  it("wartość needs_review jest odróżniona znakiem, klasą i atrybutem wiersza (nie tylko kolorem)", () => {
    renderZone(
      zone({
        parameters: [
          evidence({ index_ref: indexRef({ review_status: "needs_review", review_label: "wymaga przeglądu" }) }),
          evidence({ name: "max_storeys", index_ref: indexRef({ review_status: "auto" }) }),
        ],
      }),
    );
    const rows = screen.getAllByRole("row").filter((row) => row.hasAttribute("data-value-kind"));
    expect(rows[0]).toHaveAttribute("data-needs-index-review", "true");
    expect(rows[1]).not.toHaveAttribute("data-needs-index-review");
    const marks = screen.getAllByTestId("index-ref-label");
    expect(marks[0]).toHaveTextContent("⚠");
    expect(marks[0]).toHaveTextContent("Dwa odczyty automatyczne różnią się");
    expect(marks[1]).not.toHaveTextContent("⚠");
  });

  it("szczegóły odczytu są natywnym rozwinięciem i mają nazwę dla czytnika ekranu", async () => {
    const user = userEvent.setup();
    renderZone(zone({ parameters: [evidence({ index_ref: indexRef({ review_status: "needs_review", review_label: "wymaga przeglądu" }) })] }));
    const summary = screen.getByText("szczegóły odczytu");
    expect(summary).toHaveAttribute("aria-label", "Szczegóły odczytu: wymaga przeglądu");
    // Natywny <summary> w <details>: przeglądarka daje fokus Tab oraz Enter/Spacja; jsdom tego nie emuluje.
    expect(summary.tagName).toBe("SUMMARY");
    expect(summary).not.toHaveAttribute("tabindex");
    await user.click(summary);
    expect(summary.closest("details")).toHaveAttribute("open");
    await user.click(summary);
    expect(summary.closest("details")).not.toHaveAttribute("open");
  });

  it("wersja niezweryfikowana pokazuje datę ostatniego udanego sprawdzenia, a przeniesiony przegląd — źródło", () => {
    renderZone(
      zone({
        parameters: [
          evidence({
            index_ref: indexRef({
              review_status: "reviewed",
              review_label: "sprawdzone",
              unverified_since: "2026-11-20T00:00:00Z",
              review_carried_from: 41,
            }),
          }),
        ],
      }),
    );
    expect(screen.getByTestId("index-ref-unverified")).toHaveTextContent("niezweryfikowana od 20.11.2026");
    expect(screen.getByTestId("index-ref-facts")).toHaveTextContent("Przegląd przeniesiony z wartości#41");
  });

  it("wersja zweryfikowana nie ma oznaczenia niezweryfikowania", () => {
    renderZone(zone({ parameters: [evidence({ index_ref: indexRef({ review_status: "auto" }) })] }));
    expect(screen.queryByTestId("index-ref-unverified")).toBeNull();
  });

  it("wartość bez index_ref (tor w żądaniu) nie ma oznaczenia", () => {
    renderZone(zone({ parameters: [evidence()] }));
    expect(screen.queryByTestId("index-ref")).toBeNull();
  });

  it("oznaczenie jest też przy wartości w tabeli stanu i przy ustaleniu opisowym", () => {
    const provision: MpzpDescriptiveProvision = {
      kind: "primary_use",
      text: "zabudowa mieszkaniowa",
      quote: "przeznaczenie podstawowe: zabudowa mieszkaniowa",
      page_number: 3,
      legal_unit_id: null,
      conditions: [],
      scope_kind: "zone_section",
      manual_review_required: false,
      review_status: null,
      parameter_index: null,
      index_ref: indexRef({ review_status: "reviewed", review_label: "sprawdzone" }),
    };
    renderZone(
      zone({
        contract_version: "1.0",
        parameter_statuses: [status({ values: [stated({ index_ref: indexRef({ review_status: "needs_review", review_label: "wymaga przeglądu" }) })] })],
        descriptive_provisions: [provision],
      }),
    );
    const row = screen.getByTestId("parameter-statuses").querySelector("tr[data-parameter]");
    expect(row).toHaveAttribute("data-needs-index-review", "true");
    expect(within(row as HTMLElement).getByTestId("index-ref-label")).toHaveTextContent("wymaga przeglądu");
    expect(within(screen.getByTestId("descriptive-provisions")).getByTestId("index-ref-label")).toHaveTextContent("sprawdzone");
  });

  it("kontrast oznaczeń spełnia WCAG AA dla tekstu", () => {
    for (const selector of [".index-ref-needs_review .index-ref-label", ".index-ref-reviewed .index-ref-label", ".index-ref-auto .index-ref-label", ".via-reference-label"]) {
      const rule = declarations(selector);
      const background = rule.background ? resolveColor(rule.background) : "#ffffff";
      expect(contrastRatio(resolveColor(rule.color), background), selector).toBeGreaterThanOrEqual(4.5);
    }
  });
});

describe("MpzpZoneCard — wartość z odwołania i status „na rysunku” (MP-11)", () => {
  it("wartość z odwołania ma znacznik „z § …” i dwa cytaty ze stronami w rozwinięciu", () => {
    renderZone(zone({ parameters: [evidence({ via_reference: REFERENCE_TRACE })] }));
    const mark = screen.getByTestId("via-reference");
    expect(mark).toHaveAttribute("data-reference-role", "value_at_target");
    expect(within(mark).getByTestId("via-reference-label")).toHaveTextContent("z § 11 ust. 2 pkt 8");
    expect(within(mark).getByTestId("via-reference-from")).toHaveTextContent("Miejsce odwołania (str. 14)");
    expect(within(mark).getByTestId("via-reference-from")).toHaveTextContent("zgodnie z § 11 ust. 2 pkt 8");
    expect(within(mark).getByTestId("via-reference-to")).toHaveTextContent("Miejsce docelowe § 11 ust. 2 pkt 8 (str. 17)");
    expect(within(mark).getByTestId("via-reference-to")).toHaveTextContent("maksymalna wysokość budynków mieszkalnych 9 m");
    expect(mark.querySelector("details")).not.toHaveAttribute("open");
  });

  it("wyjątek jest oznaczony jako nie-bezwarunkowy", () => {
    renderZone(
      zone({
        parameters: [evidence({ via_reference: { ...REFERENCE_TRACE, role: "exception", hops: [{ ...REFERENCE_TRACE.hops[0], address: null }] } })],
      }),
    );
    expect(screen.getByTestId("via-reference-label")).toHaveTextContent("z wyjątku");
    expect(screen.getByTestId("via-reference-label")).toHaveTextContent("nie jest ustaleniem bezwarunkowym");
  });

  it("w tabeli stanu wartość z odwołania ma ten sam znacznik, a rozwinięcie jest natywnym <details>", async () => {
    const user = userEvent.setup();
    renderZone(zone({ contract_version: "1.0", parameter_statuses: [status({ values: [stated({ via_reference: REFERENCE_TRACE })] })] }));
    const table = screen.getByTestId("parameter-statuses");
    const summary = within(table).getByText("odwołanie");
    expect(summary.tagName).toBe("SUMMARY");
    await user.click(summary);
    expect(summary.closest("details")).toHaveAttribute("open");
    expect(within(table).getByTestId("via-reference-to")).toBeInTheDocument();
  });

  it("status on_drawing: czytelny tekst, cytat odwołania do rysunku i kod powodu", () => {
    renderZone(
      zone({
        contract_version: "1.0",
        parameter_statuses: [
          status({
            parameter: "setback_m",
            status: "on_drawing",
            reason_code: "ON_DRAWING_REFERENCE",
            reason: "Klauzula odsyła do rysunku planu.",
            values: [],
            basis_quote: "nieprzekraczalne linie zabudowy wskazano na rysunku planu",
            basis_page_number: 12,
          }),
        ],
      }),
    );
    const row = screen.getByTestId("parameter-statuses").querySelector('tr[data-status="on_drawing"]') as HTMLElement;
    expect(row).toHaveAttribute("data-reason-code", "ON_DRAWING_REFERENCE");
    expect(row).toHaveTextContent("do sprawdzenia na rysunku planu");
    expect(within(row).getByTestId("missing-hint")).toHaveTextContent("wartości nie odczytano z tekstu");
    expect(within(row).getByTestId("status-basis")).toHaveTextContent("Odwołanie do rysunku planu (str. 12)");
  });

  it("REFERENCE_NOT_RESOLVED i NOT_IN_SECTION_OR_REFERENCED_TEXT mają własne teksty", () => {
    renderZone(
      zone({
        contract_version: "1.0",
        parameter_statuses: [
          status({ parameter: "max_storeys", status: "unresolved", reason_code: "REFERENCE_NOT_RESOLVED", reason: null, values: [], basis_quote: "zgodnie z § 40", basis_page_number: 9 }),
          status({ parameter: "setback_m", status: "not_stated_in_text", reason_code: "NOT_IN_SECTION_OR_REFERENCED_TEXT", reason: null, values: [], basis_quote: "§ 7", basis_page_number: 5 }),
        ],
      }),
    );
    const unresolved = screen.getByTestId("parameter-statuses").querySelector('tr[data-status="unresolved"]') as HTMLElement;
    expect(within(unresolved).getByTestId("missing-hint")).toHaveTextContent("nie udało się jednoznacznie odnaleźć");
    expect(within(unresolved).getByTestId("status-basis")).toHaveTextContent("Odwołanie, którego nie rozwiązano (str. 9): „zgodnie z § 40”");
    const absent = screen.getByTestId("parameter-statuses").querySelector('tr[data-status="not_stated_in_text"]') as HTMLElement;
    expect(within(absent).getByTestId("missing-hint")).toHaveTextContent("ani w sekcji strefy, ani w przepisach, do których sekcja odsyła");
  });
});
