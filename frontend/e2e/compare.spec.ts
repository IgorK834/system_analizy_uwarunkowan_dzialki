// #350 (AU-504): porównanie dwóch zapisanych analiz obok siebie. Dwie prawdziwe analizy (Kraków i Warszawa z dwiema
// strefami) są udostępniane linkami z tokenem, a widok /compare czyta je ze snapshotów. Druga analiza powstaje przy awarii
// usługi ISOK, więc sekcja powodzi jest tam „brak danych” (nie „brak ograniczeń”, nie 0).
import type { Page } from "@playwright/test";

import { controlApi, PARCELS } from "./support/control";
import { analyzeParcelId, expect, openApp, test, waitForStableRender } from "./support/fixtures";

async function shareLink(page: Page): Promise<string> {
  await page.getByRole("button", { name: "Udostępnij" }).click();
  await expect(page.getByText(/Link skopiowany do schowka|Skopiuj link poniżej/)).toBeVisible();
  const field = page.getByLabel("Link do udostępnienia");
  if (await field.count()) return field.inputValue();
  return page.evaluate(() => navigator.clipboard.readText());
}

test("porównanie dwóch działek: różnice, brak danych bez zera i brak oceny punktowej", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await openApp(page);
  await analyzeParcelId(page, PARCELS.krakow);
  await expect(page.locator("section.result-card")).toBeVisible();
  const first = await shareLink(page);

  await controlApi.setFault("isok", "http_5xx");
  await openApp(page);
  await analyzeParcelId(page, PARCELS.warszawaMultiZone);
  await expect(page.locator("section.result-card")).toBeVisible();
  const second = await shareLink(page);

  const requests: string[] = [];
  page.on("request", (request) => requests.push(`${request.method()} ${new URL(request.url()).pathname}`));
  await page.goto("/compare");
  await expect(page.getByRole("heading", { name: "Porównanie działek" })).toBeVisible();

  // Link bez tokenu nie otwiera analizy; drugi slot jest wymagany.
  await page.getByTestId("compare-link-0").fill(first.split("?")[0]);
  await page.getByRole("button", { name: "Porównaj" }).click();
  await expect(page.getByTestId("compare-error-0")).toContainText("To nie jest link udostępnienia");
  await expect(page.getByTestId("compare-error-1")).toContainText("Podaj link");

  await page.getByTestId("compare-link-0").fill(first);
  await page.getByTestId("compare-link-1").fill(second);
  await page.getByRole("button", { name: "Porównaj" }).click();
  const view = page.getByTestId("compare-view");
  await expect(view).toBeVisible();
  expect(page.url()).not.toContain("?");

  // Obie działki obok siebie (nagłówki kolumn) i wartości z różnych analiz.
  await expect(view.getByRole("columnheader", { name: PARCELS.krakow.replace(/^\d+_/, "") }).first()).toBeVisible();
  expect(await view.getByRole("columnheader").count()).toBeGreaterThanOrEqual(6);
  const area = view.getByTestId("compare-row-parcel-area");
  await expect(area).toHaveAttribute("data-verdict", "different");

  // Sekcja powodzi: Kraków ma wynik, Warszawa przy awarii ISOK — brak danych z powodem, bez różnicy liczbowej.
  const flood = view.getByTestId("compare-row-flood-share");
  await expect(flood).toHaveAttribute("data-verdict", "incomplete");
  await expect(flood.locator("td").nth(1)).toContainText("brak danych");
  await expect(flood.locator("td").nth(1)).toContainText("brak wyniku nie oznacza braku ograniczeń");
  await expect(view.getByTestId("compare-delta-flood-share-1")).toHaveText("względem pierwszej: brak danych");
  await expect(view).toContainText("nie jest oceną punktową");
  await expect(view).not.toContainText(/ranking|lepsza działka/i);

  // Filtr różnic zostawia tylko wiersze z różnicą albo brakiem danych.
  await page.getByRole("checkbox", { name: "Pokaż tylko różnice" }).check();
  await expect(view.getByTestId("compare-row-parcel-area")).toBeVisible();
  for (const verdict of await view.locator("tbody tr").evaluateAll((rows) => rows.map((row) => row.getAttribute("data-verdict")))) {
    expect(["different", "incomplete"]).toContain(verdict);
  }
  await page.getByRole("checkbox", { name: "Pokaż tylko różnice" }).uncheck();

  // Porównanie czyta tylko zapisane snapshoty: ani jednej nowej analizy, ani wydania linku.
  expect(requests.filter((entry) => entry.startsWith("POST"))).toEqual([]);

  // Zrzut: grupa „Ryzyka” z wartością po lewej i „brak danych” z powodem po prawej.
  await view.getByTestId("compare-group-risks").scrollIntoViewIfNeeded();
  await page.evaluate(() => window.scrollBy(0, 160));
  await waitForStableRender(page, ".compare-view");
  await expect(page).toHaveScreenshot("compare-desktop.png");
});

test("odmowa dostępu do jednej analizy: komunikat przy właściwym polu, bez porównania", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await openApp(page);
  await analyzeParcelId(page, PARCELS.krakow);
  await expect(page.locator("section.result-card")).toBeVisible();
  const link = await shareLink(page);
  const forged = link.replace(/\.[A-Za-z0-9_-]{43}$/, `.${"A".repeat(43)}`);

  await page.goto("/compare");
  await page.getByTestId("compare-link-0").fill(link);
  await page.getByTestId("compare-link-1").fill(forged);
  await page.getByRole("button", { name: "Porównaj" }).click();
  await expect(page.getByTestId("compare-error-1")).toContainText("nieprawidłowy albo wygasł");
  await expect(page.getByTestId("compare-view")).toHaveCount(0);
});
