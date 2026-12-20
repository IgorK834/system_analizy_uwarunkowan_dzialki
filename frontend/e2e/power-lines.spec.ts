// #391 (Task 24.14): linie energetyczne z BDOT10k w wyniku analizy i jako warstwa mapy.
//
// Stos E2E zasiewa powiat Kraków pełną klasą OT_SULN_L (607 linii, bajty źródła bez zmian). Najbliższa linia leży ponad
// kilometr od działki E2E (niezależny pomiar: backend/tests/test_power_lines_integration.py), więc rzeczywisty wynik tej
// działki to „nie znaleziono w promieniu 200 m” — i tak jest pokazany (bez „brak linii”). Wygląd karty z liniami i warstwy
// na mapie sprawdza test z JAWNIE WSTRZYKNIĘTĄ sekcją `power_lines` (osie wyprowadzone z obrysu rzeczywistej działki) —
// to wyłącznie kontrola renderowania, nie dane źródłowe.
import type { Locator, Page } from "@playwright/test";

import { PARCELS } from "./support/control";
import { analyzeParcelId, expect, openApp, test, waitForStableRender } from "./support/fixtures";

async function analyzeKrakow(page: Page): Promise<Locator> {
  await openApp(page);
  await analyzeParcelId(page, PARCELS.krakow);
  const card = page.locator("section.result-card");
  await expect(card).toBeVisible();
  await expect(card.getByTestId("power-lines-status")).toBeVisible();
  return card;
}

type Ring = number[][];

function line(id: string, kind: string, voltageClass: string, distance: number, half: number | null, coords: Ring) {
  return {
    line_id: id,
    distance_m: distance,
    relation: distance === 0 ? "intersects" : "disjoint",
    voltage_class: voltageClass,
    kind,
    existence_category: "eksploatowany",
    length_in_radius_m: 310.5,
    indicative_strip_half_width_m: half,
    within_indicative_strip: half == null ? null : distance <= half,
    feature_version: "2026-01-22T00:00:00+00:00",
    geometry_geojson: {
      type: "Feature",
      geometry: { type: "LineString", coordinates: coords },
      properties: { layer: "power_lines", line_id: id, voltage_class: voltageClass },
    },
  };
}

/** Podmienia sekcję `power_lines` odpowiedzi analizy na przykład z dwiema liniami przy rzeczywistej działce (kontrola renderowania). */
async function injectPowerLines(page: Page): Promise<void> {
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
    const lines = [
      line(
        "E2E-INJECTED-MEDIUM-0001",
        "linia elektroenergetyczna średniego napięcia",
        "medium",
        0,
        7.5,
        [[minLon + width * 0.5, minLat - height], [minLon + width * 0.5, maxLat + height]],
      ),
      line(
        "E2E-INJECTED-HIGH-00002",
        "linia elektroenergetyczna wysokiego napięcia",
        "high",
        61.5,
        18,
        [[minLon - width * 2, minLat - height], [minLon - width * 2.2, maxLat + height]],
      ),
    ];
    body.power_lines = {
      ...body.power_lines,
      status: "available",
      reason_code: null,
      summary: {
        count: 2,
        medium_count: 1,
        high_count: 1,
        extra_high_count: 0,
        unknown_class_count: 0,
        intersecting_count: 1,
        within_indicative_strip_count: 1,
        nearest_distance_m: 0,
      },
      lines,
      lines_truncated: false,
      search_area_within_coverage: true,
      warnings: ["Przykład wstrzyknięty do kontroli renderowania — to nie są dane źródłowe."],
    };
    await route.fulfill({ response, json: body });
  });
}

test("rzeczywista działka E2E: brak linii w promieniu 200 m to „nie znaleziono”, nie „brak linii”, a warstwa jest wyłączona z przyczyną", async ({ page }) => {
  const card = await analyzeKrakow(page);

  await expect(card.getByTestId("power-lines-status")).toHaveAttribute("data-status", "no_match");
  await expect(card.getByTestId("power-lines-radius")).toHaveText("200 m");
  await expect(card.getByTestId("power-lines-status-note")).toContainText("nie dowodzą braku linii");
  await expect(card.getByTestId("power-lines-note")).toContainText("nie zastępuje uzgodnień z operatorem sieci");
  await expect(card.getByTestId("power-lines-count")).toHaveCount(0); // nie wymyślamy zera
  await expect(card.getByTestId("power-lines-list")).toHaveCount(0);
  await expect(card.getByTestId("power-lines-release")).toContainText("powiat 1261");

  const toggle = card.getByRole("group", { name: "Warstwy na mapie" });
  const layer = toggle.getByRole("switch", { name: /Linie energetyczne/ });
  await expect(layer).toBeDisabled();
  await expect(layer).toHaveAccessibleDescription(/nie dowodzi braku linii/);
});

test("linie energetyczne w wyniku i na mapie (przykład wstrzyknięty): karta, tabela, przełącznik warstwy", async ({ page }) => {
  await injectPowerLines(page);
  const card = await analyzeKrakow(page);

  await expect(card.getByTestId("power-lines-status")).toHaveAttribute("data-status", "available");
  await expect(card.getByTestId("power-lines-count")).toHaveText("2");
  await expect(card.getByTestId("power-lines-nearest")).toHaveText("0 m");
  await expect(card.getByTestId("power-lines-classes")).toContainText("średnie napięcie: 1");
  await expect(card.getByTestId("power-lines-in-strip")).toContainText("orientacyjne, nie zastępują uzgodnień z operatorem sieci");
  await expect(card.getByTestId("power-lines-list").getByRole("row")).toHaveCount(3);

  const toggle = card.getByRole("group", { name: "Warstwy na mapie" });
  const layer = toggle.getByRole("switch", { name: /Linie energetyczne/ });
  await expect(layer).toBeEnabled();
  await expect(layer).toHaveAttribute("aria-checked", "true");

  await card.getByTestId("power-lines-status").scrollIntoViewIfNeeded();
  await waitForStableRender(page, ".map-canvas");
  await expect(page).toHaveScreenshot("power-lines-injected-desktop.png", {
    mask: [page.locator("time"), page.getByText(/\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/)],
    fullPage: false,
  });

  await layer.click();
  await expect(layer).toHaveAttribute("aria-checked", "false");
});
