import { describe, expect, it } from "vitest";
import { fallbackLabel } from "@/lib/labels";

import {
  additionalOrUnknown,
  additionalReasonLabel,
  additionalStatusLabel,
  formatDbClass,
  formatHours,
  formatRatio,
  formatSharePct,
  formatSqm,
  noiseIndicatorLabel,
} from "@/lib/additional";
import { buildAdditionalResult } from "@/test/additionalFixtures";

describe("additional", () => {
  it("statusy i powody mają opisy; research nie jest brakiem ograniczenia", () => {
    expect(additionalStatusLabel("research")).toContain("poza wnioskami");
    expect(additionalStatusLabel("no_match")).toBe("brak przecięcia");
    expect(additionalStatusLabel(undefined)).toBe("nie ustalono");
    expect(additionalReasonLabel("ADDITIONAL_CATEGORY_RESEARCH_ONLY")).toContain("brak oceny nie oznacza braku ograniczenia");
    expect(additionalReasonLabel("SUNLIGHT_SLOPE_UNAVAILABLE")).toContain("nie znaczy: teren płaski");
    expect(additionalReasonLabel("X")).toBe(fallbackLabel("reason"));
    expect(additionalReasonLabel(null)).toBeNull();
  });

  it("brak sekcji to „nie ustalono”, a nie pusta lista klas", () => {
    expect(additionalOrUnknown(undefined)).toEqual({ categories: [], unknown: true });
    expect(additionalOrUnknown(buildAdditionalResult()).categories).toHaveLength(8);
  });

  it("formatowanie godzin, współczynnika i powierzchni: brak wartości nie jest zerem", () => {
    expect(formatHours(16.783)).toBe("16 h 47 min");
    expect(formatHours(7.7)).toBe("7 h 42 min");
    expect(formatHours(11.9999)).toBe("12 h 00 min");
    expect(formatHours(0)).toBe("0 h 00 min");
    expect(formatHours(null)).toBe("nie określono");
    expect(formatRatio(0.974)).toBe("0,97");
    expect(formatRatio(0)).toBe("0,00");
    expect(formatRatio(undefined)).toBe("nie określono");
    expect(formatSqm(3600)).toMatch(/3\s?600 m²/);
    expect(formatSqm(null)).toBe("nie określono");
  });
});

describe("hałas: klasy dB", () => {
  it("klasa ma granice, a brak granicy nie jest zerem", () => {
    expect(formatDbClass(70, 74)).toBe("70–74 dB");
    expect(formatDbClass(75, null)).toBe("od 75 dB");
    expect(formatDbClass(null, 54)).toBe("do 54 dB");
    expect(formatDbClass(null, null)).toBe("nie określono");
    expect(formatDbClass(0, 0)).toBe("0–0 dB"); // zero ze źródła jest wartością, a nie brakiem
    expect(noiseIndicatorLabel("Lnight")).toBe("Lnight (noc)");
    expect(noiseIndicatorLabel("X")).toBe("X");
    expect(formatSharePct(12.345)).toBe("12,3%");
  });
});
