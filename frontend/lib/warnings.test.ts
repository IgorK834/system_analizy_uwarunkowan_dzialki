import { describe, expect, it } from "vitest";

import parity from "../../shared/warnings-parity.json";
import { describeConfidence } from "@/lib/confidence";
import { SEVERITY_CAPS, consolidateWarnings, uniqueSources } from "@/lib/warnings";
import type { SourceMetadata, WarningMessage } from "@/lib/types";

type Case = {
  name: string;
  warnings: WarningMessage[];
  sources: Array<Partial<SourceMetadata> & { source_name: string; confidence: number; manual_review_required: boolean }>;
  expected_warnings: Array<{ code: string; codes: string[]; severity: string; sections: string[]; message?: string }>;
  expected_source_names: string[];
  expected_source_confidence?: number[];
};

const CASES = parity.cases as unknown as Case[];

describe("grupowanie ostrzeżeń i deduplikacja źródeł — wspólne przypadki z backendem", () => {
  it.each(CASES.map((item) => [item.name, item] as const))("%s", (_name, item) => {
    const result = consolidateWarnings(item.warnings);
    expect(result).toHaveLength(item.expected_warnings.length);
    result.forEach((warning, index) => {
      const expected = item.expected_warnings[index];
      expect(warning.code).toBe(expected.code);
      expect(warning.codes).toEqual(expected.codes);
      expect(warning.severity).toBe(expected.severity);
      expect(warning.sections).toEqual(expected.sections);
      if (expected.message) expect(warning.message).toBe(expected.message);
    });
    const sources = uniqueSources(item.sources.map((source) => ({ source_url: null, fetched_at: null, response_status: null, ...source })));
    expect(sources.map((source) => source.source_name)).toEqual(item.expected_source_names);
    if (item.expected_source_confidence) expect(sources.map((source) => source.confidence)).toEqual(item.expected_source_confidence);
  });

  it("tabela ograniczeń poziomu jest taka sama jak w backendzie", () => {
    expect(Object.fromEntries(SEVERITY_CAPS)).toEqual({
      OUZ_DATA_UNAVAILABLE: "info",
      OUZ_GEOMETRY_UNAVAILABLE: "warning",
      POG_SCENARIO_UNKNOWN: "warning",
      POG_VECTOR_DATA_REQUIRED: "warning",
    });
  });

  it("jest idempotentne", () => {
    const once = consolidateWarnings(CASES[0].warnings);
    expect(consolidateWarnings(once)).toEqual(once);
  });
});

describe("jedna metryka pewności", () => {
  it.each([
    [1, false, "wysoka"],
    [1, true, "wymaga weryfikacji"],
    [0.6, false, "średnia"],
    [0.2, false, "niska"],
    [null, false, "wymaga weryfikacji"],
  ] as const)("%s / weryfikacja=%s → %s", (confidence, review, expected) => {
    expect(describeConfidence(confidence, review)).toBe(expected);
  });
});
