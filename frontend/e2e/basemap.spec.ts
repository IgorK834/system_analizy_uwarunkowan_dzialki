// Scenariusz AU-305: podkład ortofotomapy. Przełączenie OSM/ORTO bez przeładowania strony i bez utraty wyniku, atrybucja
// aktywnego podkładu, kafle wyłącznie przez proxy backendu (żadnego żądania do Geoportalu z przeglądarki), powrót do OSM,
// zapamiętany wybór po odświeżeniu i odporność na uszkodzony zapis w localStorage.
import type { Page, Request } from "@playwright/test";

import { API_URL, PARCELS } from "./support/control";
import { analyzeParcelId, expect, openApp, test, waitForStableRender } from "./support/fixtures";

const STORAGE_KEY = "dzialki:basemap:v1";
const ORTO_TILE = /\/api\/v1\/map\/tiles\/orto\/(\d+)\/(\d+)\/(\d+)\.jpg$/;
const OSM_TILE = /^https:\/\/tile\.openstreetmap\.org\/(\d+)\/(\d+)\/(\d+)\.png$/;

type TileLog = { osm: string[]; orto: string[]; geoportal: string[] };

function trackTiles(page: Page): TileLog {
  const log: TileLog = { osm: [], orto: [], geoportal: [] };
  page.on("request", (request: Request) => {
    const url = request.url();
    if (OSM_TILE.test(url)) log.osm.push(url);
    else if (ORTO_TILE.test(new URL(url).pathname)) log.orto.push(url);
    if (new URL(url).hostname.endsWith("geoportal.gov.pl")) log.geoportal.push(url);
  });
  return log;
}

const tileKeys = (urls: string[], pattern: RegExp): Set<string> =>
  new Set(
    urls.flatMap((url) => {
      const match = pattern.exec(pattern === ORTO_TILE ? new URL(url).pathname : url);
      return match ? [`${match[1]}/${match[2]}/${match[3]}`] : [];
    }),
  );

const toggle = (page: Page) => page.getByRole("group", { name: "Podkład mapy" }).getByRole("button", { name: /Ortofoto/ });
const attribution = (page: Page) => page.locator(".maplibregl-ctrl-attrib-inner");

