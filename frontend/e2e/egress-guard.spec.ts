// Dowód blokady egressu: nieoczekiwany zewnętrzny adres jest odrzucany po stronie przeglądarki i backendu, a próba jest
// zapisana jako naruszenie (fixture `egress` kończy każdy test porażką, gdy naruszenia nie zostały zadeklarowane).
import { controlApi } from "./support/control";
import { expect, openApp, test } from "./support/fixtures";

test("przeglądarka: żądanie do adresu spoza stosu jest blokowane i zapisywane jako naruszenie", async ({ page, egress }) => {
  await openApp(page);
  const outcome = await page.evaluate(async () => {
    try {
      await fetch("https://example.com/tracker.js", { mode: "no-cors" });
      return "dotarło";
    } catch {
      return "zablokowane";
    }
  });
  expect(outcome).toBe("zablokowane");
  expect(egress.blocked).toEqual(["GET https://example.com/tracker.js"]);
  // Zadeklarowanie naruszenia jest jedyną drogą, by test nie kończył się porażką.
  egress.expectBlocked(1);
});

test("backend: żądanie spoza zamrożonych odpowiedzi dostaje 599 i trafia na listę naruszeń", async ({ egress }) => {
  const probe = await controlApi.probe("https://api.example.org/niezamrozone?x=1");
  expect(probe.status).toBe(599);
  const violations = await controlApi.violations();
  expect(violations).toHaveLength(1);
  expect(violations[0]).toContain("https://api.example.org/niezamrozone");
  egress.expectBackendViolations(1);

  // Adres z katalogu źródeł, ale z niezamrożonym parametrem (identyfikator działki), też jest naruszeniem.
  const second = await controlApi.probe("https://uldk.gugik.gov.pl/?request=GetParcelById&id=999999_9.9999.9/9&result=id");
  expect(second.status).toBe(599);
  expect(await controlApi.violations()).toHaveLength(2);
  egress.expectBackendViolations(2);
});
