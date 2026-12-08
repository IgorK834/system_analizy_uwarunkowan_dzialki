// Scenariusz 5: gmina bez wektora stref → analiza czeka na symbol → `POST /analyze/resume` z ręcznie podanym symbolem.
import { analyzeParcelId, expect, openApp, test } from "./support/fixtures";
import { controlApi, PARCELS } from "./support/control";

test("ręczny symbol strefy: formularz, wznowienie analizy i oznaczenie wyniku jako częściowego", async ({ page }) => {
  await openApp(page);
  await analyzeParcelId(page, PARCELS.manualZone);

  const form = page.getByRole("form", { name: "Ręczne podanie symbolu strefy MPZP" });
  await expect(form).toBeVisible();
  await expect(page.locator("section.result-card").getByTestId("mpzp-zones-empty")).toBeVisible();

  // Bez potwierdzenia porównania z planem nie wolno wznowić analizy.
  await form.getByLabel("Symbol strefy").fill("1MNW");
  await expect(form.getByRole("button", { name: "Wznów analizę" })).toBeDisabled();
  await form.getByLabel(/Potwierdzam porównanie symbolu/).check();

  const resume = page.waitForRequest((r) => r.url().endsWith("/analyze/resume"));
  const resumed = page.waitForResponse((r) => r.url().endsWith("/analyze/resume"));
  await form.getByRole("button", { name: "Wznów analizę" }).click();
  const body = (await resume).postDataJSON() as Record<string, unknown>;
  expect(body).toMatchObject({ zone_symbol: "1MNW" });
  expect((await resumed).status()).toBe(200);

  const card = page.locator("section.result-card");
  const zones = card.getByRole("list", { name: "Wszystkie strefy MPZP działki" });
  await expect(zones.getByText("1MNW", { exact: true })).toBeVisible();
  await expect(zones.getByTestId("manual-zone-banner")).toBeVisible();
  await expect(card.getByTestId("manual-zone-result-note")).toContainText("wynik jest częściowy");
  await expect(zones).toContainText("Udział w powierzchni działki: nieustalony");
  await expect(form).toHaveCount(0);

  const stored = await controlApi.dbAnalysis(Number(body.analysis_id));
  expect(stored.zone_symbols).toEqual(["1MNW"]);
  expect(stored.status).toBe("partial");
});
