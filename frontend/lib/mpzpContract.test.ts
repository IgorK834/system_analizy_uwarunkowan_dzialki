import { describe, expect, it } from "vitest";
import { fallbackLabel } from "@/lib/labels";

import {
  STATUS_LABELS,
  hasContract,
  parameterLabel,
  provisionLabel,
  provisionsByPage,
  statedValueText,
  summarizeStatuses,
} from "@/lib/mpzpContract";
import type { MpzpDescriptiveProvision, MpzpParameterStatus, MpzpStatedValue, MpzpZoneResult } from "@/lib/types";

function status(overrides: Partial<MpzpParameterStatus>): MpzpParameterStatus {
  return {
    parameter: "max_building_height_m",
    api_field: "max_building_height_m",
    status: "stated",
    reason_code: null,
    reason: null,
    values: [],
    basis_quote: null,
    basis_page_number: null,
    references_followed: false,
    manual_review_required: false,
    ...overrides,
  };
}

function provision(overrides: Partial<MpzpDescriptiveProvision>): MpzpDescriptiveProvision {
  return {
    kind: "prohibition",
    text: "zakaz zabudowy",
    quote: "zakaz zabudowy",
    page_number: 1,
    legal_unit_id: null,
    conditions: [],
    scope_kind: "zone_section",
    manual_review_required: false,
    review_status: null,
    parameter_index: 0,
    ...overrides,
  };
}

describe("kontrakt stanu parametrów MPZP", () => {
  it("ma etykietę dla każdego statusu i nazwy dla katalogu", () => {
    expect(Object.keys(STATUS_LABELS).sort()).toEqual(
      ["not_checked", "not_stated_in_text", "on_drawing", "stated", "unresolved"].sort(),
    );
    expect(parameterLabel("max_storeys")).toBe("Maksymalna liczba kondygnacji");
    expect(parameterLabel("nieznany")).toBe(fallbackLabel("parameter"));
    expect(provisionLabel("permission")).toBe("Dopuszczenie");
    expect(provisionLabel("inny")).toBe(fallbackLabel("default"));
  });

  it("zlicza statusy i rozpoznaje odpowiedź bez kontraktu", () => {
    const summary = summarizeStatuses([
      status({}),
      status({ status: "not_stated_in_text" }),
      status({ status: "not_stated_in_text" }),
      status({ status: "unresolved" }),
    ]);
    expect(summary).toEqual({ stated: 1, not_stated_in_text: 2, on_drawing: 0, unresolved: 1, not_checked: 0 });
    expect(hasContract({ parameter_statuses: [status({})] } as MpzpZoneResult)).toBe(true);
    expect(hasContract({} as MpzpZoneResult)).toBe(false);
    expect(hasContract({ parameter_statuses: [] } as unknown as MpzpZoneResult)).toBe(false);
  });

  it("formatuje wartość z jednostką, także zero, i brak wartości", () => {
    const value = (overrides: Partial<MpzpStatedValue>): MpzpStatedValue => ({
      value: 12.5,
      unit: "m",
      raw_value: null,
      quote: null,
      page_number: null,
      conditions: [],
      value_kind: "unconditional",
      scope_kind: null,
      manual_review_required: false,
      review_status: null,
      parameter_index: null,
      ...overrides,
    });
    expect(statedValueText(value({}))).toBe("12,5 m");
    expect(statedValueText(value({ value: 0, unit: null }))).toBe("0");
    expect(statedValueText(value({ value: "dach płaski", unit: null }))).toBe("dach płaski");
    expect(statedValueText(value({ value: null, unit: null }))).toBe("brak");
  });

  it("sortuje ustalenia wg strony stabilnie, a bez strony na końcu", () => {
    const ordered = provisionsByPage([
      provision({ text: "c", page_number: null }),
      provision({ text: "b", page_number: 5 }),
      provision({ text: "a", page_number: 2 }),
      provision({ text: "b2", page_number: 5 }),
    ]);
    expect(ordered.map((item) => item.text)).toEqual(["a", "b", "b2", "c"]);
  });
});
