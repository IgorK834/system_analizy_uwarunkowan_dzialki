import { describe, expect, it } from "vitest";

import {
  actLegalStatusLabel,
  actLinks,
  amendmentKindLabel,
  discoveryStatusLabel,
  discoveryStatusNote,
  multipleActsNote,
} from "@/lib/mpzpDiscovery";
import type { MpzpDiscoveryStatus } from "@/lib/types";
import { buildDiscovery, GORA_KALWARIA_DISCOVERY } from "@/test/mpzpDiscoveryFixtures";

describe("mpzpDiscovery", () => {
  it("ma rozłączne etykiety statusów; brak serwisu i błąd nie są „nie znaleziono”", () => {
    const statuses: MpzpDiscoveryStatus[] = ["available", "no_match", "no_coverage", "unavailable", "unknown"];
    const labels = statuses.map(discoveryStatusLabel);
    expect(new Set(labels).size).toBe(statuses.length);
    expect(discoveryStatusLabel("no_coverage")).toBe("Brak usługi gminnej w KIMPZP");
    expect(discoveryStatusNote("no_coverage")).toContain("brak danych, a nie potwierdzenie braku planu");
    expect(discoveryStatusNote("unavailable")).toContain("nie oznacza braku ograniczeń");
    expect(discoveryStatusNote("no_match")).toContain("nie dowodzi braku planu");
    expect(discoveryStatusNote("available")).toBeNull();
    expect(discoveryStatusLabel("nowy" as MpzpDiscoveryStatus)).toBe("Nie ustalono");
    expect(discoveryStatusNote("nowy" as MpzpDiscoveryStatus)).toContain("Wymagana ręczna weryfikacja");
  });

  it("mówi, która strona zawiodła i co można zrobić", () => {
    const national = discoveryStatusNote("unavailable", ["KIMPZP_SERVICE_ERROR", "KIMPZP_NATIONAL_SERVICE_ERROR"]);
    expect(national).toContain("Krajowa usługa KIMPZP (GUGiK) nie odpowiedziała poprawnie");
    expect(national).toContain("Ponów analizę później");
    expect(national).not.toContain("gminna za nim");
    const municipal = discoveryStatusNote("unavailable", ["KIMPZP_SERVICE_ERROR", "KIMPZP_MUNICIPAL_SERVICE_ERROR"]);
    expect(municipal).toContain("usługa gminna za nim zwróciła błąd");
    expect(municipal).toContain("w BIP gminy");
    // Zapis sprzed rozróżnienia stron nie obwinia gminy.
    expect(discoveryStatusNote("unavailable", ["KIMPZP_SERVICE_ERROR"])).toContain("nie wiadomo, po której stronie");
    expect(discoveryStatusNote("unknown", ["KIMPZP_NO_RESULT_UNVERIFIED"])).toContain("Ponowienie analizy nie pomoże");
    expect(discoveryStatusNote("unknown", ["KIMPZP_UNRECOGNIZED_RESPONSE"])).toContain("nierozpoznany format");
    expect(discoveryStatusNote("unknown", ["KIMPZP_EMPTY_RESPONSE"])).toContain("pustą odpowiedź");
    expect(discoveryStatusNote("unknown", ["MPZP_DISCOVERY_ERROR"])).toContain("nie wykonało się");
  });

  it("przy znalezionym akcie ostrzega o niepełnej liście", () => {
    const partial = discoveryStatusNote("available", ["KIMPZP_PARTIAL_SERVICE_ERROR", "KIMPZP_MUNICIPAL_SERVICE_ERROR"]);
    expect(partial).toContain("lista aktów może być niepełna");
    expect(partial).toContain("usługa gminna za nim zwróciła błąd");
    expect(discoveryStatusNote("available", ["KIMPZP_UNRECOGNIZED_RESPONSE"])).toContain("może być niepełna");
    expect(discoveryStatusNote("available", ["MPZP_MULTIPLE_ACTS_AT_POINT"])).toBeNull();
  });

  it("opisuje wiele aktów w punkcie i na działce bez wskazywania aktu", () => {
    expect(multipleActsNote(GORA_KALWARIA_DISCOVERY)).toContain("nie wybiera aktu automatycznie");
    expect(
      multipleActsNote(buildDiscovery({ multiple_acts_at_point: false, multiple_acts_on_parcel: true })),
    ).toContain("może leżeć w kilku planach");
    expect(
      multipleActsNote(buildDiscovery({ multiple_acts_at_point: false, multiple_acts_on_parcel: false })),
    ).toBeNull();
  });

  it("czyni klikalnymi wyłącznie linki zweryfikowane jako HTTPS", () => {
    const links = actLinks(GORA_KALWARIA_DISCOVERY.acts[0]);

    expect(links.map((link) => link.label)).toEqual(["Tekst uchwały", "Legenda", "Strona BIP"]);
    expect(links[0]).toMatchObject({
      url: "http://mpzp.gorakalwaria.pl/portal/mpzp/uch/IV_30_2024.pdf",
      href: null,
    });
    expect(links[2].href).toBe("https://bip.gorakalwaria.pl/wiadomosci/14246/wiadomosc/757992");
    const forged = { ...GORA_KALWARIA_DISCOVERY.acts[0], text_url: "javascript:alert(1)", verified_links: ["text_url" as const] };
    expect(actLinks(forged)[0].href).toBeNull();
  });

  it("mapuje statusy aktu i rodzaje zmian", () => {
    expect(actLegalStatusLabel("binding")).toBe("obowiązujący");
    expect(actLegalStatusLabel("not_binding")).toBe("nieobowiązujący");
    expect(actLegalStatusLabel("x" as "unknown")).toBe("status nieustalony");
    expect(amendmentKindLabel("text_change")).toBe("Zmiana tekstowa");
    expect(amendmentKindLabel("note")).toBe("Opis zmian");
    expect(amendmentKindLabel("x" as "change")).toBe("Zmiana");
  });
});
