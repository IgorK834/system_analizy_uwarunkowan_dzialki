// Scenariusz 4: błąd 404 (działka nie istnieje) i 5xx (ULDK niedostępny) z komunikatem i kodem zgłoszenia (request_id).
// Analiza idzie przez zadanie (#338): `POST /analyze` odpowiada 202, a błąd analizy jest w odczycie zadania (`error.http_status`).
import type { Page } from "@playwright/test";

import { analyzeParcelId, expect, openApp, test } from "./support/fixtures";
import { PARCELS } from "./support/control";

type FailedJob = { status: string; error: { error: string; request_id: string | null; http_status: number } };

function waitForAccepted(page: Page) {
  return page.waitForResponse((r) => r.url().endsWith("/analyze") && r.request().method() === "POST");
}

function waitForFailedJob(page: Page) {
  return page.waitForResponse(async (r) => {
    if (r.request().method() !== "GET" || !/\/analyze\/jobs\/[0-9a-f-]{36}$/.test(new URL(r.url()).pathname)) return false;
    return r.status() === 200 && ((await r.json()) as { status: string }).status === "failed";
  });
}

test("działka nieistniejąca: 404 z komunikatem po polsku, bez wyniku i bez surowego błędu", async ({ page }) => {
  await openApp(page);
  const accepted = waitForAccepted(page);
  const failed = waitForFailedJob(page);
  await analyzeParcelId(page, PARCELS.missing);
  expect((await accepted).status()).toBe(202);
  const job = (await (await failed).json()) as FailedJob;
  expect(job.error.http_status).toBe(404);

  const alert = page.getByRole("alert").filter({ hasText: "Analiza nie powiodła się" });
  await expect(alert).toBeVisible();
  await expect(alert).toContainText("Nie znaleziono działki lub adresu.");
  await expect(page.locator("section.result-card")).toHaveCount(0);
  await expect(alert).not.toContainText(/traceback|Internal Server Error|undefined/i);
});

test("awaria ULDK (HTTP 503): komunikat z kodem zgłoszenia równym X-Request-ID odpowiedzi", async ({ page }) => {
  await openApp(page);
  const accepted = waitForAccepted(page);
  const failed = waitForFailedJob(page);
  await analyzeParcelId(page, PARCELS.upstreamDown);
  const reply = await accepted;
  expect(reply.status()).toBe(202);
  // Kod zgłoszenia to X-Request-ID żądania, które utworzyło zadanie; błąd zadania niesie ten sam identyfikator.
  const requestId = reply.headers()["x-request-id"];
  expect(requestId).toMatch(/^[0-9a-f-]{36}$/);
  const job = (await (await failed).json()) as FailedJob;
  expect(job.error.http_status).toBe(503);
  expect(job.error.error).toBe("UPSTREAM_UNAVAILABLE");
  expect(job.error.request_id).toBe(requestId);

  const alert = page.getByRole("alert").filter({ hasText: "Analiza nie powiodła się" });
  await expect(alert).toContainText("Usługa analizy jest chwilowo niedostępna.");
  await expect(alert).toContainText(`Kod zgłoszenia: ${requestId}.`);
  await expect(page.locator("section.result-card")).toHaveCount(0);

  // Zamknięcie błędu przywraca formularz bez śladu poprzedniej próby.
  await alert.getByRole("button", { name: "Zamknij" }).click();
  await expect(alert).toHaveCount(0);
});
