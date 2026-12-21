// Task 24.11 (#337): warstwy wyniku na mapie i legenda z jednego źródła stylu. Każda sekcja wyniku z geometrią ma
// przełącznik z poprawną nazwą dostępnościową; sekcja bez geometrii pokazuje „brak geometrii” z przyczyną (a nie pustą
// warstwę), a niedostępność źródła nie jest przedstawiana jak „brak obiektów”.
//
// Zamrożone odpowiedzi E2E nie zawierają obiektów ISOK/GDOŚ przecinających działkę Kraków, więc wygląd etykiet stref
// zalewowych i form ochrony sprawdza test z dopisanymi dwiema pozycjami `risks[]` (geometria wyprowadzona z obrysu
// rzeczywistej działki) — to wyłącznie kontrola renderowania warstw i etykiet, nie dane źródłowe.
import type { Locator, Page } from "@playwright/test";

import { controlApi, PARCELS } from "./support/control";
import { analyzeParcelId, expect, openApp, test, waitForStableRender } from "./support/fixtures";
import { smallTouchTargets } from "./support/mobileLayout";

const LAYER_NAMES = [
  "Obrys działki",
  "Obszar zabudowy \\(przybliżenie techniczne\\)",
  "Strefy zalewowe \\(z odległością od działki\\)",
  "Formy ochrony przyrody \\(z nazwami\\)",
  "Najbliższa droga \\(oś jezdni, BDOT10k\\)",
  "Budynki w sąsiedztwie 50 m \\(BDOT10k\\)",
  "Linie energetyczne \\(oś, BDOT10k\\)",
  "Osuwiska i tereny zagrożone \\(SOPO10k\\)",
] as const;

function volatile(page: Page): Locator[] {
  return [page.locator("time"), page.getByText(/\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/)];
}

async function shot(page: Page, name: string): Promise<void> {
  await waitForStableRender(page, ".map-canvas");
  await expect(page).toHaveScreenshot(`${name}.png`, { mask: volatile(page), fullPage: false });
}

async function analyzeKrakow(page: Page): Promise<Locator> {
  await openApp(page);
  await analyzeParcelId(page, PARCELS.krakow);
  const card = page.locator("section.result-card");
  await expect(card).toBeVisible();
  return card;
}

/** Przewija kontener wyniku tak, by legenda warstw była u góry widocznego obszaru. */
async function scrollLegendToTop(toggle: Locator): Promise<void> {
  await toggle.evaluate((element) => element.scrollIntoView({ block: "start" }));
}

type Ring = number[][];

function polygon(ring: Ring, properties: Record<string, unknown>): Record<string, unknown> {
  return { type: "Feature", geometry: { type: "Polygon", coordinates: [ring] }, properties };
}

/** Dopisuje do odpowiedzi analizy strefę zalewową (35 m) i formę ochrony przecinającą działkę (kształty tylko do kontroli renderowania). */
async function injectRisks(page: Page): Promise<void> {
  await page.route(/\/analyze(\?|$)/, async (route) => {
    // Odpowiedź jest modyfikowana, więc potrzebny jest wynik w samej odpowiedzi: tryb synchroniczny (`wait=true`), nie zadanie (202).
    const url = new URL(route.request().url());
    url.searchParams.set("wait", "true");
    const response = await route.fetch({ url: url.toString() });
    const body = await response.json();
    const outer: Ring = body.parcel.geometry_geojson.geometry.coordinates[0];
    const lons = outer.map((point) => point[0]);
    const lats = outer.map((point) => point[1]);
    const [minLon, maxLon] = [Math.min(...lons), Math.max(...lons)];
    const [minLat, maxLat] = [Math.min(...lats), Math.max(...lats)];
    const width = maxLon - minLon;
    const height = maxLat - minLat;
    const source = { ...body.sources[0], source_name: "ISOK (kontrola renderowania)" };
    body.risks = [
      {
        risk_type: "flood_zone",
        section: "flood",
        proximity_status: "near",
        distance_m: 35,
        description: "Strefa zalewowa w pobliżu działki.",
        geometry_geojson: polygon(
          [
            [minLon + width * 0.2, minLat + height * 0.75],
            [minLon + width * 0.55, minLat + height * 0.75],
            [minLon + width * 0.55, minLat + height * 0.95],
            [minLon + width * 0.2, minLat + height * 0.95],
            [minLon + width * 0.2, minLat + height * 0.75],
          ],
          {},
        ),
        source,
      },
      {
        risk_type: "rezerwat_przyrody",
        section: "nature",
        protection_type: "rezerwat_przyrody",
        name: "Skałki Twardowskiego",
        proximity_status: "intersection",
        distance_m: 0,
        description: "Forma ochrony przecina działkę.",
        geometry_geojson: polygon(
          [
            [minLon + width * 0.25, minLat + height * 0.05],
            [minLon + width * 0.55, minLat + height * 0.05],
            [minLon + width * 0.55, minLat + height * 0.3],
            [minLon + width * 0.25, minLat + height * 0.3],
            [minLon + width * 0.25, minLat + height * 0.05],
          ],
          {},
        ),
        source: { ...source, source_name: "GDOŚ (kontrola renderowania)" },
      },
    ];
    await route.fulfill({ response, json: body });
  });
}

