// Scenariusze 11–13 (#388, D-18): konteksty P2 w przeglądarce bez dostępu do sieci — rynek (RCN), dostępność (BDOT10k),
// pozwolenia (GUNB) i dodatkowe uwarunkowania (GZWP, hałas, geologia, GIOŚ). Źródła sieciowe odpowiadają zamrożonymi,
// realnymi odpowiedziami usług (backend/tests/fixtures/e2e_p2), a lokalne — danymi zasianymi przy starcie serwera E2E.
import type { Locator, Page } from "@playwright/test";

import { controlApi, PARCELS } from "./support/control";
import { analyzeParcelId, expect, openApp, test, waitForStableRender } from "./support/fixtures";

const SECTIONS = {
  market: "market-context",
  accessibility: "accessibility-context",
  permits: "permit-context",
  additional: "additional-constraints",
} as const;

/** Tekst sekcji P2 (do porównania „reszta wyniku bez zmian”); znaczniki czasu backendu są usuwane. */
async function sectionText(card: Locator, testId: string): Promise<string> {
  const text = await card.getByTestId(testId).innerText();
  return text.replace(/\d{4}-\d{2}-\d{2}T[\d:.+Z-]+/g, "<czas>");
}

async function analyzeKrakow(page: Page): Promise<Locator> {
  await openApp(page);
  await analyzeParcelId(page, PARCELS.krakow);
  const card = page.locator("section.result-card");
  await expect(card).toBeVisible();
  await expect(card.getByTestId(SECTIONS.additional)).toBeVisible();
  return card;
}

test("konteksty P2 dostępne: rynek, dostępność, pozwolenia i dodatkowe uwarunkowania z zamrożonych źródeł", async ({ page }) => {
  const card = await analyzeKrakow(page);

  // Rynek (RCN): realne transakcje z okolicy; przy małej próbie statystyki cen są ukryte, a nie wyzerowane.
  const market = card.getByTestId(SECTIONS.market);
  await expect(market.getByTestId("market-status")).toContainText("dane odczytane");
  await expect(market.getByTestId("market-group-land_unbuilt")).toBeVisible();
  await expect(market.getByTestId("market-hidden")).toBeVisible();
  await expect(market).not.toContainText("niedostępna");

  // Dostępność: sieć dróg i punkty usług z lokalnego wydania BDOT10k powiatu Kraków.
  const accessibility = card.getByTestId(SECTIONS.accessibility);
  await expect(accessibility.getByTestId("accessibility-status")).toContainText("obliczono po sieci");
  await expect(accessibility.getByTestId("accessibility-mode-walk")).toBeVisible();

  // Pozwolenia: realna decyzja z próbki plików GUNB przypisana działce E2E (patrz docs/operations/e2e.md).
  const permits = card.getByTestId(SECTIONS.permits);
  await expect(permits.getByTestId("permit-status")).toContainText("dokumenty odczytane");
  await expect(permits.getByRole("region", { name: "Dokumenty z rejestru" })).toContainText("WNIOSEK/3200/2016");
  // Pokrycie (zwinięte w szczegółach): trzy zaimportowane pliki, więc nic nie jest oznaczone jako brakujące.
  await expect(permits.getByTestId("permit-coverage").locator("li")).toHaveCount(3);
  await expect(permits.getByTestId("permit-missing")).toHaveCount(0);

  // Dodatkowe uwarunkowania: wyniki ze zamrożonych usług; brak przecięcia z GZWP to „brak przecięcia”, nie „niedostępne”.
  const additional = card.getByTestId(SECTIONS.additional);
  // Hałas: usługa odpowiedziała dla wszystkich potrzebnych warstw i żadna nie przecina działki; to nie jest dowód ciszy.
  await expect(additional.getByTestId("additional-noise")).toContainText("brak przecięcia");
  await expect(additional.getByTestId("additional-noise")).toContainText("nie oznacza ciszy");
  await expect(additional.getByTestId("additional-air_quality")).toContainText("dane odczytane lub obliczone");
  await expect(additional.getByTestId("additional-geology")).toContainText("dane odczytane lub obliczone");
  await expect(additional.getByTestId("additional-hydrogeology")).toContainText("brak przecięcia");
  await expect(additional.getByTestId("additional-hydrogeology")).not.toContainText("niedostępna");
  // Klasy bez potwierdzonego kontraktu pozostają „research” i nie są oceniane.
  await expect(additional.getByTestId("additional-soils")).toHaveAttribute("data-enablement", "research");

  // Wszystko lokalne: ani przeglądarka, ani backend nie sięgnęły poza zamrożony zbiór (sprawdza fixture `egress`).
  const calls = await controlApi.calls();
  for (const route of ["rcn", "gzwp", "noise", "geology", "air"]) expect(calls[route], `źródło ${route}`).toBeGreaterThan(0);
});

