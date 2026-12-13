// Scenariusz 10 (AU-301): karta podsumowania wyniku i zwijane sekcje danych technicznych — układ domyślny i klawiatura.
import { analyzeParcelId, expect, openApp, test } from "./support/fixtures";
import { PARCELS } from "./support/control";

test("karta podsumowania jest rozwinięta, dane techniczne zwinięte, a sekcje otwierają się klawiaturą", async ({ page }) => {
  await openApp(page);
  await analyzeParcelId(page, PARCELS.krakow);

  const card = page.locator("section.result-card");
  await expect(card).toBeVisible();

  // Podsumowanie: strefa planistyczna i powódź są w pierwszym ekranie wyniku bez żadnego kliknięcia.
  const summaryToggle = card.getByRole("button", { name: /^Podsumowanie/ });
  await expect(summaryToggle).toHaveAttribute("aria-expanded", "true");
  const known = card.getByTestId("summary-known");
  await expect(known).toBeVisible();
  await expect(known).toContainText("KP.1");
  await expect(known).toContainText("Zagrożenie powodziowe");

  // Dwa przyciski pobierania w jednej grupie; długie opisy plików są schowane.
  const downloads = card.getByRole("group", { name: "Pobieranie wyniku" });
  await expect(downloads.getByRole("button", { name: "Pobierz raport PDF" })).toBeVisible();
  await expect(downloads.getByRole("button", { name: "Pobierz pakiet audytowy (ZIP)" })).toBeVisible();
  await expect(card.getByTestId("report-scope-note")).toBeHidden();

  // Dane techniczne są domyślnie zwinięte i niewidoczne.
  for (const name of [/^Geometria/, /^Kompletność i świeżość danych/, /^Źródła/, /^Ostrzeżenia/]) {
    await expect(card.getByRole("button", { name })).toHaveAttribute("aria-expanded", "false");
  }
  await expect(card.getByRole("region", { name: "Źródła danych" })).toBeHidden();

  // Klawiatura: fokus na przycisku sekcji, Enter rozwija, spacja zwija; treść jest wtedy osiągalna dla czytnika ekranu.
  const sources = card.getByRole("button", { name: /^Źródła/ });
  await sources.focus();
  await expect(sources).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(sources).toHaveAttribute("aria-expanded", "true");
  await expect(card.getByRole("region", { name: "Źródła danych" })).toBeVisible();
  await page.keyboard.press("Space");
  await expect(sources).toHaveAttribute("aria-expanded", "false");
  await expect(card.getByRole("region", { name: "Źródła danych" })).toBeHidden();
});
