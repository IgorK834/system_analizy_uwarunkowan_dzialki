// Analiza asynchroniczna (#338): POST /analyze zwraca 202, interfejs pokazuje postęp per sekcja i pozwala anulować zadanie.
import type { Request, Route } from "@playwright/test";

import { analyzeParcelId, expect, openApp, test } from "./support/fixtures";
import { PARCELS } from "./support/control";

const SECTIONS = [
  { key: "parcel", label: "Działka i geometria", status: "done" },
  { key: "environment", label: "Uzbrojenie, ryzyka i rzeźba terenu", status: "running" },
  { key: "local_context", label: "Kontekst lokalny", status: "pending" },
  { key: "mpzp", label: "Miejscowy plan (MPZP)", status: "pending" },
  { key: "pog", label: "Plan ogólny gminy (POG)", status: "pending" },
  { key: "finalize", label: "Ocena jakości i zapis", status: "pending" },
].map((section) => ({ ...section, started_at: null, finished_at: null }));

function runningJob(jobId: string) {
  return {
    job_id: jobId,
    status: "running",
    sections: SECTIONS,
    partial_results: { parcel: { parcel: { parcel_identifier: PARCELS.krakow, metrics: { area_sqm: 1234 } } } },
    version: 3,
    analysis_id: null,
    result: null,
    error: null,
    cancel_requested: false,
    attempts: 1,
    created_at: "2026-12-08T09:00:00Z",
    started_at: "2026-12-08T09:00:01Z",
    first_section_at: "2026-12-08T09:00:02Z",
    finished_at: null,
  };
}

test("POST /analyze odpowiada 202 z zadaniem, a wynik wraca przez odpytywanie", async ({ page }) => {
  const statuses: number[] = [];
  page.on("response", (response) => {
    if (response.request().method() === "POST" && new URL(response.url()).pathname === "/analyze") {
      statuses.push(response.status());
    }
  });
  await openApp(page);
  await analyzeParcelId(page, PARCELS.krakow);

  await expect(page.locator("section.result-card").getByRole("heading", { level: 2, name: PARCELS.krakow })).toBeVisible();
  expect(statuses).toEqual([202]);
});

test("pokazuje postęp per sekcja i anuluje zadanie przyciskiem Anuluj", async ({ page }) => {
  const cancelled: string[] = [];
  // Odczyty zadania zastępuje stan „w toku”; anulowanie (DELETE) trafia do prawdziwego backendu.
  await page.route("**/analyze/jobs/*", async (route: Route) => {
    const request: Request = route.request();
    if (request.method() === "GET") {
      const jobId = new URL(request.url()).pathname.split("/").pop() ?? "";
      await route.fulfill({ json: runningJob(jobId), headers: { ETag: 'W/"3"', "Cache-Control": "no-store" } });
      return;
    }
    cancelled.push(request.method());
    await route.continue();
  });
  await openApp(page);
  await analyzeParcelId(page, PARCELS.krakow);

  const progress = page.getByTestId("analysis-progress");
  await expect(progress).toContainText("Trwa analiza działki…");
  await expect(progress.getByRole("list", { name: "Postęp analizy" }).getByRole("listitem")).toHaveCount(6);
  await expect(progress.locator('[data-status="done"]')).toContainText("Działka i geometria");
  await expect(progress.locator('[data-status="running"]')).toContainText("Uzbrojenie");
  await expect(progress).toContainText(`Działka ${PARCELS.krakow}`);

  await progress.getByRole("button", { name: "Anuluj" }).click();

  await expect(progress).toBeHidden();
  await expect.poll(() => cancelled).toContain("DELETE");
});
