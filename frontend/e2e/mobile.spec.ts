// Scenariusz 9: widok mobilny 375×812 — brak poziomego przewijania strony, lista podpowiedzi niezasłonięta, wynik czytelny.
import { analyzeParcelId, expect, openApp, openSearch, test } from "./support/fixtures";
import { PARCELS } from "./support/control";
import { suggestionsAreUncovered } from "./support/layout";

test.use({ viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true });

async function horizontalOverflow(page: import("@playwright/test").Page): Promise<number> {
  return page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
}

test("mobile 375×812: podpowiedzi adresu nie są przykryte, a wynik mieści się w szerokości ekranu", async ({ page }) => {
  await openApp(page);
  expect(await horizontalOverflow(page)).toBeLessThanOrEqual(0);

  await openSearch(page);
  await page.getByRole("tab", { name: "Adres" }).click();
  await page.getByLabel("Adres", { exact: true }).fill("Kraków Floriańska 3");
  await expect(page.getByRole("listbox")).toBeVisible();
  const probe = await suggestionsAreUncovered(page);
  expect(probe.count).toBeGreaterThan(1);
  expect(probe.covered).toEqual([]);
  // Lista mieści się w oknie widoku (nie ucieka poza prawą krawędź).
  const listBox = (await page.getByRole("listbox").boundingBox())!;
  expect(listBox.x).toBeGreaterThanOrEqual(0);
  expect(listBox.x + listBox.width).toBeLessThanOrEqual(375);

  await page.getByRole("tab", { name: "Identyfikator działki" }).click();
  await analyzeParcelId(page, PARCELS.krakow);
  const card = page.locator("section.result-card");
  await expect(card.getByRole("heading", { level: 2, name: PARCELS.krakow })).toBeVisible();
  const cardBox = (await card.boundingBox())!;
  expect(cardBox.x).toBeGreaterThanOrEqual(0);
  expect(cardBox.x + cardBox.width).toBeLessThanOrEqual(375 + 1);
  expect(await horizontalOverflow(page)).toBeLessThanOrEqual(0);
  await expect(card.getByRole("button", { name: "Pobierz raport PDF" })).toBeAttached();
});
