// Regresja układu: żadna kontrolka panelu wyszukiwania nie jest zasłonięta przez panel warstw POG (desktop i mobile),
// w każdej zakładce. Uzupełnia sprawdzenie listy podpowiedzi (Task 21.8) o pozostałe przyciski panelu.
import { expect, openApp, openSearch, test } from "./support/fixtures";
import { coveredSearchControls } from "./support/layout";

const TABS = ["Mapa", "Adres", "Gmina i obręb", "Identyfikator działki", "Teren"] as const;

async function expectNoCoveredControls(page: import("@playwright/test").Page): Promise<void> {
  await openApp(page);
  await openSearch(page);
  for (const tab of TABS) {
    await page.getByRole("tab", { name: tab }).click();
    await expect(page.getByRole("tab", { name: tab })).toHaveAttribute("aria-selected", "true");
    expect(await coveredSearchControls(page), `zakładka „${tab}”`).toEqual([]);
  }
}

test("desktop 1280×800: kontrolki panelu wyszukiwania nie są przykryte przez panel POG", async ({ page }) => {
  await expectNoCoveredControls(page);
});

test.describe("mobile 375×812", () => {
  test.use({ viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true });

  test("kontrolki panelu wyszukiwania nie są przykryte przez panel POG", async ({ page }) => {
    await expectNoCoveredControls(page);
  });
});
