// #332: permalink i udostępnianie. Adres z parcelą odtwarza wynik, „Udostępnij” wydaje podpisany link, a otwarcie go w
// świeżym kontekście (bez cookies, localStorage i sesji) pokazuje ten sam snapshot bez ponownej analizy; wygasły albo
// nieprawidłowy token daje komunikat, nie dane ani błąd 500.
import { createHmac } from "node:crypto";

import type { Browser, BrowserContext, Page } from "@playwright/test";

import { API_URL, PARCELS } from "./support/control";
import { analyzeParcelId, expect, openApp, test, waitForStableRender } from "./support/fixtures";

// Sekret z docker-compose.e2e.yml (ACCESS_TOKEN_SECRET); kid „default” to klucz z pojedynczego sekretu.
// Stos E2E działa na http://frontend:3000 (kontekst niezabezpieczony): schowek jest niedostępny, więc UI pokazuje link
// w polu do skopiowania; na HTTPS/localhost jest kopiowany od razu (obie ścieżki pokrywa test jednostkowy ShareButton).
const SHARE_NOTE = /Link skopiowany do schowka|Skopiuj link poniżej/;
const E2E_SECRET = "e2e-only-secret-not-used-anywhere-else";

/** Token dostępu v2 podpisany sekretem stosu E2E; `expiresAt` w sekundach UNIX. */
function signToken(analysisId: number, expiresAt: number): string {
  const payload = Buffer.from(`analysis-access:v2:${analysisId}|${expiresAt}`, "ascii");
  const signature = createHmac("sha256", E2E_SECRET).update(payload).digest("base64url");
  return `v2.${expiresAt}.default.${signature}`;
}

/** Świeży kontekst: bez cookies i localStorage; kafle OSM są podstawiane, każdy inny adres spoza stosu jest blokowany. */
async function freshContext(browser: Browser, options: { mobile?: boolean } = {}): Promise<{ context: BrowserContext; blocked: string[] }> {
  const context = await browser.newContext({
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    viewport: options.mobile ? { width: 375, height: 812 } : { width: 1280, height: 800 },
    locale: "pl-PL",
    reducedMotion: "reduce",
    serviceWorkers: "block",
  });
  const blocked: string[] = [];
  const allowed = new Set([new URL(process.env.E2E_BASE_URL ?? "http://localhost:3000").origin, new URL(API_URL).origin]);
  await context.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (url.protocol === "data:" || url.protocol === "blob:" || allowed.has(url.origin)) return route.continue();
    if (url.hostname === "tile.openstreetmap.org") return route.fulfill({ status: 204 });
    blocked.push(url.href.slice(0, 200));
    return route.abort("blockedbyclient");
  });
  return { context, blocked };
}

async function shareLink(page: Page): Promise<string> {
  await page.getByRole("button", { name: "Udostępnij" }).click();
  await expect(page.getByText(/Link skopiowany do schowka|Skopiuj link poniżej/)).toBeVisible();
  const copied = page.getByLabel("Link do udostępnienia");
  if (await copied.count()) return copied.inputValue();
  return page.evaluate(() => navigator.clipboard.readText());
}

async function analysisIdOf(page: Page): Promise<number> {
  const card = page.locator("section.result-card");
  await card.getByRole("button", { name: /Geometria/ }).click();
  return Number(await card.getByText("ID analizy").locator("xpath=following-sibling::dd").innerText());
}

test("adres z parcelą: wynik trafia do URL, wstecz/dalej odtwarza stan, a ?parcel= uruchamia analizę", async ({ page }) => {
  await openApp(page);
  await analyzeParcelId(page, PARCELS.krakow);
  await expect(page.locator("section.result-card")).toBeVisible();
  await expect(page).toHaveURL(new RegExp(`[?&]parcel=${encodeURIComponent(PARCELS.krakow).replace(/[.]/g, "\\.")}`));

  // Nowe otwarcie samego adresu w tej samej karcie uruchamia analizę tej działki (cache backendu), bez wpisywania.
  // Widok mapy (`view`) dopisuje się do adresu po zakończeniu ruchu mapy, więc porównujemy stan nawigacyjny.
  const navigation = (value: string) => {
    const params = new URL(value).searchParams;
    return `${params.get("parcel")}|${params.get("layer")}`;
  };
  const url = page.url();
  await page.goto("/");
  await expect(page.locator("section.result-card")).toHaveCount(0);
  await page.goBack();
  await expect.poll(() => navigation(page.url())).toBe(navigation(url));
  await expect(page.locator("section.result-card")).toBeVisible();

  // Wstecz do pustej strony czyści wynik, dalej przywraca go.
  await page.goto("/");
  await page.goto(url);
  await expect(page.locator("section.result-card")).toBeVisible();
  await page.goBack();
  await expect(page.locator("section.result-card")).toHaveCount(0);
  await page.goForward();
  await expect(page.locator("section.result-card")).toBeVisible();
});

