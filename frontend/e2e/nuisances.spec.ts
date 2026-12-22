// #319 (Task 23.13): zagrożenia i uciążliwości w wyniku analizy.
//
// Stos E2E odpowiada na zapytania Bazy Azbestowej (WFS GeoAzbest) poprawną pustą kolekcją, a dla działki Góra Kalwaria 23/8 — jednym wpisem
// warstwy wyroby_dzialki o kształcie z prawdziwej odpowiedzi usługi i SYNTETYCZNEJ geometrii 20–60 m od obrysu (w danych usługi ta działka
// nie ma wpisów; prawdziwe geometrie sprawdza backend/tests/test_nuisances_asbestos_contract.py). Pokrycie gminy zwraca numberMatched=500.
import type { Locator, Page } from "@playwright/test";

import { controlApi, PARCELS } from "./support/control";
import { analyzeParcelId, expect, openApp, test } from "./support/fixtures";

const GORA_KALWARIA_23_8 = "141801_4.0701.23/8";

async function analyze(page: Page, parcelId: string): Promise<Locator> {
  await openApp(page);
  await analyzeParcelId(page, parcelId);
  const card = page.locator("section.result-card");
  await expect(card).toBeVisible();
  await expect(card.getByTestId("nuisances-status")).toBeVisible();
  return card;
}

test("Góra Kalwaria 23/8: wpis azbestu w sąsiedztwie z odległością w pełnych metrach, bez nieistniejących wartości", async ({ page }) => {
  const card = await analyze(page, GORA_KALWARIA_23_8);
  await expect(card.getByTestId("nuisances-asbestos-status")).toHaveAttribute("data-status", "available");
  const list = card.getByTestId("nuisances-asbestos-list");
  await expect(list.getByRole("row")).toHaveCount(2);
  await expect(list).toContainText("działka z wyrobami zawierającymi azbest");
  await expect(list).toContainText("w sąsiedztwie");
  await expect(list.getByRole("row").nth(1)).toContainText(/ok\. \d+ m/);
  await expect(card.getByTestId("nuisances-note")).toContainText("nie dowodzi braku azbestu");
  await expect(card.getByRole("switch", { name: /Azbest/ })).toBeVisible();
});

test("podsekcje bez potwierdzonego kontraktu są osobno oznaczone jako niesprawdzone", async ({ page }) => {
  const card = await analyze(page, GORA_KALWARIA_23_8);
  for (const key of ["nuisance_objects", "subsidence", "water_stagnation"]) {
    await expect(card.getByTestId(`nuisances-${key}-status`)).toHaveAttribute("data-status", "no_coverage");
  }
  await expect(card.getByTestId("nuisances-not-covered")).toContainText("roczny model stężeń");
});

test("działka bez wpisów w promieniu: „sprawdzono, brak wpisu”, a nie zero wpisów w tabeli", async ({ page }) => {
  const card = await analyze(page, PARCELS.krakow);
  await expect(card.getByTestId("nuisances-asbestos-status")).toHaveAttribute("data-status", "no_match");
  await expect(card.getByTestId("nuisances-asbestos-list")).toHaveCount(0);
  await expect(card.getByTestId("nuisances-asbestos-count")).toHaveCount(0);
});

test("awaria Bazy Azbestowej: podsekcja „niedostępne”, reszta wyniku zachowana", async ({ page }) => {
  await controlApi.setFault("bazaazbestowa_wfs", "http_5xx");
  const card = await analyze(page, GORA_KALWARIA_23_8);
  await expect(card.getByTestId("nuisances-asbestos-status")).toHaveAttribute("data-status", "unavailable");
  await expect(card.getByTestId("nuisances-asbestos-list")).toHaveCount(0);
  await expect(card.getByTestId("nuisances-asbestos-count")).toHaveCount(0); // nie wymyślamy „0 wpisów”
  await expect(card.getByTestId("nuisances-asbestos-issue")).toContainText("nie oznacza braku azbestu");
});
