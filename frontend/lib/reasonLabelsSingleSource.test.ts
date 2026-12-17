/**
 * Task 24.13 (#386, decyzja D-13): kody kategorii `reason` mają jedno brzmienie ze wspólnego słownika
 * (`shared/labels.pl.json`), tak samo w interfejsie i w raporcie PDF. Żaden moduł `frontend/lib` (ani komponent)
 * nie może mieć własnej mapy kod → etykieta dla takiego kodu. Wyjątek wymaga jawnego klucza kontekstowego
 * w słowniku (`reason.<sekcja>.<kod>`) — obecnie żaden nie jest potrzebny.
 */
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { labelCategory } from "@/lib/labels";

const ROOT = path.resolve(__dirname, "..");
const SCANNED_DIRS = ["lib", "components", "hooks", "app"];

function sourceFiles(dir: string): string[] {
  const out: string[] = [];
  for (const entry of readdirSync(path.join(ROOT, dir), { withFileTypes: true })) {
    const relative = `${dir}/${entry.name}`;
    if (entry.isDirectory()) out.push(...sourceFiles(relative));
    else if (/\.(ts|tsx)$/.test(entry.name) && !/\.test\.(ts|tsx)$/.test(entry.name)) out.push(relative);
  }
  return out;
}

/** Wpisy obiektu `KOD: "tekst"` / `"KOD": "tekst"` / `KOD:\n  "tekst"` / szablon, bez komentarzy. */
function localReasonMapEntries(source: string, codes: ReadonlySet<string>): string[] {
  const withoutComments = source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:])\/\/.*$/gm, "$1");
  const found: string[] = [];
  const entry = /(?:^|[{,\n])\s*["']?([A-Za-z][A-Za-z0-9_]*)["']?\s*:\s*["'`]/g;
  for (const match of withoutComments.matchAll(entry)) {
    if (codes.has(match[1])) found.push(match[1]);
  }
  return found;
}

describe("brak lokalnych map powodów (kategoria reason)", () => {
  const codes = new Set(Object.keys(labelCategory("reason")));

  it("wykrywa własną mapę kod → etykieta (kontrola testu)", () => {
    const sample = `const X: Record<string, string> = {\n  SERVICE_TIMEOUT: "limit",\n  "UNEXPECTED_ERROR":\n    "błąd",\n};`;
    expect(localReasonMapEntries(sample, codes)).toEqual(["SERVICE_TIMEOUT", "UNEXPECTED_ERROR"]);
    expect(localReasonMapEntries('// SERVICE_TIMEOUT: "x"\nconst a = { other: "x" };', codes)).toEqual([]);
  });

  it("żaden moduł nie definiuje własnych etykiet dla kodów słownika", () => {
    const offenders: string[] = [];
    for (const dir of SCANNED_DIRS) {
      for (const file of sourceFiles(dir)) {
        const entries = localReasonMapEntries(readFileSync(path.join(ROOT, file), "utf-8"), codes);
        if (entries.length > 0) offenders.push(`${file}: ${[...new Set(entries)].join(", ")}`);
      }
    }
    expect(offenders, "Dodaj etykietę do shared/labels.pl.json (kategoria reason) zamiast lokalnej mapy").toEqual([]);
  });
});