test("link udostępnienia otwarty w świeżym kontekście odtwarza ten sam snapshot bez ponownej analizy", async ({ page, context, browser }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await openApp(page);
  await analyzeParcelId(page, PARCELS.krakow);
  const card = page.locator("section.result-card");
  await expect(card).toBeVisible();
  const analysisId = await analysisIdOf(page);
  const link = await shareLink(page);
  expect(link).toMatch(new RegExp(`/a/${analysisId}\\?t=v2\\.\\d+\\.default\\.[A-Za-z0-9_-]{43}$`));

  const original = await card.innerText();

  const { context: fresh, blocked } = await freshContext(browser);
  const guest = await fresh.newPage();
  const posts: string[] = [];
  const snapshot: string[] = [];
  guest.on("request", (request) => {
    if (request.method() === "POST") posts.push(new URL(request.url()).pathname);
  });
  guest.on("response", (response) => {
    const hash = response.headers()["x-snapshot-sha256"];
    if (hash && new URL(response.url()).pathname === `/analyze/${analysisId}`) snapshot.push(hash);
  });
  await guest.goto(link);
  const guestCard = guest.locator("section.result-card");
  await expect(guestCard).toBeVisible();
  await guestCard.getByRole("button", { name: /Geometria/ }).click();

  // Ten sam wynik, ten sam skrót snapshotu, ani jednej nowej analizy.
  expect(posts.filter((path) => path === "/analyze")).toEqual([]);
  expect(snapshot).toHaveLength(1);
  const stored = (await (await guest.request.get(`${API_URL}/analyze/${analysisId}`, { headers: { "X-Analysis-Token": new URL(link).searchParams.get("t")! } })).headers())["x-snapshot-sha256"];
  expect(stored).toBe(snapshot[0]);
  expect(await guestCard.getByText("ID analizy").locator("xpath=following-sibling::dd").innerText()).toBe(String(analysisId));
  const fresh_text = await guestCard.innerText();
  for (const fragment of ["Geometria", "Pobierz raport PDF"]) {
    expect(original).toContain(fragment);
    expect(fresh_text).toContain(fragment);
  }
  // Adres z tokenem nie jest przepisywany i nie wycieka w `Referer` (nagłówek strony: no-referrer).
  expect(guest.url()).toBe(link);
  const pageResponse = await guest.request.get(link);
  expect(pageResponse.headers()["referrer-policy"]).toBe("no-referrer");
  expect(blocked).toEqual([]);
  await fresh.close();
});

test("wygasły, błędny i cudzy token: komunikat bez danych analizy", async ({ page, context, browser }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await openApp(page);
  await analyzeParcelId(page, PARCELS.krakow);
  await expect(page.locator("section.result-card")).toBeVisible();
  const analysisId = await analysisIdOf(page);
  const now = Math.floor(Date.now() / 1000);

  const { context: fresh } = await freshContext(browser);
  const guest = await fresh.newPage();
  const statuses: number[] = [];
  guest.on("response", (response) => {
    if (new URL(response.url()).pathname === `/analyze/${analysisId}`) statuses.push(response.status());
  });
  const cases: Array<[string, string]> = [
    ["wygasły", `/a/${analysisId}?t=${signToken(analysisId, now - 3600)}`],
    ["błędny podpis", `/a/${analysisId}?t=v2.${now + 3600}.default.${"A".repeat(43)}`],
    ["token innej analizy", `/a/${analysisId}?t=${signToken(analysisId + 1, now + 3600)}`],
    ["brak tokenu", `/a/${analysisId}`],
  ];
  for (const [, path] of cases) {
    await guest.goto(path);
    const alert = guest.getByTestId("saved-analysis-error");
    await expect(alert).toBeVisible();
    await expect(alert).toContainText(/nieprawidłowy|wygasł|niepełny/);
    await expect(guest.locator("section.result-card")).toHaveCount(0);
    await expect(guest.getByRole("link", { name: "Uruchom nową analizę" })).toHaveAttribute("href", "/");
  }
  // Serwer odpowiada jednolicie 403 (nigdy 500), a „brak tokenu” w ogóle nie wysyła żądania do API.
  expect(statuses).toEqual([403, 403, 403]);

  // Poprawny token dla nieistniejącej analizy: 404 z komunikatem, nie 500.
  await guest.goto(`/a/987654?t=${signToken(987654, now + 3600)}`);
  await expect(guest.getByTestId("saved-analysis-error")).toContainText("Nie znaleziono zapisanej analizy");
  await fresh.close();
});

test("ekran udostępniania na pulpicie", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await openApp(page);
  await analyzeParcelId(page, PARCELS.krakow);
  await expect(page.locator("section.result-card")).toBeVisible();
  await page.getByRole("button", { name: "Udostępnij" }).click();
  await expect(page.getByText(SHARE_NOTE)).toBeVisible();
  await page.locator(".share-status").scrollIntoViewIfNeeded();
  await waitForStableRender(page, ".map-canvas");
  await expect(page).toHaveScreenshot("share-desktop.png", { mask: [page.getByTestId("share-expiry"), page.locator(".share-url")] });
});

test.describe("mobile 375×812", () => {
  test.use({ viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true });

  test("ekran udostępniania w arkuszu wyniku", async ({ page, context }) => {
    await context.grantPermissions(["clipboard-read", "clipboard-write"]);
    await openApp(page);
    await analyzeParcelId(page, PARCELS.krakow);
    await expect(page.locator("section.result-card")).toBeVisible();
    const share = page.getByRole("button", { name: "Udostępnij" });
    await share.scrollIntoViewIfNeeded();
    await share.click();
    await expect(page.getByText(SHARE_NOTE)).toBeVisible();
    await page.locator(".share-status").scrollIntoViewIfNeeded();
    await waitForStableRender(page, ".map-canvas");
    await expect(page).toHaveScreenshot("share-mobile.png", { mask: [page.getByTestId("share-expiry"), page.locator(".share-url")] });
  });
});
