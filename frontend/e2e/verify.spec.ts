// #349 (AU-503): publiczny weryfikator paczki audytowej — prawdziwa paczka z backendu E2E jest sprawdzana w przeglądarce,
// bez wysyłania pliku na serwer; zmiana jednego bajtu wskazuje plik.
import { readFileSync } from "node:fs";

import { analyzeParcelId, expect, openApp, test } from "./support/fixtures";
import { PARCELS } from "./support/control";
import { readZip, writeStoredZip } from "./support/zip";

// Stos E2E działa po zwykłym HTTP pod nazwą `frontend`, więc przeglądarka nie uznaje go za bezpieczny kontekst (Web Crypto
// jest tam niedostępne). Na produkcji (HTTPS) i na localhost kontekst jest bezpieczny; tu wymuszamy to dla tego adresu
// (flaga działa w trybie „new headless” — `channel: "chromium"`, nie w domyślnym headless shell).
// `launchOptions` z testu zastępuje te z playwright.config.ts, więc powtarzamy wspólne argumenty renderowania.
test.use({
  channel: "chromium",
  launchOptions: {
    args: [
      "--use-angle=swiftshader",
      "--enable-unsafe-swiftshader",
      "--ignore-gpu-blocklist",
      "--font-render-hinting=none",
      "--disable-lcd-text",
      "--force-color-profile=srgb",
      "--unsafely-treat-insecure-origin-as-secure=http://frontend:3000",
    ],
  },
});

test("weryfikator: prawdziwa paczka jest zgodna, a zmiana jednego bajtu wskazuje plik", async ({ page }) => {
  await openApp(page);
  await analyzeParcelId(page, PARCELS.krakow);
  const card = page.locator("section.result-card");
  await expect(card).toBeVisible();

  const response = page.waitForResponse((r) => r.url().includes("/audit.zip"));
  const download = page.waitForEvent("download");
  await card.getByRole("button", { name: "Pobierz pakiet audytowy (ZIP)" }).click();
  const zip = readFileSync((await (await download).path())!);
  const headerSha = (await response).headers()["x-audit-package-sha256"];
  expect(headerSha).toMatch(/^[0-9a-f]{64}$/);

  // Żądania do serwera podczas weryfikacji: żadnych (plik zostaje w przeglądarce).
  await page.goto("/verify");
  await expect(page.getByRole("heading", { name: "Weryfikacja paczki audytowej" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Dokumentacja paczki audytowej" })).toHaveAttribute("href", /ADR-011/);
  const requests: string[] = [];
  page.on("request", (request) => requests.push(`${request.method()} ${request.url()}`));

  await page.getByTestId("verify-file").setInputFiles({ name: "paczka.zip", mimeType: "application/zip", buffer: zip });
  await page.getByTestId("verify-package-sha").fill(headerSha);
  await page.getByRole("button", { name: "Sprawdź paczkę" }).click();
  const result = page.getByTestId("verify-result");
  await expect(result).toHaveAttribute("data-state", "ok");
  await expect(page.getByRole("heading", { name: "Zgodna z manifestem" })).toBeVisible();
  await expect(page.getByTestId("verify-signed")).toContainText("Suma całej paczki zgadza się z podaną.");
  await expect(page.getByTestId("verify-computed-sha")).toHaveText(headerSha);

  // Zmiana jednego bajtu w README.md (paczka przepakowana bez kompresji, manifest bez zmian).
  const entries = readZip(zip).map((entry) => {
    if (entry.name !== "README.md") return entry;
    const data = Buffer.from(entry.data);
    data[Math.floor(data.length / 2)] ^= 0x01;
    return { ...entry, data };
  });
  await page.getByTestId("verify-file").setInputFiles({ name: "zmieniona.zip", mimeType: "application/zip", buffer: writeStoredZip(entries) });
  await page.getByTestId("verify-package-sha").fill("");
  await page.getByRole("button", { name: "Sprawdź paczkę" }).click();
  await expect(result).toHaveAttribute("data-state", "mismatch");
  await expect(page.getByRole("heading", { name: "Niezgodna z manifestem" })).toBeVisible();
  await expect(page.getByTestId("verify-files")).toContainText("README.md");
  await expect(page.getByTestId("verify-problems")).toContainText("zła suma SHA-256: README.md");
  await expect(page.getByTestId("verify-problems").locator("li")).toHaveCount(1);

  // Plik, który nie jest paczką ZIP, daje czytelny błąd.
  await page.getByTestId("verify-file").setInputFiles({ name: "x.zip", mimeType: "application/zip", buffer: Buffer.from("to nie zip") });
  await page.getByRole("button", { name: "Sprawdź paczkę" }).click();
  await expect(page.getByTestId("verify-error")).toContainText("To nie jest archiwum ZIP");

  expect(requests.filter((entry) => entry.startsWith("POST") || entry.includes("/report/") || entry.includes(":8000"))).toEqual([]);
});
