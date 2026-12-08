// Scenariusz 3: klik na mapie otwiera inspektor punktu, a „Analizuj działkę w tym punkcie” uruchamia analizę po współrzędnych.
import { analyzeParcelId, collectAnalyzeBodies, expect, openApp, test, waitForStableRender } from "./support/fixtures";
import { PARCELS } from "./support/control";

test("klik na mapie: inspektor punktu i analiza po współrzędnych WGS84", async ({ page }) => {
  const bodies = collectAnalyzeBodies(page);
  await openApp(page);

  // Mapa po analizie jest dopasowana do działki, więc klik w środek płótna trafia w jej okolicę (zamrożona komórka ULDK).
  await analyzeParcelId(page, PARCELS.krakow);
  await expect(page.locator("section.result-card")).toBeVisible();
  await page.getByRole("button", { name: "Wyczyść wynik" }).click();
  await expect(page.locator("section.result-card")).toHaveCount(0);
  await waitForStableRender(page, ".map-canvas");

  const canvas = page.locator(".map-canvas canvas.maplibregl-canvas");
  const box = (await canvas.boundingBox())!;
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);

  const inspector = page.getByTestId("pog-inspector");
  await expect(inspector).toBeVisible();
  await inspector.getByRole("button", { name: "Analizuj działkę w tym punkcie" }).click();

  await expect(page.locator("section.result-card").getByRole("heading", { level: 2, name: PARCELS.krakow })).toBeVisible();
  const mapBodies = bodies.filter((body) => body.method === "map");
  expect(mapBodies).toHaveLength(1);
  expect(mapBodies[0].lon).toBeCloseTo(19.94, 1);
  expect(mapBodies[0].lat).toBeCloseTo(50.06, 1);
});
