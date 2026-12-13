// Scenariusz 7: wynik częściowy — źródło ISOK niedostępne (HTTP 503). Sekcja ryzyka powodziowego nie może twierdzić
// „brak ograniczeń”; pozostałe sekcje dalej pokazują dane.
import { analyzeParcelId, expect, openApp, test } from "./support/fixtures";
import { controlApi, PARCELS } from "./support/control";

test("źródło niedostępne: powódź oznaczona jako brak danych, nie jako brak ograniczenia", async ({ page }) => {
  await controlApi.setFault("isok", "http_5xx");
  await openApp(page);
  await analyzeParcelId(page, PARCELS.krakow);

  const card = page.locator("section.result-card");
  await expect(card).toBeVisible();
  const risks = card.getByRole("region", { name: "Ryzyka środowiskowe i przestrzenne" });
  const flood = risks.getByRole("article").filter({ hasText: "Zagrożenie powodziowe" });
  await expect(flood).toContainText("Dane niedostępne");
  await expect(flood).toContainText("Brak wyniku nie oznacza braku ograniczeń.");
  await expect(flood).not.toContainText(/Nie wykryto obiektów|brak zagrożenia|brak ograniczeń\.$/);
  // Przyroda (GDOŚ) odpowiedziała poprawnie: pusty wynik to „nie wykryto”, a nie „niedostępne”.
  const nature = risks.getByRole("article").filter({ hasText: "Przyroda i obiekty środowiskowe" });
  await expect(nature).not.toContainText("Dane niedostępne");

  // Pozostałe źródła nie zostały dotknięte awarią.
  await expect(card.getByRole("list", { name: "Wszystkie strefy MPZP działki" }).getByText("KP.1", { exact: true })).toBeVisible();
  await expect(card.getByTestId("completeness-headline")).toContainText("brak:");
  await expect(card.getByTestId("completeness-headline")).toContainText(/OUZ|POG|teren/);

  // Karta podsumowania (AU-301): niedostępny ISOK to „czego nie wiemy” z powodem, a nie uspokajające zdanie w „co wiemy”.
  const summary = card.getByTestId("result-summary");
  await expect(summary.getByTestId("summary-unknown")).toContainText("Zagrożenie powodziowe");
  await expect(summary.getByTestId("summary-unknown")).toContainText("brak wyniku nie oznacza braku ograniczeń");
  await expect(summary.getByTestId("summary-known")).not.toContainText("Zagrożenie powodziowe");
  await expect(summary.getByTestId("summary-known")).toContainText("KP.1");
});
