// #347 (AU-501): obserwowanie działki. Prawdziwa analiza (zamrożone źródła) → „Obserwuj działkę” → ręczne sprawdzenie przy
// awarii usługi ISOK: sekcja powodzi jest „niesprawdzona” (źródło niedostępne), a NIE „zmiana” ani „brak zagrożenia”.
import { controlApi, PARCELS } from "./support/control";
import { analyzeParcelId, expect, openApp, test } from "./support/fixtures";

test("obserwowana działka: awaria źródła jest niesprawdzoną sekcją, nie zmianą", async ({ page }) => {
  await openApp(page);
  await analyzeParcelId(page, PARCELS.krakow);
  await expect(page.locator("section.result-card")).toBeVisible();

  await page.getByRole("button", { name: "Obserwuj działkę" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Obserwacja założona" })).toBeVisible();

  await page.goto("/watch");
  const card = page.getByTestId("watch-card");
  await expect(card).toHaveCount(1);
  await expect(card.getByTestId("watch-state")).toContainText("Sprawdzanie co 7 dni");

  await controlApi.setFault("isok", "http_5xx");
  await card.getByRole("button", { name: "Sprawdź teraz" }).click();
  await expect(page.getByText("Sprawdzenie zlecone.")).toBeVisible();

  // Wynik pojawia się po ponownej analizie w workerze; odświeżamy listę, aż dziennik dostanie wpis.
  await expect(async () => {
    await page.reload();
    await expect(page.getByTestId("watch-log").locator("li").first()).toBeVisible({ timeout: 2_000 });
    // Stan obserwacji i dziennik to osobne zapytania: wpis w dzienniku może już być, zanim stan pokaże wynik.
    await expect(page.getByTestId("watch-last")).toBeVisible({ timeout: 2_000 });
  }).toPass({ timeout: 60_000, intervals: [1_000] });

  const last = page.getByTestId("watch-last");
  await expect(last).toContainText("Bez zmian w sprawdzonych sekcjach");
  await expect(last).not.toContainText("Wykryto zmiany");
  await expect(page.getByTestId("watch-unverified")).toContainText("źródło niedostępne");
  await expect(page.getByRole("button", { name: /Oznacz jako przeczytane/ })).toHaveCount(0);

  await page.getByRole("button", { name: "Usuń obserwację" }).click();
  await expect(page.getByTestId("watch-empty")).toBeVisible();
});
