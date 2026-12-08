// Warunki deterministycznego renderu: zamrożony czas przeglądarki, wyłączone animacje, mapa podstawowa z lokalnego kafla.
import { expect, FROZEN_TIME, openApp, test } from "./support/fixtures";

test("render jest deterministyczny: czas zamrożony, animacje wyłączone, kafle mapy lokalne", async ({ page }) => {
  const tiles: Array<{ url: string; status: number }> = [];
  page.on("response", (response) => {
    if (new URL(response.url()).hostname === "tile.openstreetmap.org") {
      tiles.push({ url: response.url(), status: response.status() });
    }
  });
  await openApp(page);

  const state = await page.evaluate(() => ({
    now: new Date().toISOString(),
    animation: getComputedStyle(document.querySelector(".app-shell")!).animationName,
    reduced: matchMedia("(prefers-reduced-motion: reduce)").matches,
    locale: navigator.language,
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
  }));
  expect(state.now).toBe(FROZEN_TIME.toISOString());
  expect(state.animation).toBe("none");
  expect(state.reduced).toBe(true);
  expect(state.locale).toBe("pl-PL");
  expect(state.timezone).toBe("Europe/Warsaw");

  // Kafle bazowe są serwowane przez przechwycenie (jednolity kafel), a nie przez internet.
  await expect.poll(() => tiles.length).toBeGreaterThan(0);
  expect(tiles.every((tile) => tile.status === 200)).toBe(true);
});
