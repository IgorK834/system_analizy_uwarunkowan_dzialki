// #322 (Task 23.16): strefy ochronne i ograniczenia specjalne w wyniku analizy.
//
// Stos E2E odpowiada na zapytania Portu Polska (CPK) poprawną pustą kolekcją WFS, a dla działki Góra Kalwaria 23/8 — jedną warstwą
// z opisem z prawdziwej odpowiedzi usługi i SYNTETYCZNĄ geometrią kilkadziesiąt metrów od obrysu (w danych usługi ta działka nie ma
// obszarów CPK; prawdziwe geometrie sprawdza backend/tests/test_special_zones_cpk_contract.py). Cmentarze: brak aktywnego wydania
// BDOT10k w stosie E2E → „nie sprawdzono”, nie „brak cmentarza”. Uzdrowiska: gmina spoza rejestru.
import type { Locator, Page } from "@playwright/test";

import { controlApi, PARCELS } from "./support/control";
import { analyzeParcelId, expect, openApp, test } from "./support/fixtures";

const GORA_KALWARIA_23_8 = "141801_4.0701.23/8";

async function analyze(page: Page, parcelId: string): Promise<Locator> {
  await openApp(page);
  await analyzeParcelId(page, parcelId);
  const card = page.locator("section.result-card");
  await expect(card).toBeVisible();
  await expect(card.getByTestId("special-zones-status")).toBeVisible();
  return card;
}

test("Góra Kalwaria 23/8: obszar CPK poza pasem tolerancji z odległością zaokrągloną do 10 m, bez pola przecięcia", async ({ page }) => {
  const card = await analyze(page, GORA_KALWARIA_23_8);
  await expect(card.getByTestId("special-zones-status")).toHaveAttribute("data-status", "available");
  await expect(card.getByTestId("special-zones-cpk-status")).toHaveAttribute("data-status", "available");
  await expect(card.getByTestId("special-zones-pre-emption")).toHaveText("nie");
  const list = card.getByTestId("special-zones-cpk-list");
  await expect(list.getByRole("row")).toHaveCount(2);
  await expect(list).toContainText("zakazy inwestycyjne");
  await expect(list).toContainText("poza obszarem");
  await expect(list.getByRole("row").nth(1)).toContainText(/ok\. \d+0 m/); // zaokrąglenie do 10 m, nigdy 0
  await expect(card.getByTestId("special-zones-note")).toContainText("±10 m");
  await expect(card.getByTestId("special-zones-note")).toContainText("nie dowodzi braku ograniczenia");
  await expect(card.getByText(/udział przecięcia|pole przecięcia/i)).toHaveCount(0);
  await expect(card.getByRole("switch", { name: /CPK/ })).toBeVisible();
});

test("podwarstwy bez źródła są osobno oznaczone jako niesprawdzone, a nie jako brak ograniczenia", async ({ page }) => {
  const card = await analyze(page, GORA_KALWARIA_23_8);
  await expect(card.getByTestId("special-zones-cemeteries-status")).toHaveAttribute("data-status", "no_coverage");
  await expect(card.getByTestId("special-zones-closed_areas-status")).toHaveAttribute("data-status", "no_coverage");
  await expect(card.getByTestId("special-zones-spa-status")).toHaveAttribute("data-status", "no_match");
  await expect(card.getByTestId("special-zones-cemetery-list")).toHaveCount(0);
  await expect(card.getByTestId("special-zones-not-covered")).toContainText("tereny zamknięte");
});

test("działka bez obszarów CPK: „sprawdzono, brak w promieniu”, nie zero obszarów w tabeli", async ({ page }) => {
  const card = await analyze(page, PARCELS.krakow);
  await expect(card.getByTestId("special-zones-cpk-status")).toHaveAttribute("data-status", "no_match");
  await expect(card.getByTestId("special-zones-cpk-list")).toHaveCount(0);
  await expect(card.getByTestId("special-zones-pre-emption")).toHaveCount(0);
});

test("awaria usługi CPK: podwarstwa „niedostępne”, reszta wyniku zachowana", async ({ page }) => {
  await controlApi.setFault("cpk_wfs", "http_5xx");
  const card = await analyze(page, GORA_KALWARIA_23_8);
  await expect(card.getByTestId("special-zones-cpk-status")).toHaveAttribute("data-status", "unavailable");
  await expect(card.getByTestId("special-zones-cpk-list")).toHaveCount(0);
  await expect(card.getByTestId("special-zones-pre-emption")).toHaveCount(0); // nie wymyślamy „nie”
  await expect(card.getByTestId("special-zones-spa-status")).toHaveAttribute("data-status", "no_match");
});
