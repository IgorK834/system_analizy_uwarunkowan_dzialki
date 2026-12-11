import { describe, expect, it } from "vitest";
import { fallbackLabel } from "@/lib/labels";

import {
  exclusionLabel,
  formatAreaSqm,
  formatPeriod,
  formatRadius,
  formatUnitPrice,
  marketOrUnknown,
  marketReasonLabel,
  marketStatusLabel,
  nonMarketLabel,
} from "@/lib/market";
import { buildMarketResult } from "@/test/marketFixtures";

describe("market", () => {
  it("powierzchnia jest zawsze w m², a brak wartości nie jest zerem", () => {
    expect(formatAreaSqm(893)).toMatch(/^893 m²$/);
    expect(formatAreaSqm(10_000)).toMatch(/^10\s?000 m²$/);
    expect(formatAreaSqm(null)).toBe("nie określono");
    expect(formatAreaSqm(undefined)).toBe("nie określono");
  });

  it("statusy są rozłączne i żaden nie jest ceną ani pustym rynkiem", () => {
    expect(marketStatusLabel("available")).toBe("dane odczytane");
    expect(marketStatusLabel("no_match")).toContain("brak transakcji w zakresie");
    expect(marketStatusLabel("no_coverage")).toContain("brak pokrycia");
    expect(marketStatusLabel("unavailable")).toBe("usługa niedostępna");
    expect(marketStatusLabel(undefined)).toBe("nie ustalono");
  });

  it("kody powodów mają opis, a nieznany kod ma etykietę zastępczą", () => {
    expect(marketReasonLabel("MARKET_SAMPLE_TOO_SMALL")).toContain("próba jest za mała");
    expect(marketReasonLabel("MARKET_SERVICE_TIMEOUT")).toContain("limicie czasu");
    expect(marketReasonLabel("NIEZNANY")).toBe(fallbackLabel("reason"));
    expect(marketReasonLabel(null)).toBeNull();
    expect(exclusionLabel("MARKET_PARTIAL_SHARE")).toContain("udział ułamkowy");
    expect(exclusionLabel("X")).toBe(fallbackLabel("default"));
    expect(nonMarketLabel("sprzedazPrzetargowa")).toBe("sprzedaż przetargowa");
    expect(nonMarketLabel("inna")).toBe(fallbackLabel("default"));
  });

  it("brak sekcji to „nie ustalono”, nigdy „brak transakcji”", () => {
    expect(marketOrUnknown(undefined)).toEqual({ status: "unknown", reason_code: "SECTION_NOT_RECORDED" });
    expect(marketOrUnknown(buildMarketResult()).status).toBe("available");
  });

  it("formatowanie: cena bez miejsc po przecinku, brak wartości nie jest zerem, okres i promień", () => {
    expect(formatUnitPrice(21203.4)).toMatch(/21\s?203 PLN\/m²/);
    expect(formatUnitPrice(0)).toMatch(/^0 PLN\/m²$/); // prawdziwe 0 pozostaje zerem
    expect(formatUnitPrice(null)).toBe("nie określono");
    expect(formatUnitPrice(undefined)).toBe("nie określono");
    expect(formatPeriod("2025-02-10", "2026-09-30")).toBe("2025-02-10 – 2026-09-30");
    expect(formatPeriod("2025-02-10", "2025-02-10")).toBe("2025-02-10");
    expect(formatPeriod(null, null)).toBe("nie określono");
    expect(formatRadius(500)).toBe("500 m");
    expect(formatRadius(1000)).toBe("1 km");
    expect(formatRadius(1500)).toMatch(/1,5 km/);
  });
});
