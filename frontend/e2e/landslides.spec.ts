// #315 (Task 23.9): osuwiska i ruchy masowe z SOPO10k w wyniku analizy i jako warstwa mapy.
//
// Stos E2E odpowiada zamrożonymi, rzeczywistymi odpowiedziami PIG-PIB (identify + wykaz gmin) dla działki Góra Kalwaria 23/8
// (osiem stref 33–71 m od działki, raportowane co 10 m: 30 m i 70 m) i syntetycznym „gmina poza wykazem opracowań” dla pozostałych działek (Kraków).
// Brak opracowania nie jest prezentowany jako „brak osuwisk”.
import type { Locator, Page } from "@playwright/test";

import { PARCELS } from "./support/control";
import { analyzeParcelId, expect, openApp, test } from "./support/fixtures";

const GORA_KALWARIA_23_8 = "141801_4.0701.23/8";

async function analyze(page: Page, parcelId: string): Promise<Locator> {
  await openApp(page);
  await analyzeParcelId(page, parcelId);
  const card = page.locator("section.result-card");
  await expect(card).toBeVisible();
  await expect(card.getByTestId("landslides-status")).toBeVisible();
  return card;
}

test("działka z osuwiskami w promieniu: odległości, klasy aktywności i zastrzeżenie o skali", async ({ page }) => {
  const card = await analyze(page, GORA_KALWARIA_23_8);
  await expect(card.getByTestId("landslides-status")).toHaveAttribute("data-status", "available");
  await expect(card.getByTestId("landslides-count")).toHaveText("8");
  await expect(card.getByTestId("landslides-nearest")).toContainText("ok. 30 m");
  await expect(card.getByTestId("landslides-nearest-active")).toContainText("ok. 70 m");
  await expect(card.getByTestId("landslides-note")).toContainText("1:10 000");
  await expect(card.getByTestId("landslides-list").getByRole("row")).toHaveCount(9);
  await expect(card.getByRole("switch", { name: /Osuwiska i tereny zagrożone/ })).toBeVisible();
});

test("gmina poza opracowaniem SOPO: osobny komunikat, nie „brak osuwisk”", async ({ page }) => {
  const card = await analyze(page, PARCELS.krakow);
  await expect(card.getByTestId("landslides-status")).toHaveAttribute("data-status", "no_coverage");
  await expect(card.getByTestId("landslides-status-note")).toContainText("Brak danych nie oznacza braku osuwiska");
  await expect(card.getByTestId("landslides-count")).toHaveCount(0);
});
