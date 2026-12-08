// Pomiary układu strony wykonywane w przeglądarce (`document.elementFromPoint`, prostokąty elementów).
import type { Page } from "@playwright/test";

/** Dla każdej widocznej na ekranie pozycji listy: element w jej środku to ta pozycja (albo jej potomek), a nie panel POG ani inna kontrolka. */
export async function suggestionsAreUncovered(page: Page): Promise<{ count: number; covered: string[] }> {
  return page.evaluate(() => {
    const listElement = document.querySelector<HTMLElement>("#address-suggestions")!;
    const listRect = listElement.getBoundingClientRect();
    const options = [...listElement.querySelectorAll<HTMLElement>("[role='option']")];
    const covered: string[] = [];
    let checked = 0;
    for (const option of options) {
      const rect = option.getBoundingClientRect();
      const x = rect.left + rect.width / 2;
      const y = rect.top + rect.height / 2;
      // Lista przewija się: pozycje poza jej widoczną częścią albo poza oknem nie są jeszcze na ekranie.
      const onScreen =
        x >= 0 && y >= 0 && x <= window.innerWidth && y <= window.innerHeight &&
        y >= listRect.top && y <= listRect.bottom && x >= listRect.left && x <= listRect.right;
      if (!onScreen) continue;
      checked += 1;
      const hit = document.elementFromPoint(x, y);
      if (!hit || !option.contains(hit)) {
        covered.push(`${option.textContent?.trim()} → ${hit ? hit.tagName + "." + hit.className : "brak elementu"}`);
      }
    }
    // Lista nie może zachodzić na panel POG ani kontrolki mapy.
    const list = listRect;
    for (const selector of [".map-controls", ".pog-map-panel"]) {
      const element = document.querySelector(selector);
      if (!element) continue;
      const other = element.getBoundingClientRect();
      const overlaps = list.left < other.right && list.right > other.left && list.top < other.bottom && list.bottom > other.top;
      if (overlaps) {
        // Zachodzenie jest dopuszczalne tylko, gdy lista leży NAD panelem (elementFromPoint w obszarze wspólnym).
        const x = Math.max(list.left, other.left) + 4;
        const y = Math.max(list.top, other.top) + 4;
        const hit = document.elementFromPoint(x, y);
        if (!hit || !listElement.contains(hit)) {
          covered.push(`obszar wspólny z ${selector} zajmuje ${hit ? hit.tagName + "." + hit.className : "nic"}`);
        }
      }
    }
    return { count: checked, covered };
  });
}


/**
 * Kontrolki panelu wyszukiwania (przyciski, pola, zakładki), których środek jest zasłonięty przez inny element
 * (np. panel warstw POG). Pusta lista = każda kontrolka jest klikalna tam, gdzie ją widać.
 */
export async function coveredSearchControls(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const panel = document.querySelector<HTMLElement>("section.search-panel");
    if (!panel) return ["brak panelu wyszukiwania"];
    const covered: string[] = [];
    const controls = panel.querySelectorAll<HTMLElement>("button, input, select, textarea, a[href]");
    for (const control of controls) {
      const rect = control.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0) continue;
      const x = rect.left + rect.width / 2;
      const y = rect.top + rect.height / 2;
      if (y < 0 || y > window.innerHeight || x < 0 || x > window.innerWidth) continue;
      const hit = document.elementFromPoint(x, y);
      if (!hit || !control.contains(hit)) {
        const label = control.getAttribute("aria-label") ?? control.textContent?.trim() ?? control.id ?? control.tagName;
        covered.push(`${label} → ${hit ? hit.tagName + "." + hit.className : "brak elementu"}`);
      }
    }
    return covered;
  });
}
