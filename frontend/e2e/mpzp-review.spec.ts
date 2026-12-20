// #377: kolejka przeglądu wartości MPZP — lista → szczegół z obrazem dowodu → decyzja z uzasadnieniem, na prawdziwym stosie.
// Kolejka jest zasiana (`seed_mpzp_review` w backend/tests/e2e_server.py): akt ze skanu z trzema wartościami `needs_review`;
// obraz dowodu to wycinek zamrożonego PDF-a renderowany przez prawdziwy endpoint `evidence.png`.
import { controlApi, REVIEW_KEY } from "./support/control";
import { expect, test } from "./support/fixtures";

test.beforeEach(async () => {
  await controlApi.seedMpzpReview();
});

test("recenzent przechodzi pętlę: lista, szczegół z obrazem dowodu, decyzja zapisana w dzienniku", async ({ page }) => {
  await page.goto("/operations/mpzp-review");
  await page.getByLabel("Klucz administracyjny").fill(REVIEW_KEY);
  await page.getByLabel("Prefiks TERYT").fill("1261011");
  await page.getByLabel("Sortowanie").selectOption("page_quality");
  await page.getByRole("button", { name: "Wczytaj kolejkę" }).click();

  const rows = page.getByTestId("review-queue").locator("tbody tr");
  await expect(rows).toHaveCount(3);
  // Najsłabsza strona skanu jest pierwsza; ruch aktu pochodzi z kolejki indeksowania (5 zgłoszeń).
  await expect(rows.first()).toContainText("max_building_height");
  await expect(rows.first()).toContainText("nieczytelna");
  await expect(rows.first()).toContainText("wymaga przeglądu (skan)");
  await expect(rows.first()).toContainText("wysokość zabudowy nie większa niż 12 m");
  await expect(rows.first().locator("td").nth(6)).toHaveText("5");
  await expect(rows.last()).toContainText("dobra");

  await rows.first().getByRole("button", { name: /Przejrzyj/ }).click();
  const detail = page.getByTestId("review-detail");
  await expect(detail.getByTestId("detail-quote")).toContainText("12 m");
  const image = detail.getByRole("img");
  await expect(image).toBeVisible();
  await expect.poll(() => image.evaluate((node) => (node as HTMLImageElement).complete && (node as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
  expect(await image.getAttribute("src")).toMatch(/^blob:/);
  expect(page.url()).not.toContain(REVIEW_KEY);

  const submit = detail.getByRole("button", { name: "Zapisz decyzję" });
  await expect(submit).toBeDisabled();
  await detail.getByLabel("Uzasadnienie (obowiązkowe)").fill("Wartość zgodna z cytatem na obrazie.");
  await submit.click();

  await expect(page.getByRole("status").filter({ hasText: "Zapisano decyzję „Zatwierdź”" })).toBeVisible();
  await expect(rows).toHaveCount(2);
  await expect(page.getByTestId("review-detail")).toHaveCount(0);

  const events = await controlApi.mpzpReviewEvents();
  expect(events).toHaveLength(1);
  expect(events[0]).toMatchObject({
    actor: "e2e-reviewer",
    action: "approve",
    from_status: "needs_review",
    to_status: "reviewed",
    reason: "Wartość zgodna z cytatem na obrazie.",
    parameter_name: "max_building_height",
  });
});

test("zły klucz: komunikat o braku dostępu, a nie pusta kolejka", async ({ page }) => {
  await page.goto("/operations/mpzp-review");
  await page.getByLabel("Klucz administracyjny").fill("zly-klucz");
  await page.getByRole("button", { name: "Wczytaj kolejkę" }).click();
  await expect(page.getByTestId("queue-error")).toContainText("Brak dostępu");
  await expect(page.getByTestId("review-empty")).toHaveCount(0);
  await expect(page.getByTestId("review-queue")).toHaveCount(0);
});
