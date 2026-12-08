// Scenariusz 4: błąd 404 (działka nie istnieje) i 5xx (ULDK niedostępny) z komunikatem i kodem zgłoszenia (request_id).
import { analyzeParcelId, expect, openApp, test } from "./support/fixtures";
import { PARCELS } from "./support/control";

test("działka nieistniejąca: 404 z komunikatem po polsku, bez wyniku i bez surowego błędu", async ({ page }) => {
  await openApp(page);
  const response = page.waitForResponse((r) => r.url().endsWith("/analyze") && r.request().method() === "POST");
  await analyzeParcelId(page, PARCELS.missing);
  expect((await response).status()).toBe(404);

  const alert = page.getByRole("alert").filter({ hasText: "Analiza nie powiodła się" });
  await expect(alert).toBeVisible();
  await expect(alert).toContainText("Nie znaleziono działki lub adresu.");
  await expect(page.locator("section.result-card")).toHaveCount(0);
  await expect(alert).not.toContainText(/traceback|Internal Server Error|undefined/i);
});

test("awaria ULDK (HTTP 503): komunikat z kodem zgłoszenia równym X-Request-ID odpowiedzi", async ({ page }) => {
  await openApp(page);
  const response = page.waitForResponse((r) => r.url().endsWith("/analyze") && r.request().method() === "POST");
  await analyzeParcelId(page, PARCELS.upstreamDown);
  const reply = await response;
  expect(reply.status()).toBe(503);
  const requestId = reply.headers()["x-request-id"];
  expect(requestId).toMatch(/^[0-9a-f-]{36}$/);
  const body = (await reply.json()) as { error?: string; request_id?: string };
  expect(body.error).toBe("UPSTREAM_UNAVAILABLE");
  expect(body.request_id).toBe(requestId);

  const alert = page.getByRole("alert").filter({ hasText: "Analiza nie powiodła się" });
  await expect(alert).toContainText("Usługa analizy jest chwilowo niedostępna.");
  await expect(alert).toContainText(`Kod zgłoszenia: ${requestId}.`);
  await expect(page.locator("section.result-card")).toHaveCount(0);

  // Zamknięcie błędu przywraca formularz bez śladu poprzedniej próby.
  await alert.getByRole("button", { name: "Zamknij" }).click();
  await expect(alert).toHaveCount(0);
});
