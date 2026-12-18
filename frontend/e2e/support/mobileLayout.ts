// Pomiary układu mobilnego (AU-307) wykonywane w przeglądarce.
import type { Page } from "@playwright/test";

export type Rect = { x: number; y: number; width: number; height: number };

/**
 * Cele dotykowe: widoczne kontrolki (przyciski, podsumowania, zakładki, przełączniki, pola, linki blokowe) mniejsze niż
 * 44 × 44 px. Pole wyboru i przycisk radiowy liczą się razem z etykietą, a link w treści akapitu (`display: inline`) jest
 * wyłączony (WCAG 2.5.8, wyjątek dla linków w tekście). Pusta lista = każdy cel ma co najmniej 44 px.
 */
export async function smallTouchTargets(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const visible = (element: Element): boolean => {
      for (let node: Element | null = element; node; node = node.parentElement) {
        const style = getComputedStyle(node);
        if (style.display === "none" || style.visibility === "hidden") return false;
        if (node.hasAttribute("inert") || node.hasAttribute("hidden")) return false;
      }
      return true;
    };
    const small: string[] = [];
    const selector = "button, summary, select, input:not([type='hidden']), [role='tab'], [role='switch'], a[href]";
    for (const element of document.querySelectorAll<HTMLElement>(selector)) {
      if (!visible(element)) continue;
      if (element instanceof HTMLAnchorElement && getComputedStyle(element).display === "inline") continue;
      const isChoice = element instanceof HTMLInputElement && ["checkbox", "radio"].includes(element.type);
      const target = isChoice ? (element.closest("label") ?? element) : element;
      const rect = target.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0) continue;
      if (rect.width < 43.5 || rect.height < 43.5) {
        const label = element.getAttribute("aria-label") ?? (element.textContent?.trim().slice(0, 40) || element.outerHTML.slice(0, 90));
        small.push(`${element.tagName.toLowerCase()}.${element.className} „${label}” ${Math.round(rect.width)}×${Math.round(rect.height)}`);
      }
    }
    return small;
  });
}

/** Prostokąt pierwszego elementu (współrzędne okna) albo `null`, gdy go nie ma lub jest ukryty. */
export async function visibleRect(page: Page, selector: string): Promise<Rect | null> {
  return page.evaluate((sel) => {
    const element = document.querySelector<HTMLElement>(sel);
    if (!element) return null;
    for (let node: Element | null = element; node; node = node.parentElement) {
      if (getComputedStyle(node).display === "none") return null;
    }
    const rect = element.getBoundingClientRect();
    return rect.width === 0 || rect.height === 0 ? null : { x: rect.x, y: rect.y, width: rect.width, height: rect.height };
  }, selector);
}

export function intersects(a: Rect, b: Rect): boolean {
  return a.x < b.x + b.width && a.x + a.width > b.x && a.y < b.y + b.height && a.y + a.height > b.y;
}

/** Element w środku prostokąta `selector` to ten element (albo jego potomek) — nic go nie zasłania. */
export async function isTopmostAtCenter(page: Page, selector: string): Promise<boolean> {
  return page.evaluate((sel) => {
    const element = document.querySelector<HTMLElement>(sel);
    if (!element) return false;
    const rect = element.getBoundingClientRect();
    const hit = document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2);
    return Boolean(hit && element.contains(hit));
  }, selector);
}

export async function horizontalOverflow(page: Page): Promise<number> {
  return page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
}
