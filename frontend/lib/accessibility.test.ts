import { describe, expect, it } from "vitest";
import { fallbackLabel } from "@/lib/labels";

import {
  accessibilityOrUnknown,
  accessibilityReasonLabel,
  accessibilityStatusLabel,
  formatDuration,
  formatMeters,
  formatSquareMeters,
  poiLabel,
} from "@/lib/accessibility";

describe("accessibility", () => {
  it("statusy i powody: niedostępność nie jest brakiem usług", () => {
    expect(accessibilityStatusLabel("unavailable")).toBe("niedostępne");
    expect(accessibilityStatusLabel("no_coverage")).toContain("brak sieci w otoczeniu startu");
    expect(accessibilityStatusLabel(undefined)).toBe("nie ustalono");
    expect(accessibilityReasonLabel("ACCESSIBILITY_CONTRACT_NOT_CONFIRMED")).toContain("nie uruchomiono żadnego modelu");
    expect(accessibilityReasonLabel("X")).toBe(fallbackLabel("reason"));
    expect(accessibilityReasonLabel(null)).toBeNull();
    expect(accessibilityOrUnknown(undefined)).toEqual({ status: "unknown", reason_code: "SECTION_NOT_RECORDED" });
  });

  it("brak połączenia nie ma czasu 0, a odległości i powierzchnie mają jednostki", () => {
    expect(formatDuration(1650, true)).toBe("27,5 min");
    expect(formatDuration(null, false)).toBe("brak połączenia");
    expect(formatDuration(0, false)).toBe("brak połączenia");
    expect(formatDuration(undefined, true)).toBe("brak połączenia");
    expect(formatMeters(2200)).toMatch(/2\s?200 m/);
    expect(formatMeters(null)).toBe("nie określono");
    expect(formatSquareMeters(109000)).toMatch(/109\s?000 m²/);
  });
});

describe("punkty usług", () => {
  it("przystanek ma kategorię i rodzaj ze źródła, a nazwa (której BDOT10k nie czyta) nie jest wymyślana", () => {
    expect(poiLabel({ name: null, category: "stop", kind: "przystanek autobusowy lub tramwajowy" })).toBe("przystanki — przystanek autobusowy lub tramwajowy");
    expect(poiLabel({ name: null, category: "stop", kind: null })).toBe("przystanki");
    expect(poiLabel({ name: "Szkoła nr 1", category: "school", kind: "szkoła podstawowa" })).toBe("Szkoła nr 1");
    expect(poiLabel({ name: null, category: "nieznana", kind: null })).toBe("nieznana");
  });
});
