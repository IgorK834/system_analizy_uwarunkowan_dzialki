import { describe, expect, it } from "vitest";
import { fallbackLabel } from "@/lib/labels";

import { matchMethodLabel, permitsOrUnknown, permitsReasonLabel, permitsStatusLabel } from "@/lib/permits";

describe("permits", () => {
  it("niedostępność źródła nie jest brakiem pozwoleń, a wielokąt jest „nie dotyczy”", () => {
    expect(permitsStatusLabel("unavailable")).toBe("źródło niedostępne");
    expect(permitsStatusLabel("no_match")).toContain("brak dokumentów działki w plikach GUNB");
    expect(permitsStatusLabel("no_coverage", "PERMITS_NOT_APPLICABLE_NO_PARCEL")).toBe("nie dotyczy");
    expect(permitsStatusLabel(undefined)).toBe("nie ustalono");
    expect(permitsReasonLabel("PERMITS_CONTRACT_NOT_CONFIRMED")).toContain("to nie jest brak pozwoleń");
    expect(permitsReasonLabel("X")).toBe(fallbackLabel("reason"));
    expect(permitsReasonLabel(undefined)).toBeNull();
    expect(permitsOrUnknown(null)).toEqual({ status: "unknown", reason_code: "SECTION_NOT_RECORDED" });
  });

  it("metoda dopasowania odróżnia pewną zgodność od kandydata", () => {
    expect(matchMethodLabel("parcel_id")).toContain("pewne");
    expect(matchMethodLabel("address_candidate")).toContain("niepewne");
    expect(matchMethodLabel("geometry_candidate")).toContain("kandydat");
  });
});
