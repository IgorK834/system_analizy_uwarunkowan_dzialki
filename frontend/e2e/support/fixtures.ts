// Wspólne fixtures Playwrighta: determinizm (czas, animacje, kafle bazowe), blokada egressu i czysty stan backendu.
import { expect, test as base, type Locator, type Page, type Request } from "@playwright/test";

import { controlApi } from "./control";

// Kafel mapy podstawowej: jednolity jasnoszary PNG 1×1 (rozciągany przez MapLibre) — zamiast kafli OpenStreetMap.
const BLANK_TILE = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC",
  "base64",
);

/** Zamrożona chwila przeglądarki (`Date`); backend podaje własne znaczniki czasu, więc są maskowane w zrzutach. */
export const FROZEN_TIME = new Date("2026-12-08T10:00:00+01:00");

const FREEZE_CSS = `
  *, *::before, *::after {
    animation: none !important;
    transition: none !important;
    scroll-behavior: auto !important;
    caret-color: transparent !important;
  }
`;

function allowedOrigins(baseURL: string): string[] {
  const origins = new Set<string>([new URL(baseURL).origin]);
  origins.add(new URL(process.env.E2E_API_URL ?? "http://localhost:8000").origin);
  return [...origins];
}

export type Egress = {
  /** Żądania przeglądarki spoza stosu E2E (zablokowane); pusta lista = brak naruszeń. */
  readonly blocked: string[];
  /** Zgłasza oczekiwane naruszenia (test dowodu blokady) — nie zostaną uznane za porażkę. */
  expectBlocked(count: number): void;
  expectBackendViolations(count: number): void;
};

type Fixtures = {
  egress: Egress;
  page: Page;
};

export const test = base.extend<Fixtures>({
  egress: [
    async ({ context, baseURL }, use) => {
      const blocked: string[] = [];
      let expectedBlocked = 0;
      let expectedBackend = 0;
      const origins = allowedOrigins(baseURL ?? "http://localhost:3000");

      await controlApi.waitUntilReady();
      await controlApi.reset();
      await controlApi.clearViolations();

      await context.clock.setFixedTime(FROZEN_TIME);
      await context.addInitScript((css: string) => {
        const apply = () => {
          const style = document.createElement("style");
          style.textContent = css;
          (document.head ?? document.documentElement).appendChild(style);
        };
        if (document.head) apply();
        else document.addEventListener("DOMContentLoaded", apply, { once: true });
      }, FREEZE_CSS);

      await context.route("**/*", async (route) => {
        const request = route.request();
        const url = new URL(request.url());
        if (url.protocol === "data:" || url.protocol === "blob:") return route.continue();
        if (url.hostname === "tile.openstreetmap.org") {
          return route.fulfill({ status: 200, contentType: "image/png", body: BLANK_TILE });
        }
        if (origins.includes(url.origin)) return route.continue();
        blocked.push(`${request.method()} ${request.url().slice(0, 200)}`);
        return route.abort("blockedbyclient");
      });

      await use({
        blocked,
        expectBlocked: (count) => {
          expectedBlocked = count;
        },
        expectBackendViolations: (count) => {
          expectedBackend = count;
        },
      });

      // Każdy test kończy się kontrolą egressu: niczego spoza zamrożonego zbioru nie wolno było zażądać.
      expect(blocked, "przeglądarka zażądała adresu spoza stosu E2E").toHaveLength(expectedBlocked);
      const violations = await controlApi.violations();
      expect(violations, "backend zażądał adresu spoza zamrożonych odpowiedzi").toHaveLength(expectedBackend);
    },
    { auto: true },
  ],
});

export { expect };

/** Żądania `POST /analyze` wysłane przez stronę (ciało JSON), do asercji o tym, co UI faktycznie wysłało. */
export function collectAnalyzeBodies(page: Page): Array<Record<string, unknown>> {
  const bodies: Array<Record<string, unknown>> = [];
  page.on("request", (request: Request) => {
    if (request.method() === "POST" && new URL(request.url()).pathname === "/analyze") {
      bodies.push(request.postDataJSON() as Record<string, unknown>);
    }
  });
  return bodies;
}

