import { describe, expect, it } from "vitest";

import {
  LABELS_VERSION,
  capitalizeFirst,
  evidenceReference,
  fallbackLabel,
  hasLabel,
  label,
  labelCategories,
  labelCategory,
  plainWarning,
  term,
} from "@/lib/labels";

const RAW_CODE = /[A-Za-z]+_[A-Za-z_]+/;

describe("słownik etykiet (AU-302)", () => {
  it("zawiera wymagane kategorie i wersję", () => {
    expect(LABELS_VERSION).toBeTruthy();
    for (const name of [
      "risk_type",
      "protection_type",
      "slope_class",
      "aspect",
      "profile",
      "parameter",
      "analysis_status",
      "quality_status",
      "freshness",
      "reason",
      "source",
    ]) {
      expect(labelCategories()).toContain(name);
      expect(Object.keys(labelCategory(name)).length).toBeGreaterThan(0);
    }
  });

  it("żadna etykieta nie jest surowym kodem ani nie zawiera „GDOS”", () => {
    for (const name of labelCategories()) {
      for (const [code, text] of Object.entries(labelCategory(name))) {
        expect(text.trim(), `${name}.${code}`).not.toBe("");
        if (/^[a-z]+_[a-z_]+$/.test(text)) throw new Error(`${name}.${code} → surowy kod`);
        expect(text, `${name}.${code}`).not.toMatch(/\bGDOS\b/);
      }
    }
    expect(label("source", "NMT_WCS")).not.toMatch(RAW_CODE);
  });

  it("zna etykiety typów ryzyka, formy ochrony, źródeł i profili", () => {
    expect(label("risk_type", "flood_zone")).toBe("strefa zagrożenia powodziowego");
    expect(hasLabel("source", "REJESTR_URBANISTYCZNY_WMS")).toBe(true);
    expect(label("source", "REJESTR_URBANISTYCZNY_WMS")).not.toMatch(RAW_CODE);
    expect(hasLabel("protection_type", "rezerwat_przyrody")).toBe(true);
  });

  it("nieznany kod daje etykietę zastępczą kategorii, nie surowy kod", () => {
    for (const name of labelCategories()) {
      const result = label(name, "KOD_SPOZA_SLOWNIKA_xyz");
      expect(result).toBe(fallbackLabel(name));
      expect(result).not.toMatch(RAW_CODE);
    }
    expect(fallbackLabel("nieistniejaca")).toBeTruthy();
    expect(label("reason", null)).toBe(fallbackLabel("reason"));
    expect(label("reason", "  ")).toBe(fallbackLabel("reason"));
  });

  it("tekst już czytelny przechodzi bez zmian", () => {
    expect(label("reason", "Brak danych dla działki")).toBe("Brak danych dla działki");
  });

  it("terminy: GDOŚ, Wydanie, Stan na", () => {
    expect(term("gdos")).toBe("GDOŚ");
    expect(term("release")).toBe("Wydanie");
    expect(term("as_of")).toBe("Stan na");
    expect(() => term("brak")).toThrow();
  });

  it("evidenceReference ukrywa nazwy pól", () => {
    expect(evidenceReference("data_release:12;sha256:abc")).toBe("Wydanie #12; SHA-256: abc");
    expect(evidenceReference("inne:1")).toBe("inne:1");
    expect(evidenceReference(null)).toBe("");
  });

  it("capitalizeFirst i plainWarning", () => {
    expect(capitalizeFirst("ąbc")).toBe("Ąbc");
    expect(plainWarning("boundary_touch: działka styka się z granicą.")).toBe("Działka styka się z granicą.");
    expect(plainWarning("Zwykły tekst: bez prefiksu")).toBe("Zwykły tekst: bez prefiksu");
  });
});
