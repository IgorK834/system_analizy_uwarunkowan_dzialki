// Scenariusz 1: wyszukanie → analiza → mapa → panel wyniku dla działki podanej identyfikatorem.
import { analyzeParcelId, collectAnalyzeBodies, expect, openApp, openSection, test } from "./support/fixtures";
import { controlApi, PARCELS } from "./support/control";

test("analiza po identyfikatorze działki pokazuje strefę, status MPZP i źródła zgodne z bazą", async ({ page }) => {
  const bodies = collectAnalyzeBodies(page);
  await openApp(page);
  await analyzeParcelId(page, PARCELS.krakow);

  const card = page.locator("section.result-card");
  await expect(card.getByRole("heading", { level: 2, name: PARCELS.krakow })).toBeVisible();
  expect(bodies).toEqual([{ method: "parcel_id", parcel_identifier: PARCELS.krakow }]);

  // Strefa z dokumentu uchwały (KIMPZP wskazał akt XII/131/11 z symbolem KP.1).
  const zones = card.getByRole("list", { name: "Wszystkie strefy MPZP działki" });
  await expect(zones.locator(":scope > li")).toHaveCount(1);
  await expect(zones.getByText("KP.1", { exact: true })).toBeVisible();
  await expect(card.getByTestId("mpzp-status-label")).toContainText("Ustalono akt MPZP");

  // Źródła i stan sekcji: ULDK, KIMPZP, ISOK i NMT odpowiedziały, a sekcje bez danych nie udają kompletnych.
  await openSection(card, /^Źródła/);
  const sources = card.getByRole("region", { name: "Źródła danych" });
  await expect(sources).toContainText("ULDK");
  await expect(sources).toContainText("KIMPZP");
  await expect(card.getByTestId("completeness-headline")).toContainText("sekcji sprawdzono");

  // Dane w panelu = dane zapisane w PostGIS (odczyt wprost z bazy, nie z API).
  await openSection(card, /Geometria/);
  const analysisId = Number(await card.getByText("ID analizy").locator("xpath=following-sibling::dd").innerText());
  const stored = await controlApi.dbAnalysis(analysisId);
  expect(stored.parcel_identifier).toBe(PARCELS.krakow);
  expect(stored.zone_symbols).toEqual(["KP.1"]);
  expect(stored.status).toBe("partial");
  const areaText = await card.getByText("Powierzchnia", { exact: true }).locator("xpath=following-sibling::dd").innerText();
  expect(areaText).toBe(`${stored.area_sqm!.toLocaleString("pl-PL")} m²`);

  // Każde źródło zewnętrzne zostało zapytane z zamrożonego zbioru (żadne spoza katalogu).
  const calls = await controlApi.calls();
  expect(calls).toMatchObject({ uldk: 1, kimpzp: expect.any(Number), isok: 1, nmt_rest: 1, document: 1 });
});
