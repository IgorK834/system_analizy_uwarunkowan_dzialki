import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { LandslidesCard } from "@/components/LandslidesCard";
import { LANDSLIDES_DISCLAIMER, landslideMapFeatures, landslidesOrUnknown } from "@/lib/landslides";
import type { LandslidesResult } from "@/lib/types";

const AVAILABLE: LandslidesResult = {
  schema_version: "1.1",
  status: "available",
  reason_code: null,
  distance_reference: "parcel_polygon_to_landslide_zone_boundary",
  radius_m: 500,
  candidate_limit: 200,
  summary: {
    count: 2,
    activity_zone_count: 2,
    continuous_count: 0,
    periodic_count: 1,
    inactive_count: 1,
    threatened_area_count: 0,
    within_or_near_count: 0,
    nearest_distance_m: 30,
    nearest_active_distance_m: 70,
    nearest_threatened_distance_m: null,
  },
  items: [
    {
      item_id: "a1",
      kind: "activity_zone",
      activity_class: "inactive",
      landslide_id: "14-18-0001",
      distance_m: 30,
      relation: "outside",
      geometry_geojson: { type: "Feature", geometry: null, properties: {} },
    },
    {
      item_id: "a2",
      kind: "activity_zone",
      activity_class: "periodic",
      landslide_id: "14-18-0002",
      distance_m: 70,
      relation: "outside",
      geometry_geojson: null,
    },
  ],
  items_truncated: false,
  parcel_in_register: true,
  search_area_within_coverage: true,
  communes: [
    { teryt: "1418011", name: "Góra Kalwaria", county: "piaseczyński", voivodeship: "mazowieckie", completion_year: 2012, field_currency: "2011" },
  ],
  interpretation_note: LANDSLIDES_DISCLAIMER,
  source: null,
  warnings: [],
};

describe("LandslidesCard", () => {
  it("pokazuje odległości, klasy aktywności, tabelę i zastrzeżenie o skali", () => {
    render(<LandslidesCard value={AVAILABLE} />);
    expect(screen.getByTestId("landslides-status")).toHaveAttribute("data-status", "available");
    expect(screen.getByTestId("landslides-count")).toHaveTextContent("2");
    expect(screen.getByTestId("landslides-nearest")).toHaveTextContent("ok. 30 m");
    expect(screen.getByTestId("landslides-nearest-active")).toHaveTextContent("ok. 70 m");
    expect(screen.getByTestId("landslides-note")).toHaveTextContent("1:10 000");
    expect(within(screen.getByTestId("landslides-list")).getAllByRole("row")).toHaveLength(3);
    expect(screen.getByTestId("landslides-communes")).toHaveTextContent("Góra Kalwaria");
    expect(screen.queryByTestId("landslides-status-note")).not.toBeInTheDocument();
  });

  it("strefa w pasie tolerancji nie ma odległości (kreska, nigdy 0 m) ani pola przecięcia", () => {
    const near: LandslidesResult = {
      ...AVAILABLE,
      summary: { ...AVAILABLE.summary!, within_or_near_count: 1, nearest_distance_m: null, nearest_active_distance_m: null },
      items: [{ ...AVAILABLE.items[0], distance_m: null, relation: "within_or_near" }],
    };
    render(<LandslidesCard value={near} />);
    expect(screen.getByTestId("landslides-within-or-near")).toHaveTextContent("1");
    expect(screen.getByTestId("landslides-nearest")).toHaveTextContent("—");
    expect(screen.getByTestId("landslides-nearest")).not.toHaveTextContent("0 m");
    const row = within(screen.getByTestId("landslides-list")).getAllByRole("row")[1];
    expect(row).toHaveTextContent("pasie niepewności mapy ±10 m");
    expect(screen.queryByText("Przecięcie")).not.toBeInTheDocument();
    expect(screen.getByTestId("landslides-note")).toHaveTextContent("EGiB");
  });

  it.each(["no_match", "no_coverage", "unavailable", "unknown"] as const)(
    "status %s ma osobny komunikat i nigdy nie twierdzi, że osuwisk nie ma",
    (status) => {
      render(<LandslidesCard value={{ ...AVAILABLE, status, reason_code: "X", summary: null, items: [] }} />);
      const note = screen.getByTestId("landslides-status-note");
      expect(note).toHaveTextContent(/nie|Brak/);
      expect(screen.queryByTestId("landslides-count")).not.toBeInTheDocument();
      expect(screen.queryByTestId("landslides-list")).not.toBeInTheDocument();
    },
  );

  it("brak sekcji (zapis sprzed #315) to status unknown, a nieznana odległość to kreska", () => {
    render(<LandslidesCard value={undefined} />);
    expect(screen.getByTestId("landslides-status")).toHaveAttribute("data-status", "unknown");
    expect(landslidesOrUnknown(null).summary).toBeNull();
  });

  it("zwraca do mapy tylko strefy z geometrią", () => {
    expect(landslideMapFeatures(AVAILABLE)).toHaveLength(1);
    expect(landslideMapFeatures(undefined)).toEqual([]);
  });
});
