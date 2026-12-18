// Regresja wizualna głównych stanów (wzorce w `e2e/__screenshots__/`, próg w playwright.config.ts). Render jest
// deterministyczny: zamrożony czas, wyłączone animacje, kafle mapy zastąpione jednolitym kaflem, stałe fonty obrazu
// Playwrighta, maskowane znaczniki czasu pochodzące z backendu.
import type { Locator, Page } from "@playwright/test";

import { controlApi, PARCELS } from "./support/control";
import { analyzeParcelId, expect, openApp, openSearch, test, waitForStableRender } from "./support/fixtures";

/** Elementy z wartością zależną od chwili uruchomienia (znaczniki czasu backendu w formacie ISO). */
function volatile(page: Page): Locator[] {
  return [page.locator("time"), page.getByText(/\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/)];
}

async function shot(page: Page, name: string, target?: Locator): Promise<void> {
  await waitForStableRender(page, ".map-canvas");
  await expect(target ?? page).toHaveScreenshot(`${name}.png`, { mask: volatile(page), fullPage: false });
}

test.describe("regresja wizualna — desktop 1280×800", () => {
  test("stan początkowy: panel wyszukiwania, mapa i panel POG", async ({ page }) => {
    await openApp(page);
    await shot(page, "initial-desktop");
  });

  test("lista podpowiedzi adresowych nad panelem POG", async ({ page }) => {
    await openApp(page);
    await page.getByRole("tab", { name: "Adres" }).click();
    await page.getByLabel("Adres", { exact: true }).fill("Kraków Floriańska 3");
    await expect(page.getByRole("listbox")).toBeVisible();
    await shot(page, "address-suggestions-desktop");
  });

  test("wynik analizy: Kraków, strefa KP.1", async ({ page }) => {
    await openApp(page);
    await analyzeParcelId(page, PARCELS.krakow);
    await expect(page.locator("section.result-card")).toBeVisible();
    await shot(page, "result-krakow-desktop");
  });

  test("wielostrefowość: Warszawa, strefy 1MN i 2U", async ({ page }) => {
    await openApp(page);
    await analyzeParcelId(page, PARCELS.warszawaMultiZone);
    await expect(page.locator("section.result-card")).toBeVisible();
    await shot(page, "result-multi-zone-desktop");
  });

  test("wynik częściowy: ISOK niedostępny", async ({ page }) => {
    await controlApi.setFault("isok", "http_5xx");
    await openApp(page);
    await analyzeParcelId(page, PARCELS.krakow);
    await expect(page.locator("section.result-card")).toBeVisible();
    await shot(page, "result-partial-desktop");
  });

  test("błąd 404 działki", async ({ page }) => {
    await openApp(page);
    await analyzeParcelId(page, PARCELS.missing);
    await expect(page.getByRole("alert").filter({ hasText: "Analiza nie powiodła się" })).toBeVisible();
    await shot(page, "error-not-found-desktop");
  });

  test("ręczny symbol strefy: formularz", async ({ page }) => {
    await openApp(page);
    await analyzeParcelId(page, PARCELS.manualZone);
    await expect(page.getByRole("form", { name: "Ręczne podanie symbolu strefy MPZP" })).toBeVisible();
    await shot(page, "manual-zone-desktop");
  });
});

test.describe("regresja wizualna — mobile 375×812", () => {
  test.use({ viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true });

  test("stan początkowy", async ({ page }) => {
    await openApp(page);
    await shot(page, "initial-mobile");
  });

  test("lista podpowiedzi adresowych", async ({ page }) => {
    await openApp(page);
    await openSearch(page);
    await page.getByRole("tab", { name: "Adres" }).click();
    await page.getByLabel("Adres", { exact: true }).fill("Kraków Floriańska 3");
    await expect(page.getByRole("listbox")).toBeVisible();
    await shot(page, "address-suggestions-mobile");
  });

  test("wynik analizy", async ({ page }) => {
    await openApp(page);
    await analyzeParcelId(page, PARCELS.krakow);
    await expect(page.locator("section.result-card")).toBeVisible();
    await shot(page, "result-krakow-mobile");
  });
});
