// AU-307 / D-20: układ mobilny. Poniżej 768 px mapa jest pełnoekranowa, wyszukiwanie to kompaktowy pasek, a wynik i panel
// POG leżą w osobnych arkuszach dolnych (zwinięty / połowa / pełny). Sprawdza proporcje mapy, brak nakładania (D-20),
// dostępność wszystkich funkcji, cele dotykowe >= 44 px, klawiaturę oraz układ tabletowy 768×1024 (układ pulpitowy).
import type { Locator, Page } from "@playwright/test";

import { PARCELS } from "./support/control";
import { analyzeParcelId, expect, openApp, openSearch, test, waitForStableRender } from "./support/fixtures";
import { coveredSearchControls } from "./support/layout";
import { horizontalOverflow, intersects, isTopmostAtCenter, smallTouchTargets, visibleRect } from "./support/mobileLayout";

const VIEWPORT = { width: 375, height: 812 };

async function shot(page: Page, name: string): Promise<void> {
  await waitForStableRender(page, ".map-canvas");
  await expect(page).toHaveScreenshot(`${name}.png`, {
    mask: [page.locator("time"), page.getByText(/\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/)],
    fullPage: false,
  });
}

const resultSheet = (page: Page): Locator => page.getByRole("region", { name: "Wynik analizy", exact: true });
const layersSheet = (page: Page): Locator => page.getByRole("region", { name: "Warstwy mapy i panel POG" });

async function analyzeKrakow(page: Page): Promise<void> {
  await analyzeParcelId(page, PARCELS.krakow);
  await expect(page.locator("section.result-card")).toBeVisible();
}

