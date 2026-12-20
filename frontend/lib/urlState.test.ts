import { describe, expect, it } from "vitest";

import { applyUrlState, EMPTY_URL_STATE, formatView, parseUrlState, parseView, sameNavigation } from "@/lib/urlState";

describe("stan widoku w URL (#332)", () => {
  it("odczytuje parcelę, podkład, motyw i widok", () => {
    const state = parseUrlState(
      "?parcel=126101_1.0001.AR_1.23%2F4&layer=orto&theme=zones&view=19.94500,50.06100,15.50",
    );
    expect(state).toEqual({
      parcel: "126101_1.0001.AR_1.23/4",
      layer: "orto",
      theme: "zones",
      view: { lon: 19.945, lat: 50.061, zoom: 15.5 },
    });
  });

  it("ignoruje nieprawidłowe wartości zamiast rzucać wyjątek", () => {
    expect(parseUrlState("?parcel=<script>&layer=satelita&theme=nie-ma&view=1,2")).toEqual(EMPTY_URL_STATE);
    expect(parseUrlState("?parcel=" + "a".repeat(200))).toEqual(EMPTY_URL_STATE);
    expect(parseUrlState("")).toEqual(EMPTY_URL_STATE);
  });

  it("odrzuca widok poza zakresem albo nie-liczbowy", () => {
    for (const value of ["200,50,10", "19,95,10", "19,50,40", "a,b,c", ",,", "19,50,-1", null, ""]) {
      expect(parseView(value)).toBeNull();
    }
    expect(formatView({ lon: 1, lat: 2, zoom: 3 })).toBe("1.00000,2.00000,3.00");
  });

  it("zapisuje tylko wartości niedomyślne i zachowuje obce parametry (token linku)", () => {
    expect(
      applyUrlState("?t=sekret&x=1", {
        parcel: "A.1/2",
        layer: "osm",
        theme: "zones",
        view: { lon: 19.9, lat: 50.1, zoom: 12 },
      }),
    ).toBe("?t=sekret&x=1&parcel=A.1%2F2&view=19.90000%2C50.10000%2C12.00");
    expect(applyUrlState("?layer=orto&parcel=X&view=1,2,3", EMPTY_URL_STATE)).toBe("");
    expect(applyUrlState("", { ...EMPTY_URL_STATE, layer: "orto" })).toBe("?layer=orto");
  });

  it("porównuje nawigację bez widoku mapy; brak wartości = domyślna", () => {
    const a = { ...EMPTY_URL_STATE, parcel: "A", view: { lon: 1, lat: 1, zoom: 1 } };
    const b = { ...EMPTY_URL_STATE, parcel: "A", layer: "osm" as const, theme: "zones" as const };
    expect(sameNavigation(a, b)).toBe(true);
    expect(sameNavigation(a, { ...b, layer: "orto" })).toBe(false);
    expect(sameNavigation(a, { ...b, parcel: null })).toBe(false);
    expect(sameNavigation(a, { ...b, theme: "ouz" as never })).toBe(false);
  });
});
