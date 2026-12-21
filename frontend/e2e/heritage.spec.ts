// #314 (Task 23.8): zabytki i ochrona archeologiczna z rejestrów NID w wyniku analizy i jako warstwa mapy.
//
// Usługi NID odpowiadają zamrożonymi, realnymi odpowiedziami (backend/tests/fixtures/source_contracts/nid_heritage). Działka E2E
// z centrum Krakowa leży w Pomniku Historii „Kraków - historyczny zespół miasta”, w obiekcie UNESCO „Historyczne centrum Krakowa”
// i nad stanowiskiem archeologicznym z rejestru WMS (próbkowanie punktów działki, bez geometrii).
import type { Locator, Page } from "@playwright/test";

import { controlApi, PARCELS } from "./support/control";
import { analyzeParcelId, expect, openApp, test, waitForStableRender } from "./support/fixtures";

async function analyzeKrakow(page: Page): Promise<Locator> {
  await openApp(page);
  await analyzeParcelId(page, PARCELS.krakow);
  const card = page.locator("section.result-card");
  await expect(card).toBeVisible();
  await expect(card.getByTestId("heritage-status")).toBeVisible();
  return card;
}

test("rzeczywista działka E2E: Pomnik Historii, UNESCO i stanowisko archeologiczne z rejestrów NID", async ({ page }) => {
  const card = await analyzeKrakow(page);

  await expect(card.getByTestId("heritage-status")).toHaveAttribute("data-status", "available");
  await expect(card.getByTestId("heritage-radius")).toHaveText("500 m");
  await expect(card.getByTestId("heritage-note")).toContainText("Brak wyniku nie dowodzi braku ochrony");
  await expect(card.getByTestId("heritage-nearest")).toHaveText("0 m");
  const list = card.getByTestId("heritage-list");
  await expect(list).toContainText("Kraków - historyczny zespół miasta");
  await expect(list).toContainText("Historyczne centrum Krakowa");
  await expect(list).toContainText("Kraków-Stare Miasto");
  await expect(card.getByTestId("heritage-register-checks")).toContainText("próbkowanie punktów działki");
  await expect(card.getByTestId("heritage-probe-note")).toContainText("mógł nie zostać znaleziony");

  const layer = card.getByRole("group", { name: "Warstwy na mapie" }).getByRole("switch", { name: /Zabytki/ });
  await expect(layer).toBeEnabled();
  await expect(layer).toHaveAttribute("aria-checked", "true");

  await card.getByTestId("heritage-status").scrollIntoViewIfNeeded();
  await waitForStableRender(page, ".map-canvas");
  await expect(page).toHaveScreenshot("heritage-desktop.png", {
    mask: [page.locator("time"), page.getByText(/\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/)],
    fullPage: false,
  });

  await layer.click();
  await expect(layer).toHaveAttribute("aria-checked", "false");
});

test("awaria usługi NID: sekcja „niedostępne” bez zestawienia, reszta wyniku zachowana", async ({ page }) => {
  await controlApi.setFault("nid", "http_5xx");
  const card = await analyzeKrakow(page);

  await expect(card.getByTestId("heritage-status")).toHaveAttribute("data-status", "unavailable");
  await expect(card.getByTestId("heritage-status-note")).toContainText("Brak danych nie oznacza braku ochrony");
  await expect(card.getByTestId("heritage-count")).toHaveCount(0); // nie wymyślamy zera
  await expect(card.getByTestId("heritage-list")).toHaveCount(0);
  const layer = card.getByRole("group", { name: "Warstwy na mapie" }).getByRole("switch", { name: /Zabytki/ });
  await expect(layer).toBeDisabled();
  await expect(layer).toHaveAccessibleDescription(/nie dowodzi braku ochrony/);
});