test("podkład mapy: przełącznik OSM/ORTO, atrybucja, proxy backendu i zapamiętany wybór", async ({ page }) => {
  const tiles = trackTiles(page);
  await openApp(page);

  // Wynik analizy: działka, nakładki i panel wyniku muszą przetrwać każde przełączenie podkładu.
  await analyzeParcelId(page, PARCELS.krakow);
  await expect(page.locator("section.result-card")).toBeVisible();
  await waitForStableRender(page, ".map-canvas");

  // Domyślnie OSM: zaznaczony, z atrybucją OpenStreetMap i bez żadnego żądania o ortofotomapę.
  await expect(toggle(page)).toHaveAttribute("aria-pressed", "false");
  await expect(attribution(page)).toContainText("OpenStreetMap");
  await expect(attribution(page)).not.toContainText("Ortofotomapa");
  expect(tiles.orto, "ukryta ortofotomapa nie może pobierać kafli").toHaveLength(0);
  const osmBefore = tileKeys(tiles.osm, OSM_TILE);
  expect(osmBefore.size).toBeGreaterThan(0);

  // Znacznik dowodzi braku przeładowania strony: zniknąłby wraz z dokumentem.
  await page.evaluate(() => {
    (window as unknown as { __basemapMarker: string }).__basemapMarker = "bez-przeladowania";
  });
  const orthoResponses: Array<{ status: number; type: string; cache: string | null; origin: string }> = [];
  page.on("response", (response) => {
    if (ORTO_TILE.test(new URL(response.url()).pathname)) {
      void response.allHeaders().then((headers) =>
        orthoResponses.push({
          status: response.status(),
          type: headers["content-type"] ?? "",
          cache: headers["x-tile-cache"] ?? null,
          origin: new URL(response.url()).origin,
        }),
      );
    }
  });

  // --- ORTO ---
  await toggle(page).click();
  await expect(attribution(page)).toContainText("Ortofotomapa: GUGiK, Geoportal.gov.pl");
  await expect(attribution(page)).not.toContainText("OpenStreetMap");
  await expect.poll(() => orthoResponses.length, { timeout: 20_000 }).toBeGreaterThan(0);
  await waitForStableRender(page, ".map-canvas");

  expect(await page.evaluate(() => (window as unknown as { __basemapMarker?: string }).__basemapMarker)).toBe(
    "bez-przeladowania",
  );
  await expect(page.locator("section.result-card")).toBeVisible();
  expect(await page.evaluate((key) => window.localStorage.getItem(key), STORAGE_KEY)).toBe("orto");

  // Kafle ortofotomapy wyłącznie z backendu (jpeg, 200), nigdy z Geoportalu; ten sam widok co OSM (z/x/y).
  expect(tiles.geoportal).toEqual([]);
  expect(orthoResponses.every((item) => item.origin === new URL(API_URL).origin)).toBe(true);
  expect(orthoResponses.every((item) => item.status === 200 && item.type === "image/jpeg")).toBe(true);
  expect(orthoResponses.every((item) => item.cache === "HIT" || item.cache === "MISS")).toBe(true);
  const ortoKeys = tileKeys(tiles.orto, ORTO_TILE);
  const sameView = [...ortoKeys].filter((key) => osmBefore.has(key) && Number(key.split("/")[0]) >= 10);
  expect(sameView.length, "ORTO ma pokazywać ten sam kadr co OSM (pozycja i zoom bez zmian)").toBeGreaterThan(0);

  await expect(page).toHaveScreenshot("basemap-orto-desktop.png", {
    fullPage: false,
    mask: [page.locator("time"), page.getByText(/\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/)],
  });

  // --- powrót do OSM ---
  await toggle(page).click();
  await expect(attribution(page)).toContainText("OpenStreetMap");
  await expect(attribution(page)).not.toContainText("Ortofotomapa");
  expect(await page.evaluate((key) => window.localStorage.getItem(key), STORAGE_KEY)).toBe("osm");
  await expect(page.locator("section.result-card")).toBeVisible();

  // --- zapamiętany wybór po odświeżeniu: ORTO od pierwszego kafla, bez żądań do OSM ---
  await toggle(page).click();
  await expect(attribution(page)).toContainText("Ortofotomapa: GUGiK, Geoportal.gov.pl");
  tiles.osm.length = 0;
  tiles.orto.length = 0;
  await page.reload();
  await expect(page.locator(".map-canvas canvas.maplibregl-canvas")).toBeVisible();
  await expect(toggle(page)).toHaveAttribute("aria-pressed", "true");
  await expect(attribution(page)).toContainText("Ortofotomapa: GUGiK, Geoportal.gov.pl");
  await expect.poll(() => tiles.orto.length, { timeout: 20_000 }).toBeGreaterThan(0);
  expect(tiles.osm, "po odświeżeniu z wybraną ortofotomapą OSM nie pobiera kafli").toHaveLength(0);

  // --- uszkodzony zapis w localStorage: bezpieczny powrót do OSM ---
  await page.evaluate((key) => window.localStorage.setItem(key, "{\"uszkodzony\":"), STORAGE_KEY);
  // #332: podkład wybrany w adresie (`?layer=orto`) ma pierwszeństwo, więc test uszkodzonego zapisu startuje od czystego adresu.
  await page.goto("/");
  await expect(page.locator(".map-canvas canvas.maplibregl-canvas")).toBeVisible();
  await expect(toggle(page)).toHaveAttribute("aria-pressed", "false");
  await expect(attribution(page)).toContainText("OpenStreetMap");
});