test.describe("mobile 375×812", () => {
  test.use({ viewport: VIEWPORT, isMobile: true, hasTouch: true });

  test("stan domyślny: mapa pełnoekranowa (>= 50% wysokości), kompaktowy pasek, brak arkuszy i poziomego przewijania", async ({ page }) => {
    await openApp(page);
    const map = (await visibleRect(page, ".map-canvas"))!;
    expect(map.height).toBeGreaterThanOrEqual(VIEWPORT.height * 0.5);
    // Cała pozostała wysokość po nagłówku (48 px) należy do mapy.
    expect(map.height).toBeGreaterThanOrEqual(VIEWPORT.height - 60);
    expect(await horizontalOverflow(page)).toBeLessThanOrEqual(0);

    const bar = (await visibleRect(page, ".mobile-bar"))!;
    expect(bar.height).toBeLessThanOrEqual(60);
    await expect(page.getByRole("button", { name: "Znajdź działkę", exact: true })).toHaveAttribute("aria-expanded", "false");
    await expect(page.getByRole("tab", { name: "Adres" })).toHaveCount(0);
    await expect(resultSheet(page)).toHaveCount(0);
    await expect(layersSheet(page)).toBeHidden();
    expect(await visibleRect(page, ".pog-map-panel")).toBeNull();
    expect(await smallTouchTargets(page), "cele dotykowe < 44 px (stan domyślny)").toEqual([]);
  });

  test("wyszukiwanie: pasek otwiera panel, który nie zasłania przycisków; po analizie panel się zamyka", async ({ page }) => {
    await openApp(page);
    await openSearch(page);
    await expect(page.getByRole("tab", { name: "Mapa" })).toBeVisible();
    expect(await coveredSearchControls(page)).toEqual([]);
    expect(await smallTouchTargets(page), "cele dotykowe < 44 px (panel wyszukiwania)").toEqual([]);
    await shot(page, "search-open-mobile");

    await analyzeKrakow(page);
    await expect(page.getByRole("button", { name: "Znajdź działkę", exact: true })).toHaveAttribute("aria-expanded", "false");
    await expect(page.getByRole("tab", { name: "Adres" })).toHaveCount(0);
    await expect(resultSheet(page)).toHaveAttribute("data-state", "half");
  });

  test("arkusz wyniku: połowa zostawia mapie >= 50% wysokości; trzy stany, klawiatura i zrzuty", async ({ page }) => {
    await openApp(page);
    await analyzeKrakow(page);
    const sheet = resultSheet(page);
    const handle = sheet.getByRole("button", { name: /arkusz: Wynik analizy/ });

    // Połowa: mapa nad arkuszem ma >= 50% wysokości ekranu.
    await expect(sheet).toHaveAttribute("data-state", "half");
    await expect(handle).toHaveAttribute("aria-expanded", "true");
    const half = (await visibleRect(page, ".result-sheet"))!;
    expect(half.y).toBeGreaterThanOrEqual(VIEWPORT.height * 0.5);
    expect(await horizontalOverflow(page)).toBeLessThanOrEqual(0);
    expect(await smallTouchTargets(page), "cele dotykowe < 44 px (arkusz wyniku)").toEqual([]);
    // Nagłówek wyniku jest widoczny w arkuszu, a przycisk PDF osiągalny po przewinięciu.
    await expect(sheet.getByRole("heading", { level: 2, name: PARCELS.krakow })).toBeVisible();
    await sheet.getByRole("button", { name: "Pobierz raport PDF" }).scrollIntoViewIfNeeded();
    await expect(sheet.getByRole("button", { name: "Pobierz raport PDF" })).toBeVisible();
    await sheet.locator(".bottom-sheet-body").evaluate((element) => element.scrollTo(0, 0));

    // Atrybucja mapy leży nad arkuszem, a przełącznik podkładu (lewy górny róg) jest osiągalny i nie zasłania innych kontrolek.
    expect(await isTopmostAtCenter(page, ".basemap-toggle")).toBe(true);
    const basemap = (await visibleRect(page, ".basemap-corner"))!;
    expect(basemap.y + basemap.height).toBeLessThanOrEqual(half.y);
    expect(intersects(basemap, (await visibleRect(page, ".mobile-bar"))!)).toBe(false);
    expect(intersects(basemap, (await visibleRect(page, ".maplibregl-ctrl-top-right"))!)).toBe(false);
    const attribution = (await visibleRect(page, ".maplibregl-ctrl-attrib-button"))!;
    expect(attribution.y + attribution.height).toBeLessThanOrEqual(half.y + 1);
    expect(await isTopmostAtCenter(page, ".maplibregl-ctrl-attrib-button")).toBe(true);

    // Pełny ekran (przycisk) — arkusz sięga do paska wyszukiwania (nagłówek 48 px + pasek ok. 58 px).
    await sheet.getByRole("button", { name: "Rozwiń arkusz na całą wysokość" }).click();
    await expect(sheet).toHaveAttribute("data-state", "full");
    const full = (await visibleRect(page, ".result-sheet"))!;
    expect(full.y).toBeLessThanOrEqual(120);
    expect(await smallTouchTargets(page), "cele dotykowe < 44 px (pełny arkusz)").toEqual([]);
    await shot(page, "result-sheet-full-mobile");

    // Escape cofa o jeden stopień, a fokus zostaje na uchwycie.
    await page.keyboard.press("Escape");
    await expect(sheet).toHaveAttribute("data-state", "half");

    // Zwinięty: tylko uchwyt z identyfikatorem; treść niedostępna z klawiatury (inert); mapa niemal cała.
    await handle.click();
    await expect(sheet).toHaveAttribute("data-state", "collapsed");
    await expect(handle).toHaveAttribute("aria-expanded", "false");
    const collapsed = (await visibleRect(page, ".result-sheet"))!;
    expect(collapsed.height).toBeLessThanOrEqual(64);
    await expect(sheet.locator(".bottom-sheet-body")).toHaveAttribute("inert", "");
    await expect(sheet.getByRole("button", { name: "Wyczyść wynik" })).toBeHidden();
    expect(await smallTouchTargets(page), "cele dotykowe < 44 px (arkusz zwinięty)").toEqual([]);
    await shot(page, "result-sheet-collapsed-mobile");

    // Klawiatura: strzałka w górę na uchwycie rozwija; Tab wchodzi do treści.
    await handle.focus();
    await page.keyboard.press("ArrowUp");
    await expect(sheet).toHaveAttribute("data-state", "half");
    await page.keyboard.press("Tab");
    await expect(sheet.locator(":focus")).toHaveCount(1);
  });

  test("przeciągnięcie uchwytu zmienia stan arkusza (dotyk)", async ({ page }) => {
    await openApp(page);
    await analyzeKrakow(page);
    const handle = resultSheet(page).getByRole("button", { name: /arkusz: Wynik analizy/ });
    const box = (await handle.boundingBox())!;
    const x = box.x + box.width / 2;
    const y = box.y + box.height / 2;
    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(x, y - 120, { steps: 6 });
    await page.mouse.up();
    await expect(resultSheet(page)).toHaveAttribute("data-state", "full");
    const box2 = (await handle.boundingBox())!;
    await page.mouse.move(box2.x + box2.width / 2, box2.y + 20);
    await page.mouse.down();
    await page.mouse.move(box2.x + box2.width / 2, box2.y + 200, { steps: 6 });
    await page.mouse.up();
    await expect(resultSheet(page)).toHaveAttribute("data-state", "half");
  });

  test("D-20: warstwy w osobnym arkuszu — stos wyniku nie nachodzi na panel POG, a wszystkie funkcje są dostępne", async ({ page }) => {
    await openApp(page);
    await analyzeKrakow(page);
    const layersButton = page.getByRole("button", { name: "Warstwy", exact: true });

    // Przed otwarciem warstw panel POG nie zajmuje miejsca na mapie ani w arkuszu wyniku.
    expect(await visibleRect(page, ".pog-map-panel")).toBeNull();
    const resultRect = (await visibleRect(page, ".result-sheet"))!;

    await layersButton.click();
    const sheet = layersSheet(page);
    await expect(sheet).toBeVisible();
    await expect(layersButton).toHaveAttribute("aria-expanded", "true");
    // Fokus przechodzi na uchwyt arkusza warstw; arkusz wyniku jest przykryty (niewidoczny i inert).
    await expect(sheet.getByRole("button", { name: /Zwiń arkusz/ })).toBeFocused();
    expect(await visibleRect(page, ".result-sheet")).toBeNull();
    const layersRect = (await visibleRect(page, ".layers-sheet"))!;
    expect(layersRect.y).toBeGreaterThanOrEqual(VIEWPORT.height * 0.5);

    // Panel POG, przełączniki podglądów (MPZP, POG, uzbrojenie), widok 3D i pokrycie są w arkuszu warstw.
    await expect(sheet.getByRole("region", { name: /Plan ogólny gminy/ })).toBeVisible();
    await expect(sheet.getByRole("complementary", { name: "Warstwy podglądowe" })).toBeAttached();
    await expect(sheet.getByRole("region", { name: /Widok 3D/ })).toBeAttached();
    await expect(sheet.getByText(/Brak obiektów na mapie nie potwierdza/)).toBeAttached();
    expect(await smallTouchTargets(page), "cele dotykowe < 44 px (arkusz warstw)").toEqual([]);
    expect(await horizontalOverflow(page)).toBeLessThanOrEqual(0);
    await shot(page, "layers-sheet-mobile");

    // Przełącznik podglądu działa dotykiem po przewinięciu arkusza.
    const mpzp = sheet.getByRole("switch", { name: /MPZP/ });
    await mpzp.scrollIntoViewIfNeeded();
    const before = await mpzp.getAttribute("aria-checked");
    await mpzp.click();
    await expect(mpzp).not.toHaveAttribute("aria-checked", before ?? "");

    // Escape w połowie zamyka arkusz warstw; wynik wraca w tym samym stanie, a fokus na przycisku „Warstwy”.
    await page.keyboard.press("Escape");
    await expect(layersSheet(page)).toBeHidden();
    await expect(layersButton).toBeFocused();
    await expect(resultSheet(page)).toHaveAttribute("data-state", "half");
    const resultAgain = (await visibleRect(page, ".result-sheet"))!;
    expect(resultAgain.y).toBeCloseTo(resultRect.y, 0);
  });

  test("D-20: inspektor POG i wynik w jednym arkuszu nie nachodzą na siebie, a mapa nad arkuszem zostaje klikalna", async ({ page }) => {
    await openApp(page);
    await analyzeKrakow(page);
    // Klik w mapę nad arkuszem otwiera inspektor (bez analizy) — oba bloki leżą w jednym, przewijanym arkuszu.
    await page.mouse.click(VIEWPORT.width / 2, 250);
    const sheet = resultSheet(page);
    await expect(sheet.getByTestId("pog-inspector")).toBeVisible();
    const inspector = (await sheet.getByTestId("pog-inspector").boundingBox())!;
    const card = (await sheet.locator("section.result-card").boundingBox())!;
    expect(intersects(inspector, card)).toBe(false);
    expect(await smallTouchTargets(page), "cele dotykowe < 44 px (inspektor)").toEqual([]);
  });

  test("układ nie zależy od obrotu: po obrocie do poziomu strona nie ma poziomego przewijania", async ({ page }) => {
    await openApp(page);
    await analyzeKrakow(page);
    await page.setViewportSize({ width: 740, height: 360 });
    await expect(page.locator("section.result-card")).toBeVisible();
    expect(await horizontalOverflow(page)).toBeLessThanOrEqual(0);
    const map = (await visibleRect(page, ".map-canvas"))!;
    expect(map.height).toBeGreaterThan(250);
  });
});

