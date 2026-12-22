// #320 (Task 23.14): geologia i wody podziemne z PIG-PIB w wyniku analizy i jako warstwa mapy.
//
// Stos E2E odpowiada zamrożonymi, rzeczywistymi odpowiedziami PIG-PIB (mapa geologiczno-inżynierska 1:300 000, CBDH, CBDG)
// dla działki Góra Kalwaria 23/8 oraz syntetycznym „brak wydzieleń i obiektów” dla pozostałych działek (Kraków).
// Brak poligonu mapy nie jest prezentowany jako „dobre warunki”, a brak obiektów jako „brak wody”.
import type { Locator, Page } from "@playwright/test";

import { controlApi, PARCELS } from "./support/control";
import { analyzeParcelId, expect, openApp, test } from "./support/fixtures";

const GORA_KALWARIA_23_8 = "141801_4.0701.23/8";

async function analyze(page: Page, parcelId: string): Promise<Locator> {
  await openApp(page);
  await analyzeParcelId(page, parcelId);
  const card = page.locator("section.result-card");
  await expect(card).toBeVisible();
  await expect(card.getByTestId("geology-status")).toBeVisible();
  return card;
}

test("Góra Kalwaria 23/8: warunki budowlane 1:300 000, obiekty CBDH i otwór CBDG z odległościami", async ({ page }) => {
  const card = await analyze(page, GORA_KALWARIA_23_8);
  await expect(card.getByTestId("geology-status")).toHaveAttribute("data-status", "available");
  await expect(card.getByTestId("geology-radius")).toHaveText("200 m");
  await expect(card.getByTestId("geology-conditions")).toContainText("Warunki budowlane dobre");
  await expect(card.getByTestId("geology-counts")).toHaveText("1 / 1");
  await expect(card.getByTestId("geology-nearest-hydro")).toContainText(/92,\d m/);
  await expect(card.getByTestId("geology-nearest-borehole")).toContainText(/49,\d m/);
  await expect(card.getByTestId("geology-list").getByRole("row")).toHaveCount(3);
  await expect(card.getByTestId("geology-note")).toContainText("1:300 000");
  await expect(card.getByTestId("geology-not-covered")).toContainText("zwierciadła wody");
  await expect(card.getByRole("switch", { name: /CBDH/ })).toBeVisible();
});

test("działka bez wydzieleń i obiektów: osobny komunikat, nie „dobre warunki” ani „brak wody”", async ({ page }) => {
  const card = await analyze(page, PARCELS.krakow);
  await expect(card.getByTestId("geology-status")).toHaveAttribute("data-status", "no_coverage");
  await expect(card.getByTestId("geology-status-note")).toContainText("nie oznacza dobrych warunków");
  await expect(card.getByTestId("geology-conditions")).toHaveCount(0);
  await expect(card.getByTestId("geology-list")).toHaveCount(0);
});

test("awaria usług PIG-PIB: sekcja „niedostępne”, reszta wyniku zachowana", async ({ page }) => {
  await controlApi.setFault("pig_geology", "http_5xx");
  const card = await analyze(page, GORA_KALWARIA_23_8);
  await expect(card.getByTestId("geology-status")).toHaveAttribute("data-status", "unavailable");
  await expect(card.getByTestId("geology-status-note")).toContainText("nie oznacza dobrych warunków ani braku wody");
  await expect(card.getByTestId("geology-counts")).toHaveCount(0); // nie wymyślamy zera
});
