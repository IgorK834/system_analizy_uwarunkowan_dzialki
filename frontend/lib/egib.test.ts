import { describe, expect, it } from "vitest";
import { fallbackLabel } from "@/lib/labels";

import { egibOrUnknown, egibReasonLabel, egibStatusLabel } from "@/lib/egib";

describe("etykiety EGiB", () => {
  it("nazywa każdy rozłączny status, a brak sekcji to „nie ustalono”", () => {
    expect(egibStatusLabel("available")).toBe("dane odczytane");
    expect(egibStatusLabel("no_coverage")).toBe("brak pokrycia");
    expect(egibStatusLabel("unavailable")).toBe("usługa niedostępna");
    expect(egibStatusLabel("no_match")).toMatch(/nie zwróciła rekordu/);
    expect(egibStatusLabel(undefined)).toBe("nie ustalono");
    // Wielokąt użytkownika nie jest działką: „nie dotyczy”, a nie „brak kontraktu powiatu”.
    expect(egibStatusLabel("no_coverage", "EGIB_POLYGON_NOT_A_PARCEL")).toBe("nie dotyczy");
    expect(egibStatusLabel("no_coverage", "EGIB_CONTRACT_REQUIRED")).toBe("brak pokrycia");
  });

  it("zna kody powodów i nieznany kod ma etykietę zastępczą", () => {
    expect(egibReasonLabel("EGIB_ATTRIBUTES_EMPTY")).toMatch(/nie publikuje powierzchni/);
    expect(egibReasonLabel("INNY")).toBe(fallbackLabel("reason"));
    expect(egibReasonLabel(null)).toBeNull();
  });

  it("odpowiedź bez sekcji (sprzed AU-212) jest nieustalona, nie brakiem użytku", () => {
    expect(egibOrUnknown(null)).toEqual({ status: "unknown", reason_code: "SECTION_NOT_RECORDED" });
    expect(egibOrUnknown(undefined).status).toBe("unknown");
  });
});
