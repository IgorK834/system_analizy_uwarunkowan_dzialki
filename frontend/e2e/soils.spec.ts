// #321 (Task 23.15): gleby z Mapy glebowo-rolniczej GUGiK w wyniku analizy.
//
// Stos E2E odpowiada zamrożoną, rzeczywistą odpowiedzią WMS GetFeatureInfo dla działki Góra Kalwaria 23/8 (kompleks 6, typ/podtyp Bk,
// podłoże ps) oraz syntetycznym „punkt poza zasięgiem opracowania” dla pozostałych działek. Brak pokrycia nie jest prezentowany jako
// „brak gleb”, a awaria usługi nie jest „brakiem ograniczeń”.
import type { Locator, Page } from "@playwright/test";

import { controlApi, PARCELS } from "./support/control";
import { analyzeParcelId, expect, openApp, test } from "./support/fixtures";

const GORA_KALWARIA_23_8 = "141801_4.0701.23/8";

async function analyze(page: Page, parcelId: string): Promise<Locator> {
  await openApp(page);
  await analyzeParcelId(page, parcelId);
  const card = page.locator("section.result-card");
  await expect(card).toBeVisible();
  await expect(card.getByTestId("soils-status")).toBeVisible();
  return card;
}

test("Góra Kalwaria 23/8: kontur glebowy z kodami bez interpretacji, stan opracowania i zakres", async ({ page }) => {
  const card = await analyze(page, GORA_KALWARIA_23_8);
  await expect(card.getByTestId("soils-status")).toHaveAttribute("data-status", "available");
  const row = card.getByTestId("soils-contour");
  await expect(row).toHaveCount(1);
  await expect(row).toContainText("Bk");
  await expect(row).toContainText("Mgr5000");
  await expect(row).toContainText("01.01.1966");
  await expect(card.getByTestId("soils-note")).toContainText("archiwalne");
  await expect(card.getByTestId("soils-not-covered")).toContainText("klimat");
});

test("działka poza zasięgiem opracowania: osobny komunikat, nie „brak gleb”", async ({ page }) => {
  const card = await analyze(page, PARCELS.krakow);
  await expect(card.getByTestId("soils-status")).toHaveAttribute("data-status", "no_coverage");
  await expect(card.getByTestId("soils-status-note")).toContainText("Brak danych nie oznacza braku gleb");
  await expect(card.getByTestId("soils-contours")).toHaveCount(0);
});

test("awaria usługi GUGiK: sekcja „niedostępne”, reszta wyniku zachowana", async ({ page }) => {
  await controlApi.setFault("soils_wms", "http_5xx");
  const card = await analyze(page, GORA_KALWARIA_23_8);
  await expect(card.getByTestId("soils-status")).toHaveAttribute("data-status", "unavailable");
  await expect(card.getByTestId("soils-status-note")).toContainText("nie oznacza braku gleb ani braku ograniczeń");
  await expect(card.getByTestId("soils-contours")).toHaveCount(0);
});