test("źródło P2 niedostępne: sekcja pokazuje brak danych, a reszta wyniku się nie zmienia", async ({ page }) => {
  // Wynik wzorcowy: wszystkie źródła P2 działają.
  let card = await analyzeKrakow(page);
  const baseline = {
    accessibility: await sectionText(card, SECTIONS.accessibility),
    permits: await sectionText(card, SECTIONS.permits),
  };
  const baselineMarket = await sectionText(card, SECTIONS.market);
  const baselineAdditional = await sectionText(card, SECTIONS.additional);
  const baselineZone = await card.getByRole("list", { name: "Wszystkie strefy MPZP działki" }).innerText();

  // RCN niedostępny (HTTP 503): rynek to „usługa niedostępna”, nigdy „brak transakcji”; pozostałe sekcje są takie same.
  await controlApi.reset();
  await controlApi.setFault("rcn", "http_5xx");
  card = await analyzeKrakow(page);
  const market = card.getByTestId(SECTIONS.market);
  await expect(market.getByTestId("market-status")).toContainText("usługa niedostępna");
  await expect(market).toContainText("Brak danych nie oznacza braku transakcji, a niedostępność usługi nie jest ceną 0.");
  await expect(market).not.toContainText("brak transakcji w zakresie zapytania");
  await expect(market.getByTestId("market-group-land_unbuilt")).toHaveCount(0);
  expect(await sectionText(card, SECTIONS.accessibility)).toBe(baseline.accessibility);
  expect(await sectionText(card, SECTIONS.permits)).toBe(baseline.permits);
  expect(await sectionText(card, SECTIONS.additional)).toBe(baselineAdditional);
  expect(await card.getByRole("list", { name: "Wszystkie strefy MPZP działki" }).innerText()).toBe(baselineZone);
  expect(baselineMarket).not.toBe(await sectionText(card, SECTIONS.market));

  // GZWP niedostępny: hydrogeologia to „usługa niedostępna”, nie „brak przecięcia”; rynek i pozostałe klasy bez zmian.
  await controlApi.reset();
  await controlApi.setFault("gzwp", "http_5xx");
  card = await analyzeKrakow(page);
  const hydro = card.getByTestId(SECTIONS.additional).getByTestId("additional-hydrogeology");
  await expect(hydro).toContainText("usługa niedostępna");
  await expect(hydro).not.toContainText("brak przecięcia");
  await expect(card.getByTestId(SECTIONS.additional).getByTestId("additional-geology")).toContainText("dane odczytane lub obliczone");
  expect(await sectionText(card, SECTIONS.market)).toBe(baselineMarket);
  expect(await sectionText(card, SECTIONS.accessibility)).toBe(baseline.accessibility);
  expect(await sectionText(card, SECTIONS.permits)).toBe(baseline.permits);
});

test("działka bez zamrożonych danych P2: źródła sieciowe niedostępne, lokalne bez pokrycia — nigdy „brak ograniczeń”", async ({ page }) => {
  await openApp(page);
  await analyzeParcelId(page, PARCELS.warszawaMultiZone);
  const card = page.locator("section.result-card");
  await expect(card).toBeVisible();
  await expect(card.getByTestId(SECTIONS.market).getByTestId("market-status")).toContainText("usługa niedostępna");
  const additional = card.getByTestId(SECTIONS.additional);
  await expect(additional.getByTestId("additional-hydrogeology")).toContainText("usługa niedostępna");
  await expect(additional.getByTestId("additional-hydrogeology")).not.toContainText("brak przecięcia");
  // Zasiane lokalne dane obejmują tylko powiat Kraków i województwo małopolskie.
  await expect(card.getByTestId(SECTIONS.accessibility).getByTestId("accessibility-status")).toContainText("brak sieci");
  await expect(card.getByTestId(SECTIONS.permits).getByTestId("permit-status")).toContainText("nie dotyczy");
});

test.describe("regresja wizualna — sekcje P2", () => {
  /** Przewija wyłącznie panel wyniku (najbliższy przewijany przodek), tak by nagłówek strony zostawał na miejscu. */
  async function scrollPanelTo(page: Page, section: Locator): Promise<void> {
    await waitForStableRender(page, ".map-canvas"); // mapa kończy dopasowanie kadru, zanim panel zostanie przewinięty
    await section.evaluate((element) => {
      let parent: HTMLElement | null = element.parentElement;
      while (parent && !/(auto|scroll)/.test(getComputedStyle(parent).overflowY)) parent = parent.parentElement;
      if (!parent) throw new Error("brak przewijanego panelu wyniku");
      parent.scrollTop += element.getBoundingClientRect().top - parent.getBoundingClientRect().top;
    });
  }

  const masks = (page: Page): Locator[] => [page.locator("time"), page.getByText(/\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/)];

  test("wynik z sekcjami P2: Kraków, rynek i dostępność (wszystkie źródła dostępne)", async ({ page }) => {
    const card = await analyzeKrakow(page);
    await scrollPanelTo(page, card.getByTestId(SECTIONS.market));
    await expect(page).toHaveScreenshot("result-p2-krakow-desktop.png", { mask: masks(page) });
  });

  test("wynik z sekcjami P2: Kraków, pozwolenia na budowę", async ({ page }) => {
    const card = await analyzeKrakow(page);
    await scrollPanelTo(page, card.getByTestId(SECTIONS.permits));
    await expect(page).toHaveScreenshot("result-p2-permits-desktop.png", { mask: masks(page) });
  });

  test("wynik z sekcjami P2: Kraków, dodatkowe uwarunkowania", async ({ page }) => {
    const card = await analyzeKrakow(page);
    await scrollPanelTo(page, card.getByTestId(SECTIONS.additional));
    await expect(page).toHaveScreenshot("result-p2-additional-desktop.png", { mask: masks(page) });
  });
});
