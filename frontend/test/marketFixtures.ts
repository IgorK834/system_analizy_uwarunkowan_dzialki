import type { MarketGroup, MarketResult } from "@/lib/types";

export function buildMarketGroup(overrides: Partial<MarketGroup> = {}): MarketGroup {
  return {
    kind: "land_unbuilt",
    label: "grunt niezabudowany",
    denominator: "powierzchnia gruntu nieruchomości",
    transaction_count: 12,
    free_market_count: 11,
    priced_count: 7,
    excluded: { MARKET_PARTIAL_SHARE: 2, MARKET_NO_PROPERTY_PRICE: 2 },
    non_market: { sprzedazPrzetargowa: 1 },
    period_start: "2025-02-10",
    period_end: "2026-09-30",
    statistics: { median: 1520.4, q1: 980.2, q3: 2310.9, minimum: 120.3, maximum: 5741.1 },
    median_area_sqm: 893,
    hidden_reason: null,
    min_sample_size: 5,
    ...overrides,
  };
}

export function buildMarketResult(overrides: Partial<MarketResult> = {}): MarketResult {
  return {
    schema_version: "1.1",
    status: "available",
    reason_code: null,
    query: {
      radius_m: 1000,
      window_months: 24,
      window_start: "2024-11-04",
      window_end: "2026-11-04",
      kinds: ["land_unbuilt"],
      currency: "PLN",
      price_basis: "brutto",
      price_unit: "PLN/m²",
      quantile_method: "interpolacja liniowa (typ 7)",
      date_basis: "data sporządzenia dokumentu (DOK_DATA)",
    },
    groups: [buildMarketGroup()],
    raw_rows: 100,
    duplicates_collapsed: 60,
    old_versions_dropped: 2,
    same_parcel_transactions: 1,
    area_unit: "m2",
    source_area_units: { land_unbuilt: "ha" },
    source: {
      source_id: "rcn_wfs",
      source_name: "Rejestr Cen Nieruchomości (usługa WFS GUGiK)",
      source_url: "https://mapy.geoportal.gov.pl/wss/service/rcn",
      fetched_at: "2026-11-04T12:00:00Z",
      confidence: 0.7,
      manual_review_required: true,
      data_as_of: null,
      data_as_of_reason: "Usługa RCN nie podaje daty zestawu danych; podano okres obserwacji (data dokumentu).",
    } as never,
    personal_data_policy: "Wyłącznie atrybuty nieosobowe.",
    interpretation_note: "To statystyka próby, nie wycena wskazanej działki.",
    warnings: [],
    ...overrides,
  };
}
