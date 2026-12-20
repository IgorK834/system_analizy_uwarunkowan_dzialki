// #330 (AU-304): wyszukiwanie gmina → obręb → numer działki z potwierdzeniem w ULDK oraz „działka w moim położeniu”.
// Lista gmin i obrębów pochodzi z lokalnego rejestru zasianego z zamrożonych odpowiedzi PRG WFS, a numery — z realnych
// odpowiedzi ULDK (patrz docs/operations/e2e.md). Geolokalizacja: locate-parcel.spec.ts.
import { controlApi } from "./support/control";
import { collectAnalyzeBodies, expect, openApp, openSearch, test, waitForStableRender } from "./support/fixtures";

async function openUnitTab(page: import("@playwright/test").Page): Promise<void> {
  await openApp(page);
  await openSearch(page);
  await page.getByRole("tab", { name: "Gmina i obręb" }).click();
}

async function pickGoraKalwaria(page: import("@playwright/test").Page): Promise<void> {
  await page.getByRole("combobox", { name: "Gmina" }).fill("Góra Kal");
  await page.getByRole("option", { name: /Góra Kalwaria - miasto/ }).click();
  await expect(page.getByRole("combobox", { name: "Obręb" })).toBeEnabled();
}

test("Góra Kalwaria → 0701 → 23/8: numer potwierdzony w ULDK, analiza tej działki, wynik zapisany w bazie", async ({ page }) => {
  const bodies = collectAnalyzeBodies(page);
  await openUnitTab(page);
  await page.getByRole("combobox", { name: "Gmina" }).fill("Góra Kal");
  const options = page.getByRole("listbox").getByRole("option");
  await expect(options).toHaveCount(2);
  await expect(options.first()).toContainText("powiat piaseczyński");
  await waitForStableRender(page, ".map-canvas");
  await expect(page).toHaveScreenshot("unit-search-suggestions-desktop.png", { fullPage: false });

  await page.getByRole("option", { name: /miasto/ }).click();
  await page.getByRole("combobox", { name: "Obręb" }).selectOption("141801_4.0701");
  await page.getByLabel("Numer działki").fill("23/8");
  await page.getByRole("button", { name: "Analizuj działkę" }).click();

  const card = page.locator("section.result-card");
  await expect(card.getByRole("heading", { level: 2, name: "141801_4.0701.23/8" })).toBeVisible();
  expect(bodies).toEqual([{ method: "parcel_id", parcel_identifier: "141801_4.0701.23/8" }]);

  await expect.poll(async () => (await controlApi.calls()).uldk).toBeGreaterThanOrEqual(2); // potwierdzenie numeru + analiza
});

test("numer, którego nie ma w ULDK, nie uruchamia analizy i podpowiada istniejące numery z sąsiedztwa", async ({ page }) => {
  const bodies = collectAnalyzeBodies(page);
  await openUnitTab(page);
  await pickGoraKalwaria(page);
  await page.getByRole("combobox", { name: "Obręb" }).selectOption("141801_4.0701");
  await page.getByLabel("Numer działki").fill("23/12");
  await page.getByRole("button", { name: "Analizuj działkę" }).click();

  const miss = page.getByTestId("unit-no-match");
  await expect(miss).toBeVisible();
  await expect(miss).toContainText("Nie znaleziono działki 23/12 w obrębie 0701");
  for (const suggestion of ["23/11", "23/10", "23/9"]) {
    await expect(miss.getByRole("button", { name: suggestion, exact: true })).toBeVisible();
  }
  await waitForStableRender(page, ".map-canvas");
  await expect(page).toHaveScreenshot("unit-search-no-match-desktop.png", { fullPage: false });
  expect(bodies).toEqual([]);

  await miss.getByRole("button", { name: "23/11", exact: true }).click();
  await expect(page.getByLabel("Numer działki")).toHaveValue("23/11");
  await expect(page.getByLabel("Numer działki")).toBeFocused();
});

test("cała ścieżka z klawiatury: gmina, obręb, numer i Enter", async ({ page }) => {
  const bodies = collectAnalyzeBodies(page);
  await openUnitTab(page);
  await page.getByRole("combobox", { name: "Gmina" }).focus();
  await page.keyboard.type("Góra Kal");
  await expect(page.getByRole("listbox")).toBeVisible();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("combobox", { name: "Obręb" })).toBeEnabled();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("combobox", { name: "Obręb" })).toBeFocused();
  await page.getByRole("combobox", { name: "Obręb" }).selectOption({ label: "0701" });
  await page.keyboard.press("Tab");
  await page.keyboard.type("23/8");
  await page.keyboard.press("Enter");
  await expect(page.locator("section.result-card")).toBeVisible();
  expect(bodies).toEqual([{ method: "parcel_id", parcel_identifier: "141801_4.0701.23/8" }]);
});

/** Pozycje listy gmin widoczne na ekranie: w środku każdej jest ona sama (a nie panel POG ani kontrolka mapy). */
async function unitOptionsCovered(page: import("@playwright/test").Page): Promise<{ count: number; covered: string[] }> {
  return page.evaluate(() => {
    const options = [...document.querySelectorAll<HTMLElement>("ul[role='listbox'] [role='option']")];
    const covered: string[] = [];
    let count = 0;
    for (const option of options) {
      const rect = option.getBoundingClientRect();
      const x = rect.left + rect.width / 2;
      const y = rect.top + rect.height / 2;
      if (x < 0 || y < 0 || x > window.innerWidth || y > window.innerHeight) continue;
      count += 1;
      const hit = document.elementFromPoint(x, y);
      if (!hit || !option.contains(hit)) covered.push(option.textContent?.trim() ?? "?");
    }
    return { count, covered };
  });
}

test("lista gmin nie jest zasłonięta przez panel POG (desktop)", async ({ page }) => {
  await openUnitTab(page);
  await page.getByRole("combobox", { name: "Gmina" }).fill("Góra Kal");
  await expect(page.getByRole("listbox")).toBeVisible();
  const probe = await unitOptionsCovered(page);
  expect(probe.count).toBe(2);
  expect(probe.covered).toEqual([]);
});

test.describe("mobile 375×812", () => {
  test.use({ viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true });

  test("lista gmin jest niezasłonięta i mieści się w szerokości ekranu", async ({ page }) => {
    await openUnitTab(page);
    await page.getByRole("combobox", { name: "Gmina" }).fill("Góra Kal");
    await expect(page.getByRole("listbox")).toBeVisible();
    const probe = await unitOptionsCovered(page);
    expect(probe.count).toBe(2);
    expect(probe.covered).toEqual([]);
    const box = (await page.getByRole("listbox").boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(375);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  });
});
