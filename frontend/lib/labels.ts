/**
 * Wspólny słownik etykiet (AU-302).
 *
 * `shared/labels.pl.json` jest jedynym źródłem etykiet kodów (typ ryzyka, forma ochrony, klasa nachylenia, profil
 * `KPT-MPZP-*`, źródło danych, kod przyczyny, nazwa parametru) i stałych terminów interfejsu („GDOŚ”, „Wydanie”,
 * „Stan na”). Backend czyta ten sam plik (`app/shared/labels.py`), więc interfejs, raport PDF i eksporty używają
 * jednej wersji. Plik jest importowany tak samo jak `shared/pog-presentation.json` (obraz Docker kopiuje go do
 * `/workspace/shared`; Turbopack ma korzeń w katalogu repozytorium — patrz `next.config.ts`).
 *
 * Wartości kontraktu API pozostają kodami — etykiety służą wyłącznie prezentacji. Nieznany kod nigdy nie jest
 * pokazywany dosłownie: `label` zwraca czytelną etykietę zastępczą kategorii. Tekst już czytelny (ze spacją albo
 * znakami spoza ASCII) przechodzi bez zmian.
 */
import rawLabels from "../../shared/labels.pl.json";

type LabelsFile = {
  schema: string;
  version: string;
  terms: Record<string, string>;
  fallbacks: Record<string, string>;
  categories: Record<string, Record<string, string>>;
};

const LABELS = rawLabels as LabelsFile;

/** Ciąg wygląda jak kod techniczny (bez spacji, same znaki ASCII): kody nie są pokazywane użytkownikowi. */
const CODE_LIKE = /^[A-Za-z0-9_.:/=+-]+$/;

export const LABELS_VERSION = LABELS.version;

export function labelCategories(): string[] {
  return Object.keys(LABELS.categories);
}

/** Kopia mapy kategorii (kod → etykieta); pusta dla nieznanej kategorii. */
export function labelCategory(category: string): Record<string, string> {
  return { ...(LABELS.categories[category] ?? {}) };
}

export function hasLabel(category: string, code: string | null | undefined): boolean {
  return code != null && Object.prototype.hasOwnProperty.call(LABELS.categories[category] ?? {}, code);
}

export function fallbackLabel(category: string): string {
  return LABELS.fallbacks[category] ?? LABELS.fallbacks.default;
}

/** Etykieta kodu; nieznany kod daje etykietę zastępczą kategorii, nigdy surowy kod. */
export function label(category: string, code: string | null | undefined): string {
  if (code == null || String(code).trim() === "") return fallbackLabel(category);
  const value = String(code);
  if (hasLabel(category, value)) return LABELS.categories[category][value];
  return CODE_LIKE.test(value) ? fallbackLabel(category) : value;
}

/** Stały termin interfejsu (np. `gdos`, `release`, `as_of`). */
export function term(key: string): string {
  const value = LABELS.terms[key];
  if (value === undefined) throw new Error(`Brak terminu w słowniku etykiet: ${key}`);
  return value;
}

/** Wielka litera na początku — tytuł pozycji listy zbudowany z etykiety (słownik trzyma formy zdaniowe). */
export function capitalizeFirst(text: string): string {
  return text.charAt(0).toLocaleUpperCase("pl-PL") + text.slice(1);
}

/**
 * Czytelna postać odnośnika dowodu (`data_release:12;sha256:…`): bez nazw pól bazy w treści interfejsu.
 * Odpowiada `_evidence_reference` w `backend/app/services/report.py`.
 */
export function evidenceReference(reference: string | null | undefined): string {
  if (!reference) return "";
  return reference
    .split(";")
    .map((part) => {
      const [key, ...rest] = part.split(":");
      const value = rest.join(":");
      if (key === "data_release" && value) return `${term("release")} #${value}`;
      if (key === "sha256" && value) return `SHA-256: ${value}`;
      return part;
    })
    .join("; ");
}

const MACHINE_PREFIX = /^[a-z]+(?:_[a-z]+)+:\s*/;

/** Ostrzeżenie bez maszynowego prefiksu (`boundary_touch: …`): treść zostaje, nazwa reguły znika. Odpowiada `plain_warning` w backendzie. */
export function plainWarning(text: string): string {
  const stripped = text.replace(MACHINE_PREFIX, "");
  return stripped === text ? text : capitalizeFirst(stripped);
}
