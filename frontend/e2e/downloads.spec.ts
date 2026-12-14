// Scenariusz 8: pobranie raportu PDF i pakietu audytowego ZIP — sumy SHA-256, manifest i zgodność treści z panelem i bazą.
import { readFileSync } from "node:fs";

import { analyzeParcelId, expect, openApp, openSection, test } from "./support/fixtures";
import { controlApi, PARCELS } from "./support/control";
import { readZip, sha256Hex } from "./support/zip";

test("raport PDF i pakiet audytowy: treść zgodna z panelem i bazą, suma SHA-256 zgodna z nagłówkiem i manifestem", async ({ page }) => {
  await openApp(page);
  await analyzeParcelId(page, PARCELS.krakow);
  const card = page.locator("section.result-card");
  await expect(card).toBeVisible();

  await openSection(card, /Geometria/);
  const analysisId = Number(await card.getByText("ID analizy").locator("xpath=following-sibling::dd").innerText());
  const stored = await controlApi.dbAnalysis(analysisId);
  const panelArea = await card.getByText("Powierzchnia", { exact: true }).locator("xpath=following-sibling::dd").innerText();

  // --- PDF -----------------------------------------------------------------------------------------------------
  const pdfDownload = page.waitForEvent("download");
  await card.getByRole("button", { name: "Pobierz raport PDF" }).click();
  const pdfFile = await pdfDownload;
  expect(pdfFile.suggestedFilename()).toBe(`raport_analizy_${analysisId}.pdf`);
  const pdf = readFileSync((await pdfFile.path())!);
  expect(pdf.subarray(0, 5).toString("latin1")).toBe("%PDF-");
  expect(sha256Hex(pdf)).toMatch(/^[0-9a-f]{64}$/);

  const { pages, text } = await controlApi.pdfText(pdf);
  expect(pages).toBeGreaterThan(3);
  // Dane widoczne w panelu i zapisane w bazie są w PDF.
  expect(text).toContain(stored.parcel_identifier);
  expect(text).toContain(stored.zone_symbols[0]);
  // Powierzchnia: panel podaje do 3 miejsc po przecinku, raport zaokrągla do 2 — ta sama wartość z bazy.
  const panelValue = Number(panelArea.replace(/[^\d,]/g, "").replace(",", "."));
  expect(panelValue).toBeCloseTo(stored.area_sqm!, 2);
  const pdfArea = (Math.round(stored.area_sqm! * 100) / 100).toLocaleString("pl-PL", { minimumFractionDigits: 2 });
  expect(text.replace(/\s/g, "")).toContain(`${pdfArea.replace(/\s/g, "")}m²`);
  expect(text).toMatch(/ULDK/);
  expect(text).toMatch(/KIMPZP/);
  // Sekcje niesprawdzone nie są w raporcie przedstawione jako „brak ograniczeń”.
  expect(text).not.toMatch(/brak ograniczeń dla działki|działka bez ograniczeń/i);

  // --- Załącznik techniczny (#334): drugi PDF z tego samego snapshotu ----------------------------------------------
  const annexDownload = page.waitForEvent("download");
  await card.getByRole("button", { name: "Pobierz załącznik techniczny (PDF)" }).click();
  const annexFile = await annexDownload;
  expect(annexFile.suggestedFilename()).toBe(`zalacznik_techniczny_${analysisId}.pdf`);
  const annex = readFileSync((await annexFile.path())!);
  expect(annex.subarray(0, 5).toString("latin1")).toBe("%PDF-");
  const annexText = (await controlApi.pdfText(annex)).text;
  expect(annexText).toContain("Załącznik techniczny");
  expect(annexText).toContain("Załącznik A. Mapowanie pól API");
  expect(text).not.toContain("Załącznik A. Mapowanie pól API");

  // --- ZIP -----------------------------------------------------------------------------------------------------
  const zipResponse = page.waitForResponse((r) => r.url().endsWith(`/report/${analysisId}/audit.zip`));
  const zipDownload = page.waitForEvent("download");
  await card.getByRole("button", { name: "Pobierz pakiet audytowy (ZIP)" }).click();
  const zipFile = await zipDownload;
  const headerSha = (await zipResponse).headers()["x-audit-package-sha256"];
  expect(headerSha).toMatch(/^[0-9a-f]{64}$/);
  const zip = readFileSync((await zipFile.path())!);
  expect(zipFile.suggestedFilename()).toBe(`analiza_${analysisId}_pakiet_audytowy.zip`);
  // Suma z nagłówka = suma pobranych bajtów = suma pokazana w panelu.
  expect(sha256Hex(zip)).toBe(headerSha);
  await expect(card.getByTestId("audit-package-hash")).toContainText(headerSha);

  const entries = new Map(readZip(zip).map((entry) => [entry.name, entry.data]));
  const manifest = JSON.parse(entries.get("manifest.json")!.toString("utf8")) as {
    analysis_id: number;
    files: Array<{ name: string; sha256: string; bytes: number }>;
  };
  expect(manifest.analysis_id).toBe(analysisId);
  expect(manifest.files.length).toBeGreaterThan(5);
  for (const file of manifest.files) {
    const data = entries.get(file.name);
    expect(data, `plik ${file.name} z manifestu jest w archiwum`).toBeDefined();
    expect(sha256Hex(data!), `SHA-256 pliku ${file.name}`).toBe(file.sha256);
    expect(data!.length).toBe(file.bytes);
  }

  // Treść pakietu = zapis w bazie.
  const packaged = JSON.parse(entries.get("analysis.json")!.toString("utf8")) as {
    analysis: { analysis_id: number; parcel_identifier: string };
    result: { mpzp_zones: Array<{ zone_symbol: string }> };
  };
  expect(packaged.analysis.analysis_id).toBe(analysisId);
  expect(packaged.analysis.parcel_identifier).toBe(stored.parcel_identifier);
  expect(packaged.result.mpzp_zones.map((zone) => zone.zone_symbol)).toEqual(stored.zone_symbols);
});