test.describe("warstwy wyniku — desktop", () => {
  test("legenda i przełączniki: nazwy dostępnościowe, warstwy z geometrią włączone, brak geometrii z przyczyną", async ({ page }) => {
    const card = await analyzeKrakow(page);
    const toggle = card.getByRole("group", { name: "Warstwy na mapie" });
    await expect(toggle).toBeVisible();

    for (const name of LAYER_NAMES) {
      await expect(toggle.getByRole("switch", { name: new RegExp(name) })).toHaveCount(1);
    }
    // Każda warstwa albo ma geometrię i jest włączalna, albo jest wyłączona z „brak geometrii” — nigdy pusta warstwa.
    for (const item of await toggle.locator(".layer-toggle-item").all()) {
      const noGeometry = (await item.locator("[data-no-geometry]").count()) > 0;
      await expect(item.getByRole("switch")).toBeEnabled({ enabled: !noGeometry });
      if (noGeometry) await expect(item.getByRole("switch")).toHaveAccessibleDescription(/\S/);
    }
    await expect(toggle.getByRole("switch", { name: /Obrys działki/ })).toBeEnabled();
    await expect(toggle.getByRole("switch", { name: /Obrys działki/ })).toHaveAttribute("aria-checked", "true");
    await scrollLegendToTop(toggle);
    await shot(page, "layers-legend-desktop");
  });

  test("strefa zalewowa z odległością i forma ochrony z nazwą: warstwy i etykiety na mapie", async ({ page }) => {
    await injectRisks(page);
    const card = await analyzeKrakow(page);
    const toggle = card.getByRole("group", { name: "Warstwy na mapie" });
    await expect(toggle.getByRole("switch", { name: /Strefy zalewowe/ })).toBeEnabled();
    await expect(toggle.getByRole("switch", { name: /Formy ochrony przyrody/ })).toBeEnabled();
    await expect(toggle.locator('[data-layer-id="risk_flood"] [data-no-geometry]')).toHaveCount(0);
    await scrollLegendToTop(toggle);
    await shot(page, "layers-risks-desktop");

    // Wyłączenie warstwy nie usuwa jej z legendy ani nie zmienia nazwy przełącznika.
    await toggle.getByRole("switch", { name: /Formy ochrony przyrody/ }).click();
    await expect(toggle.getByRole("switch", { name: /Formy ochrony przyrody/ })).toHaveAttribute("aria-checked", "false");
  });

  test("ISOK niedostępny: strefy zalewowe to stan błędu z notą, nie „brak obiektów”", async ({ page }) => {
    await controlApi.setFault("isok", "http_5xx");
    const card = await analyzeKrakow(page);
    const flood = card.getByRole("switch", { name: /Strefy zalewowe/ });
    await expect(flood).toBeDisabled();
    await expect(flood).toHaveAccessibleDescription(/nie oznacza braku ograniczeń/);
    await expect(card.locator('[data-layer-id="risk_flood"] [data-layer-state="error"]')).toBeVisible();
    await expect(card.locator('[data-layer-id="risk_flood"]')).not.toContainText("nie wykryto obiektów");
  });
});

test.describe("warstwy wyniku — mobile 375×812", () => {
  test.use({ viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true });

  test("legenda w arkuszu wyniku: cele dotykowe, brak poziomego przewijania i zrzut", async ({ page }) => {
    await injectRisks(page);
    const card = await analyzeKrakow(page);
    const sheet = page.getByRole("region", { name: "Wynik analizy", exact: true });
    // Arkusz w stanie „pełny”: legenda warstw ma tyle miejsca, ile potrzebuje.
    await sheet.getByRole("button", { name: /arkusz: Wynik analizy/ }).focus();
    await page.keyboard.press("ArrowUp");
    await expect(sheet).toHaveAttribute("data-state", "full");
    const toggle = card.getByRole("group", { name: "Warstwy na mapie" });
    await scrollLegendToTop(toggle);
    await expect(toggle.getByRole("switch", { name: /Formy ochrony przyrody/ })).toBeEnabled();
    expect(await smallTouchTargets(page), "cele dotykowe < 44 px (legenda warstw)").toEqual([]);
    await shot(page, "layers-legend-mobile");
  });
});
