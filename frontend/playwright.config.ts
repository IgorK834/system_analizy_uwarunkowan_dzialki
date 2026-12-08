// BK-701 (AU-310): deterministyczne E2E w przeglądarce. Konfiguracja jest wspólna dla lokalnego `npm run e2e`
// (kontener Playwrighta w stosie docker-compose.e2e.yml) i zadania `e2e` w CI — ten sam obraz, te same wzorce zrzutów.
import { defineConfig } from "@playwright/test";

const baseURL = process.env.E2E_BASE_URL ?? "http://localhost:3000";

export default defineConfig({
  testDir: "./e2e",
  testMatch: "**/*.spec.ts",
  // Jeden backend i jedna baza: testy idą kolejno, a każdy zaczyna od `POST /__e2e/reset`.
  fullyParallel: false,
  workers: 1,
  // Bez ponowień: niestabilny test ma być widoczny (kryterium: 3 kolejne przebiegi bez flakiness).
  retries: 0,
  forbidOnly: true,
  timeout: 60_000,
  expect: {
    timeout: 15_000,
    toHaveScreenshot: {
      // Próg regresji wizualnej: do 0,2% pikseli może się różnić (antyaliasing tekstu), a piksel liczy się jako
      // różny od progu 0,2 odległości kolorów (YIQ). Zmiana układu przesuwa o rzędy wielkości więcej pikseli.
      maxDiffPixelRatio: 0.002,
      threshold: 0.2,
      animations: "disabled",
      caret: "hide",
      scale: "css",
    },
  },
  // Wzorce zrzutów leżą w repozytorium (`frontend/e2e/__screenshots__/`); bez sufiksu platformy, bo wzorce powstają
  // wyłącznie w obrazie Playwrighta (Linux) — ten sam lokalnie i w CI.
  snapshotPathTemplate: "{testDir}/__screenshots__/{arg}{ext}",
  outputDir: "./e2e-artifacts/test-results",
  reporter: [
    ["list"],
    ["html", { outputFolder: "e2e-artifacts/report", open: "never" }],
    ["junit", { outputFile: "e2e-artifacts/junit.xml" }],
  ],
  use: {
    baseURL,
    browserName: "chromium",
    viewport: { width: 1280, height: 800 },
    deviceScaleFactor: 1,
    locale: "pl-PL",
    timezoneId: "Europe/Warsaw",
    colorScheme: "light",
    reducedMotion: "reduce",
    acceptDownloads: true,
    serviceWorkers: "block",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    launchOptions: {
      // Mapa (MapLibre) wymaga WebGL; w kontenerze bez GPU działa programowy rasteryzer (SwiftShader), tak samo lokalnie i w CI.
      args: [
        "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader",
        "--ignore-gpu-blocklist",
        "--font-render-hinting=none",
        "--disable-lcd-text",
        "--force-color-profile=srgb",
      ],
    },
  },
});
