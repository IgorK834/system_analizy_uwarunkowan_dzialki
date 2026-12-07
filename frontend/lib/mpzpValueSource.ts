/**
 * Oznaczenia źródła wartości MPZP z flag normalizacji parsera (MP-08, MP-12, MP-18). Flaga to krótki, stały kod z backendu;
 * etykieta mówi użytkownikowi, skąd jest wartość i dlaczego wymaga weryfikacji. Nieznane flagi są pomijane.
 */
export const VALUE_SOURCE_FLAG_LABELS: Record<string, string> = {
  table_cell: "z tabeli parametrów",
  from_amendment: "nowe brzmienie z uchwały zmieniającej",
  amended_zone: "strefa zmieniona uchwałą zmieniającą",
  amendment_scope_unresolved: "nie ustalono zakresu zmian planu",
  amendment_text_unavailable: "nie pobrano tekstu uchwały zmieniającej",
  ocr_page_weak: "słaba jakość skanu strony",
  ocr_page_unreadable: "strona skanu prawie nieczytelna",
};

export function valueSourceLabels(flags: readonly string[] | null | undefined): string[] {
  if (!flags) return [];
  const labels = flags.map((flag) => VALUE_SOURCE_FLAG_LABELS[flag]).filter((label): label is string => Boolean(label));
  return Array.from(new Set(labels));
}