/** Największa różnica kanału (0–255), którą uznajemy za szum programowego rasteryzera, a nie zmianę obrazu. */
const RENDER_NOISE = 2;

/** Czy dwa zrzuty PNG mają ten sam rozmiar i różnią się w każdym kanale najwyżej o `RENDER_NOISE` (dekoduje przeglądarka). */
export async function sameRender(page: Page, first: Buffer, second: Buffer): Promise<boolean> {
  if (first.equals(second)) return true;
  return page.evaluate(
    async ({ images, noise }) => {
      const [a, b] = await Promise.all(
        images.map(async (base64) => {
          const bytes = Uint8Array.from(atob(base64), (char) => char.charCodeAt(0));
          const bitmap = await createImageBitmap(new Blob([bytes], { type: "image/png" }));
          const context = new OffscreenCanvas(bitmap.width, bitmap.height).getContext("2d")!;
          context.drawImage(bitmap, 0, 0);
          return context.getImageData(0, 0, bitmap.width, bitmap.height);
        }),
      );
      if (a.width !== b.width || a.height !== b.height) return false;
      return a.data.every((value, index) => Math.abs(value - b.data[index]) <= noise);
    },
    { images: [first.toString("base64"), second.toString("base64")], noise: RENDER_NOISE },
  );
}

/**
 * Czeka, aż element przestanie się zmieniać (dwa kolejne zrzuty takie same) — mapa kończy `fitBounds` bez haka w kodzie
 * produkcyjnym. Używane przed zrzutem wizualnym. Nie wymaga identycznych bajtów: SwiftShader potrafi bez końca
 * przełączać kilkadziesiąt pikseli o 1/255 między zrzutami nieruchomej mapy (tablet 768×1024, wolna maszyna CI).
 */
export async function waitForStableRender(page: Page, selector: string): Promise<void> {
  const locator = page.locator(selector);
  let previous: Buffer | null = null;
  await expect
    .poll(
      async () => {
        const current = await locator.screenshot({ animations: "disabled", caret: "hide" });
        const same = previous !== null && (await sameRender(page, previous, current));
        previous = current;
        return same;
      },
      { intervals: [300, 300, 500, 500], timeout: 20_000 },
    )
    .toBe(true);
}

/**
 * Rozwija zwijaną sekcję panelu wyniku (AU-301: geometria, macierz jakości, źródła i ostrzeżenia są domyślnie zwinięte)
 * i zwraca jej przycisk; sekcja już rozwinięta zostaje bez zmian.
 */
export async function openSection(card: Locator, name: string | RegExp): Promise<Locator> {
  const toggle = card.getByRole("button", { name });
  if ((await toggle.getAttribute("aria-expanded")) !== "true") await toggle.click();
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  return toggle;
}

/** Otwiera aplikację i czeka na mapę (kontener MapLibre z płótnem). */
export async function openApp(page: Page): Promise<void> {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Uwarunkowania działki" })).toBeVisible();
  await expect(page.locator(".map-canvas canvas.maplibregl-canvas")).toBeVisible();
}

/**
 * Układ mobilny (AU-307): panel wyszukiwania jest schowany za paskiem „Znajdź działkę”. Otwiera go, jeśli pasek istnieje
 * (poniżej 768 px) i jest zwinięty; na pulpicie nic nie robi.
 */
export async function openSearch(page: Page): Promise<void> {
  const toggle = page.getByRole("button", { name: "Znajdź działkę", exact: true });
  if ((await toggle.count()) > 0 && (await toggle.getAttribute("aria-expanded")) === "false") await toggle.click();
}

/** Wpisuje identyfikator w zakładce „Identyfikator działki” i uruchamia analizę; zwraca po pojawieniu się wyniku. */
export async function analyzeParcelId(page: Page, parcelId: string): Promise<void> {
  await openSearch(page);
  await page.getByRole("tab", { name: "Identyfikator działki" }).click();
  await page.getByLabel("Identyfikator działki", { exact: true }).fill(parcelId);
  await page.getByRole("button", { name: "Analizuj działkę" }).click();
}
