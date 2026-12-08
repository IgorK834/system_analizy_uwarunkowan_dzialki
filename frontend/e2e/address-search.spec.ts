// Scenariusz 2: wyszukiwanie po adresie. Regresja Task 21.8: lista podpowiedzi jest widoczna i NIE jest przykryta
// panelem warstw POG — sprawdzane `document.elementFromPoint` w środku każdej pozycji.
import { collectAnalyzeBodies, expect, openApp, test } from "./support/fixtures";
import { PARCELS } from "./support/control";
import { suggestionsAreUncovered } from "./support/layout";

test("adres: lista podpowiedzi jest widoczna i niezasłonięta, wybór wysyła dokładnie wskazany punkt", async ({ page }) => {
  const bodies = collectAnalyzeBodies(page);
  await openApp(page);
  await expect(page.getByRole("heading", { name: /Plan ogólny — mapa krajowa/ })).toBeVisible();

  await page.getByRole("tab", { name: "Adres" }).click();
  await page.getByLabel("Adres", { exact: true }).fill("Kraków Floriańska 3");
  const list = page.getByRole("listbox");
  await expect(list).toBeVisible();
  const options = list.getByRole("option");
  await expect(options.first()).toContainText("Floriańska 3");

  const probe = await suggestionsAreUncovered(page);
  expect(probe.count).toBeGreaterThan(1);
  expect(probe.covered).toEqual([]);

  await options.first().click();
  await expect(page.locator("section.result-card").getByRole("heading", { level: 2, name: PARCELS.krakow })).toBeVisible();
  expect(bodies).toHaveLength(1);
  expect(bodies[0]).toMatchObject({ method: "address", selected_result_id: expect.any(String) });
  expect(typeof bodies[0].selected_lon).toBe("number");
  expect(typeof bodies[0].selected_lat).toBe("number");
});
