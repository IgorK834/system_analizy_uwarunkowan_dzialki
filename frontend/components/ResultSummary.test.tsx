import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ResultPanel } from "@/components/ResultPanel";
import { ResultSummary } from "@/components/ResultSummary";
import { MAX_MANUAL_ITEMS, buildResultSummary } from "@/lib/resultSummary";
import type { AnalyzeResponse, WarningMessage } from "@/lib/types";
import { buildAnalyzeResponse } from "@/test/fixtures";
import { expandAllSections } from "@/test/sections";
import {
  MPZP_ACTS_CASES,
  NO_COVERAGE_TERRAIN,
  ROAD_CASES,
  TIMEOUT_TERRAIN,
  failedResult,
  fullResult,
  partialResult,
} from "@/test/summaryFixtures";
import { FLAT_TERRAIN } from "@/test/terrainFixtures";

function block(name: "known" | "unknown" | "manual"): HTMLElement {
  return screen.getByTestId(`summary-${name}`);
}

function warning(message: string, code = "MPZP_REVIEW_REQUIRED", source = "mpzp"): WarningMessage {
  return { code, message, severity: "warning", source_name: source };
}

describe("ResultSummary — pełny wynik", () => {
  it("„Co wiemy” ma ≤ 6 linii z MPZP, POG, powodzią, przyrodą, terenem i drogą", () => {
    render(<ResultSummary result={fullResult()} />);

    const known = within(block("known")).getAllByRole("listitem");
    expect(known.length).toBeLessThanOrEqual(6);
    expect(known.map((item) => item.getAttribute("data-topic"))).toEqual([
      "mpzp",
      "pog",
      "flood",
      "nature",
      "terrain",
      "road",
    ]);
    // Dwie strefy MPZP z udziałem w działce (62,5% i 37,5%) — symbole z danych, nie kody.
    expect(known[0]).toHaveTextContent("strefy MN.1 (62,5% działki), U.2 (37,5% działki)");
    expect(known[1]).toHaveTextContent("status prawny: obowiązuje");
    expect(known[2]).toHaveTextContent("Zagrożenie powodziowe: działka przecina obszar");
    expect(known[4]).toHaveTextContent("różnica wysokości");
    expect(known[5]).toHaveTextContent("ul. Przykładowa");
    expect(known[5]).toHaveTextContent("12 m od granicy działki");
    // Droga z geometrii BDOT10k nie jest potwierdzeniem dostępu prawnego.
    expect(known[5]).toHaveTextContent("bez oceny dostępu prawnego");
  });

  it("nic nie jest nieznane, a ręczne sprawdzenie jest jedną zbiorczą pozycją bez powtórzeń", () => {
    const result = fullResult();
    result.warnings = [
      warning("mpzp_review: Wynik wymaga ręcznej weryfikacji."),
      warning("pog_review: Wynik wymaga ręcznej weryfikacji."),
      warning("Wynik wymaga ręcznej weryfikacji"),
      warning("WYNIK  wymaga ręcznej weryfikacji.", "OTHER"),
      warning("Wynik wymaga ręcznej weryfikacji.", "POG_REVIEW", "pog"),
      warning("Uchwała zawiera sprzeczne wartości liczby kondygnacji.", "MPZP_PARAMETER_CONFLICT"),
    ];
    render(<ResultSummary result={result} />);

    expect(within(block("unknown")).getByText(/nie ma braku danych/)).toBeInTheDocument();
    const manual = within(block("manual")).getAllByRole("listitem");
    // Sześć ostrzeżeń „wymaga ręcznej weryfikacji” (ten sam tekst) = jedna pozycja; zbiorcza pozycja sekcji + droga.
    const repeated = manual.filter((item) => /^Wynik wymaga ręcznej weryfikacji\.?$/i.test(item.textContent ?? ""));
    expect(repeated).toHaveLength(1);
    expect(manual.some((item) => /Wynik wymaga ręcznej weryfikacji: Plan miejscowy \(MPZP\)/.test(item.textContent ?? ""))).toBe(true);
    expect(manual.some((item) => /księdze wieczystej/.test(item.textContent ?? ""))).toBe(true);
    // Brak powtórzonych pozycji w ogóle.
    const texts = manual.map((item) => item.textContent);
    expect(new Set(texts).size).toBe(texts.length);
  });

  it("linki do dokumentów planu pochodzą z danych i są klikalne tylko, gdy zweryfikowane jako HTTPS", () => {
    const result = { ...fullResult(), ...MPZP_ACTS_CASES.available };
    render(<ResultSummary result={result} />);
    const link = within(block("manual")).getByRole("link");
    expect(link).toHaveAttribute("href", expect.stringMatching(/^https:\/\//));
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(link).toHaveAttribute("target", "_blank");

    // Akty bez zweryfikowanych linków nie dają odnośnika.
    const unverified = {
      ...fullResult(),
      mpzp_acts: MPZP_ACTS_CASES.available.mpzp_acts.map((act) => ({ ...act, verified_links: [] })),
    };
    const { container } = render(<ResultSummary result={unverified} />);
    expect(within(container).queryByRole("link")).toBeNull();
  });

  it("ogranicza listę ręcznej weryfikacji i odsyła do pełnej listy ostrzeżeń", () => {
    const result = fullResult();
    result.warnings = Array.from({ length: MAX_MANUAL_ITEMS + 3 }, (_, index) =>
      warning(`Sprawdź pozycję numer ${index} — wymaga weryfikacji.`, `CODE_${index}`),
    );
    render(<ResultSummary result={result} />);
    expect(within(block("manual")).getAllByRole("listitem")).toHaveLength(MAX_MANUAL_ITEMS);
    expect(within(block("manual")).getByText(/Oraz \d+ kolejnych — pełna lista jest w sekcji „Ostrzeżenia”/)).toBeInTheDocument();
  });
});

describe("ResultSummary — wynik częściowy", () => {
  it("niedostępne źródło trafia do „Czego nie wiemy” z powodem, a nie do „Co wiemy”", () => {
    render(<ResultSummary result={partialResult()} />);

    const unknown = within(block("unknown")).getAllByRole("listitem").map((item) => item.textContent ?? "");
    const known = within(block("known")).getAllByRole("listitem").map((item) => item.textContent ?? "");

    expect(unknown.some((text) => /Zagrożenie powodziowe: .*brak wyniku nie oznacza braku ograniczeń/.test(text))).toBe(true);
    expect(unknown.some((text) => /^Teren: .*nie oznacza terenu płaskiego/.test(text))).toBe(true);
    expect(unknown.some((text) => /^Dostęp do drogi: /.test(text))).toBe(true);
    // Status nagłówkowy uznaje POG za brakujący — mimo stref POG w odpowiedzi nie jest „ustalony”.
    expect(unknown.some((text) => /^Plan ogólny gminy \(POG\): .*status nagłówkowy/.test(text))).toBe(true);
    expect(known.some((text) => /powodziow|Teren|POG|droga/i.test(text))).toBe(false);
    // Co zostało ustalone, nadal jest pokazane.
    expect(known.some((text) => text.startsWith("Plan miejscowy (MPZP):"))).toBe(true);
    expect(known.some((text) => text.startsWith("Ochrona przyrody:"))).toBe(true);
    // Brakujące sekcje poza tematami karty (OUZ/OZS/OSDIS) też są wymienione.
    expect(unknown.some((text) => /^POG — OUZ, OZS, OSDIS: /.test(text))).toBe(true);
    // Żaden powód nie jest surowym kodem.
    expect(unknown.join(" ")).not.toMatch(/[A-Za-z]+_[A-Za-z_]+/);

    const manual = within(block("manual")).getAllByRole("listitem")[0];
    expect(manual).toHaveTextContent(/Nie ustalono automatycznie — sprawdź w urzędowych źródłach: .*Zagrożenie powodziowe/);
  });

  it("brak danych nie jest zdaniem uspokajającym: żadna linia „Co wiemy” nie mówi o braku ograniczeń", () => {
    render(<ResultSummary result={partialResult()} />);
    expect(block("known").textContent).not.toMatch(/nie wykryto|brak zagrożenia|brak ograniczeń/i);
  });

  it("teren: brak pokrycia i błąd usługi są niewiadomą, zmierzony teren płaski (0 m) jest wiedzą — null ≠ 0", () => {
    const base = fullResult();
    expect(buildResultSummary({ ...base, terrain: NO_COVERAGE_TERRAIN }).known.some((line) => line.topic === "terrain")).toBe(false);
    expect(buildResultSummary({ ...base, terrain: TIMEOUT_TERRAIN }).known.some((line) => line.topic === "terrain")).toBe(false);
    expect(buildResultSummary({ ...base, terrain: undefined }).unknown.some((item) => item.title === "Teren")).toBe(true);
    const flat = buildResultSummary({ ...base, terrain: FLAT_TERRAIN }).known.find((line) => line.topic === "terrain");
    expect(flat?.text).toContain("różnica wysokości 0 m");
  });

  it("POG z częściowym pokryciem podaje, jaką część działki obejmują strefy, a resztę nazywa nieustaloną", () => {
    const base = fullResult();
    const zone = { ...base.pog!.zones[0], area_pct: 2 };
    const pog = { ...base.pog!, coverage_status: "partial" as const, zones: [zone], dominant_zone_id: zone.id, topological_slivers: [] };
    const line = buildResultSummary({ ...base, pog }).known.find((item) => item.topic === "pog");
    expect(line?.text).toContain("strefy POG obejmują 2,00% powierzchni działki, dla reszty strefa jest nieustalona");
    const tiny = buildResultSummary({ ...base, pog: { ...pog, zones: [{ ...zone, area_pct: 0.000001 }] } });
    expect(tiny.known.find((item) => item.topic === "pog")?.text).toContain("obejmują mniej niż 0,01% powierzchni");
  });

  it("droga: brak obiektów w BDOT10k to wynik, brak pokrycia i brak sekcji to niewiadoma", () => {
    const base = fullResult();
    const noMatch = { ...ROAD_CASES.available, status: "no_match" as const, nearest: null, max_search_radius_m: 500 };
    expect(buildResultSummary({ ...base, road_context: noMatch }).known.find((line) => line.topic === "road")?.text).toContain(
      "w promieniu 500 m nie znaleziono dróg",
    );
    const noCoverage = { ...ROAD_CASES.available, status: "no_coverage" as const, nearest: null };
    const summary = buildResultSummary({ ...base, road_context: noCoverage });
    expect(summary.known.some((line) => line.topic === "road")).toBe(false);
    expect(summary.unknown.some((item) => item.title === "Dostęp do drogi")).toBe(true);
    expect(buildResultSummary({ ...base, road_context: undefined }).unknown.some((item) => item.title === "Dostęp do drogi")).toBe(true);
  });

  it.each(["no_coverage", "unavailable", "unknown", "ambiguous"] as const)("stan MPZP %s bez stref: niewiadoma, nie „brak planu”", (state) => {
    const result = { ...buildAnalyzeResponse(), ...MPZP_ACTS_CASES[state] } as AnalyzeResponse;
    const summary = buildResultSummary(result);
    expect(summary.known.some((line) => line.topic === "mpzp")).toBe(false);
    expect(summary.unknown.find((item) => item.title === "Plan miejscowy (MPZP)")?.reason).toBeTruthy();
  });

  it("stan MPZP no_match to wynik z zastrzeżeniem, a ustalony akt bez stref to wiedza o akcie i niewiadoma o strefie", () => {
    const noMatch = buildResultSummary({ ...buildAnalyzeResponse(), ...MPZP_ACTS_CASES.no_match } as AnalyzeResponse);
    expect(noMatch.known.find((line) => line.topic === "mpzp")?.text).toMatch(/nie znaleziono planu.*nie dowodzi/);

    const available = buildResultSummary({ ...buildAnalyzeResponse(), ...MPZP_ACTS_CASES.available } as AnalyzeResponse);
    expect(available.known.find((line) => line.topic === "mpzp")?.text).toMatch(/ustalono akt/);
    expect(available.unknown.find((item) => item.title === "Plan miejscowy (MPZP)")?.reason).toMatch(/symbol strefy i parametry/i);
  });
});

describe("ResultSummary — błąd analizy i stany pośrednie", () => {
  it("wynik zakończony błędem: nic nie jest ustalone, wszystko jest niewiadomą z powodem", () => {
    render(<ResultSummary result={failedResult()} />);

    expect(within(block("known")).getByText(/Żadna z ocenianych sekcji nie ma ustalonego wyniku/)).toBeInTheDocument();
    const unknown = within(block("unknown")).getAllByRole("listitem");
    expect(unknown.map((item) => item.querySelector("strong")?.textContent)).toEqual([
      "Plan miejscowy (MPZP):",
      "Plan ogólny gminy (POG):",
      "Zagrożenie powodziowe:",
      "Ochrona przyrody:",
      "Teren:",
      "Dostęp do drogi:",
    ]);
    for (const item of unknown) expect(item.textContent).toMatch(/\S: \S/);
    expect(within(block("manual")).getAllByRole("listitem")[0]).toHaveTextContent(/Nie ustalono automatycznie/);
  });

  it("analiza wstrzymana do podania symbolu: MPZP to niewiadoma z powodem „wymagany symbol”", () => {
    const summary = buildResultSummary(buildAnalyzeResponse({ status: "waiting_for_zone_symbol", manual_zone_required: true }));
    expect(summary.unknown.find((item) => item.title === "Plan miejscowy (MPZP)")?.reason).toMatch(/wymagany ręcznie podany symbol/i);
  });

  it("symbol podany ręcznie: strefa jest znana, a udział w działce nieustalony", () => {
    const result = fullResult();
    result.mpzp_zones = [
      { ...result.mpzp_zones[0], assignment_method: "manual_user_input", intersection_pct: null, intersection_area_sqm: null },
    ];
    const line = buildResultSummary(result).known.find((item) => item.topic === "mpzp");
    expect(line?.text).toContain("udział nieustalony");
    expect(line?.text).toContain("symbol podany ręcznie");
  });

  it("POG: brak lokalnych danych to niewiadoma („to nie oznacza braku planu”), potwierdzony brak aktu to wynik", () => {
    const withoutPog = { ...fullResult(), pog: null, completeness: null, warnings: [warning("x", "NO_LOCAL_RELEASE", "pog")] };
    expect(buildResultSummary(withoutPog).unknown.find((item) => item.title === "Plan ogólny gminy (POG)")?.reason).toMatch(
      /nie oznacza braku planu/,
    );
    const confirmed = { ...fullResult(), completeness: null, pog: { ...fullResult().pog!, coverage_status: "no_act_confirmed" as const } };
    expect(buildResultSummary(confirmed).known.find((line) => line.topic === "pog")?.text).toMatch(/potwierdzony brak aktu/);
    const unavailable = { ...fullResult(), completeness: null, pog: { ...fullResult().pog!, data_availability: "unavailable" as const } };
    expect(buildResultSummary(unavailable).known.some((line) => line.topic === "pog")).toBe(false);
  });
});

describe("ResultPanel — układ z kartą podsumowania (AU-301)", () => {
  it("podsumowanie jest rozwinięte na górze, a dane techniczne zwinięte", () => {
    render(<ResultPanel result={fullResult()} map={null} />);

    const summary = screen.getByRole("button", { name: /Podsumowanie/ });
    expect(summary).toHaveAttribute("aria-expanded", "true");
    for (const name of [/Geometria/, /Kompletność i świeżość danych/, /Źródła/, /Ostrzeżenia/]) {
      expect(screen.getByRole("button", { name })).toHaveAttribute("aria-expanded", "false");
    }
    // Podsumowanie poprzedza grupę pobierania i sekcje tematyczne.
    const order = [screen.getByTestId("result-summary"), screen.getByRole("group", { name: "Pobieranie wyniku" }), screen.getByRole("region", { name: "Strefy MPZP" })];
    for (let index = 1; index < order.length; index += 1) {
      expect(order[index - 1].compareDocumentPosition(order[index]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
  });

  it("zwarta grupa pobierania: dwa przyciski obok siebie, opisy plików za przełącznikiem", () => {
    render(<ResultPanel result={fullResult()} map={null} />);
    const group = screen.getByRole("group", { name: "Pobieranie wyniku" });
    expect(within(group).getByRole("button", { name: "Pobierz raport PDF" })).toBeEnabled();
    expect(within(group).getByRole("button", { name: "Pobierz pakiet audytowy (ZIP)" })).toBeEnabled();
    expect(within(group).getByRole("button", { name: /Co zawierają raport i pakiet/ })).toHaveAttribute("aria-expanded", "false");
    expect(within(group).getByRole("button", { name: /Pliki z obrysem/ })).toHaveAttribute("aria-expanded", "false");
  });

  it("po rozwinięciu lista ostrzeżeń ma jeden wpis na treść z listą sekcji (#329), tak jak karta", () => {
    const result = fullResult();
    result.warnings = [warning("mpzp_a: Wynik wymaga ręcznej weryfikacji."), warning("pog_b: Wynik wymaga ręcznej weryfikacji.", "POG_REVIEW", "pog")];
    render(<ResultPanel result={result} map={null} />);
    expandAllSections();
    const section = screen.getByRole("region", { name: "Ostrzeżenia" });
    expect(within(section).getAllByText("Wynik wymaga ręcznej weryfikacji.")).toHaveLength(1);
    expect(within(section).getByTestId("warning-sections")).toHaveTextContent("Dotyczy sekcji: miejscowy plan zagospodarowania przestrzennego, plan ogólny gminy");
    expect(screen.getByRole("region", { name: "Geometria działki" })).toBeVisible();
    expect(screen.getByRole("region", { name: "Źródła danych" })).toBeVisible();
    expect(screen.getByRole("region", { name: "Kompletność i świeżość danych" })).toBeVisible();
  });

  it("stan błędu w panelu: wszystkie sekcje niewiadome, a dane techniczne nadal osiągalne", () => {
    render(<ResultPanel result={failedResult()} map={null} />);
    expect(within(screen.getByTestId("summary-known")).getByText(/nie ma ustalonego wyniku/)).toBeInTheDocument();
    expandAllSections();
    expect(screen.getByRole("region", { name: "Geometria działki" })).toBeVisible();
  });
});