test("podkład mapy: przełącznik działa z klawiatury, a okno inspektora punktu przetrwa zmianę podkładu", async ({
  page,
}) => {
  await openApp(page);
  await waitForStableRender(page, ".map-canvas");

  const canvas = page.locator(".map-canvas canvas.maplibregl-canvas");
  const box = (await canvas.boundingBox())!;
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  const inspector = page.getByTestId("pog-inspector");
  await expect(inspector).toBeVisible();

  // Fokus na przycisku przełącznika, Enter włącza ortofotomapę, Spacja wraca do OSM.
  await toggle(page).focus();
  await page.keyboard.press("Enter");
  await expect(toggle(page)).toHaveAttribute("aria-pressed", "true");
  await expect(attribution(page)).toContainText("Ortofotomapa: GUGiK, Geoportal.gov.pl");
  await expect(inspector).toBeVisible();

  await page.keyboard.press("Space");
  await expect(toggle(page)).toHaveAttribute("aria-pressed", "false");
  await expect(attribution(page)).toContainText("OpenStreetMap");
  await expect(inspector).toBeVisible();
});

test("podkład mapy: awaria kafli ORTO (503) pokazuje komunikat i wraca do OSM bez zmiany zapamiętanego wyboru", async ({
  page,
}) => {
  const tiles = trackTiles(page);
  let failing = true;
  await page.route(/\/api\/v1\/map\/tiles\/orto\//, (route) =>
    failing
      ? route.fulfill({
          status: 503,
          contentType: "application/json",
          headers: { "access-control-allow-origin": "*" },
          body: JSON.stringify({ error: { code: "UPSTREAM_UNAVAILABLE" } }),
        })
      : route.fallback(),
  );
  await openApp(page);
  await waitForStableRender(page, ".map-canvas");
  const notice = page.getByRole("status").filter({ hasText: "Ortofotomapa niedostępna" });
  await expect(notice).toHaveCount(0);

  await toggle(page).click();
  expect(await page.evaluate((key) => window.localStorage.getItem(key), STORAGE_KEY)).toBe("orto");

  // Seria błędów kafli: dyskretny komunikat i automatyczny powrót do OSM (przycisk niewciśnięty, atrybucja OSM).
  await expect(notice).toBeVisible({ timeout: 20_000 });
  await expect(toggle(page)).toHaveAttribute("aria-pressed", "false");
  await expect(attribution(page)).toContainText("OpenStreetMap");
  await expect(attribution(page)).not.toContainText("Ortofotomapa");
  expect(tiles.orto.length, "zapytania o kafle ORTO wystąpiły (i zawiodły)").toBeGreaterThan(0);

  // Awaria nie jest wyborem użytkownika: zapis w localStorage zostaje „orto”.
  expect(await page.evaluate((key) => window.localStorage.getItem(key), STORAGE_KEY)).toBe("orto");

  // Po ukryciu źródła mapa nie dopytuje już o kafle ORTO (brak pętli żądań).
  await page.waitForTimeout(1000);
  const settled = tiles.orto.length;
  await page.waitForTimeout(1500);
  expect(tiles.orto.length).toBe(settled);

  await expect(page).toHaveScreenshot("basemap-orto-unavailable-desktop.png", {
    fullPage: false,
    mask: [page.locator("time"), page.getByText(/\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/)],
  });

  // Ponowienie po przywróceniu usługi: ORTO wraca, komunikat znika.
  failing = false;
  await notice.getByRole("button", { name: "Spróbuj ponownie" }).click();
  await expect(notice).toHaveCount(0);
  await expect(toggle(page)).toHaveAttribute("aria-pressed", "true");
  await expect(attribution(page)).toContainText("Ortofotomapa: GUGiK, Geoportal.gov.pl");
  expect(await page.evaluate((key) => window.localStorage.getItem(key), STORAGE_KEY)).toBe("orto");
});
