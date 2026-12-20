// #330 (AU-304): „działka w moim położeniu” — zgoda i odmowa przeglądarki.
// Geolokalizacja przeglądarki działa tylko w bezpiecznym kontekście (HTTPS albo localhost), a stos E2E jest pod
// http://frontend:3000 — Chromium 159 odrzuca tam żądanie położenia także z flagą --unsafely-treat-insecure-origin-as-secure.
// Dlatego spec podstawia `navigator.geolocation` skryptem startowym (zgoda albo odmowa). Sprawdza to cały tor UI → backend → ULDK,
// ale nie okno zgody przeglądarki; reakcję na kody błędów API geolokalizacji pokrywają testy LocateParcelControl.test.tsx.
import { expect, openApp, openSearch, test, collectAnalyzeBodies, waitForStableRender } from "./support/fixtures";

// Środek działki 141801_4.0701.23/8 (z zamrożonej geometrii ULDK), przeliczony na WGS84.
const GORA_KALWARIA_23_8 = { latitude: 51.98913219811984, longitude: 21.21648601417135 };

type FakeGeolocation = { latitude: number; longitude: number; accuracy: number } | { deniedCode: number };

async function fakeGeolocation(page: import("@playwright/test").Page, answer: FakeGeolocation): Promise<void> {
  await page.addInitScript((value: FakeGeolocation) => {
    const geolocation = {
      getCurrentPosition(success: PositionCallback, failure?: PositionErrorCallback | null) {
        setTimeout(() => {
          if ("deniedCode" in value) {
            failure?.({ code: value.deniedCode, message: "denied", PERMISSION_DENIED: 1, POSITION_UNAVAILABLE: 2, TIMEOUT: 3 } as GeolocationPositionError);
            return;
          }
          success({
            coords: { latitude: value.latitude, longitude: value.longitude, accuracy: value.accuracy, altitude: null, altitudeAccuracy: null, heading: null, speed: null },
            timestamp: Date.now(),
          } as GeolocationPosition);
        }, 0);
      },
      watchPosition: () => 0,
      clearWatch: () => undefined,
    };
    Object.defineProperty(navigator, "geolocation", { configurable: true, get: () => geolocation });
  }, answer);
}

test.describe("działka w moim położeniu: zgoda przeglądarki", () => {
  test("wynik czeka na potwierdzenie; współrzędne idą w ciele POST, nie w adresie", async ({ page }) => {
    const bodies = collectAnalyzeBodies(page);
    const locateRequests: Array<{ url: string; body: Record<string, unknown> }> = [];
    page.on("request", (request) => {
      if (request.url().includes("/parcels/locate")) {
        locateRequests.push({ url: request.url(), body: request.postDataJSON() as Record<string, unknown> });
      }
    });
    await fakeGeolocation(page, { ...GORA_KALWARIA_23_8, accuracy: 12 });
    await openApp(page);
    await openSearch(page);
    await page.getByRole("button", { name: "Znajdź działkę w moim położeniu" }).click();

    const result = page.getByTestId("locate-result");
    await expect(result).toContainText("141801_4.0701.23/8");
    await expect(result).toContainText("obręb 0701");
    await expect(result).toContainText("±12 m");
    expect(bodies).toEqual([]); // bez potwierdzenia nic nie jest analizowane
    expect(locateRequests).toHaveLength(1);
    expect(locateRequests[0].url).not.toMatch(/51\.98|21\.21/);
    expect(locateRequests[0].body).toMatchObject({ accuracy_m: 12 });
    expect(Number(locateRequests[0].body.lat)).toBeCloseTo(GORA_KALWARIA_23_8.latitude, 4);
    await waitForStableRender(page, ".map-canvas");
    await expect(page).toHaveScreenshot("locate-parcel-desktop.png", { fullPage: false });

    await page.getByRole("button", { name: "Analizuj tę działkę" }).click();
    await expect(page.locator("section.result-card")).toBeVisible();
    expect(bodies).toEqual([{ method: "parcel_id", parcel_identifier: "141801_4.0701.23/8" }]);
  });
});

test.describe("działka w moim położeniu: brak zgody", () => {
  test("odmowa daje czytelny komunikat, bez zapytania do serwera i bez analizy", async ({ page }) => {
    const bodies = collectAnalyzeBodies(page);
    let locateCalls = 0;
    page.on("request", (request) => {
      if (request.url().includes("/parcels/locate")) locateCalls += 1;
    });
    await fakeGeolocation(page, { deniedCode: 1 });
    await openApp(page);
    await openSearch(page);
    await page.getByRole("button", { name: "Znajdź działkę w moim położeniu" }).click();
    await expect(page.getByRole("alert").filter({ hasText: "nie ma zgody" })).toBeVisible();
    expect(locateCalls).toBe(0);
    expect(bodies).toEqual([]);
  });
});
