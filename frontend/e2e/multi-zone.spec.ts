// Scenariusz 6: działka przecinana przez dwie strefy lokalnego wektora MPZP — udziały, strefa dominująca i zgodność z bazą.
import { analyzeParcelId, expect, openApp, openSection, test } from "./support/fixtures";
import { controlApi, PARCELS } from "./support/control";

test("wielostrefowość: dwie strefy z udziałami sumującymi się do 100% i jedną dominującą", async ({ page }) => {
  await openApp(page);
  await analyzeParcelId(page, PARCELS.warszawaMultiZone);

  const card = page.locator("section.result-card");
  const zones = card.getByRole("list", { name: "Wszystkie strefy MPZP działki" });
  await expect(zones.locator(":scope > li")).toHaveCount(2);

  const items = zones.locator(":scope > li");
  const texts = await items.allInnerTexts();
  const shares = texts.map((text) => {
    const symbol = /^(1MN|2U)/m.exec(text)![1];
    const pct = Number(/Udział w powierzchni działki: ([\d,.]+)%/.exec(text)![1].replace(",", "."));
    return { symbol, pct, dominant: /największy udział/i.test(text) };
  });
  expect(shares.map((s) => s.symbol).sort()).toEqual(["1MN", "2U"]);
  expect(shares.reduce((sum, s) => sum + s.pct, 0)).toBeCloseTo(100, 0);
  expect(shares.filter((s) => s.dominant)).toHaveLength(1);
  const dominant = shares.find((s) => s.dominant)!;
  expect(dominant.pct).toBe(Math.max(...shares.map((s) => s.pct)));
  expect(dominant.symbol).toBe("2U");
  await expect(items.first()).toContainText("Sposób przypisania");

  // Ostrzeżenie o wielostrefowości wymaga weryfikacji i nie jest ukryte.
  await openSection(card, /Ostrzeżenia/);
  await expect(card.getByRole("region", { name: "Ostrzeżenia" })).toContainText(/strefy|stref/);

  await openSection(card, /Geometria/);
  const analysisId = Number(await card.getByText("ID analizy").locator("xpath=following-sibling::dd").innerText());
  const stored = await controlApi.dbAnalysis(analysisId);
  expect([...stored.zone_symbols].sort()).toEqual(["1MN", "2U"]);
});