test.describe("tablet 768×1024 (układ pulpitowy od 768 px)", () => {
  test.use({ viewport: { width: 768, height: 1024 }, isMobile: true, hasTouch: true });

  test("stan początkowy: panel wyszukiwania i panel POG nie nachodzą na siebie ani nie wychodzą poza ekran", async ({ page }) => {
    await openApp(page);
    await expect(page.getByRole("button", { name: "Warstwy", exact: true })).toHaveCount(0);
    expect(await horizontalOverflow(page)).toBeLessThanOrEqual(0);
    expect(await coveredSearchControls(page)).toEqual([]);
    const search = (await visibleRect(page, ".search-panel"))!;
    const controls = (await visibleRect(page, ".map-controls"))!;
    expect(intersects(search, controls)).toBe(false);
    expect(search.x + search.width).toBeLessThanOrEqual(768);
    expect(controls.x + controls.width).toBeLessThanOrEqual(768);
    await shot(page, "initial-tablet");
  });

  test("wynik: stos wyniku nie nachodzi na panel wyszukiwania ani panel POG", async ({ page }) => {
    await openApp(page);
    await analyzeKrakow(page);
    const stack = (await visibleRect(page, ".result-stack"))!;
    const search = (await visibleRect(page, ".search-panel"))!;
    const controls = (await visibleRect(page, ".map-controls"))!;
    expect(intersects(stack, search)).toBe(false);
    expect(intersects(stack, controls)).toBe(false);
    expect(stack.x + stack.width).toBeLessThanOrEqual(768);
    expect(await horizontalOverflow(page)).toBeLessThanOrEqual(0);
    await shot(page, "result-krakow-tablet");
  });
});
