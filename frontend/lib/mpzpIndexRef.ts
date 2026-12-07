import type { MpzpIndexRef, MpzpIndexReviewStatus } from "@/lib/types";

/**
 * Oznaczenie pochodzenia wartości z indeksu offline aktów (MP-06, ADR-037). Publikacja według decyzji
 * właściciela (pkt 10): `auto`/`auto_agreed` jako „odczyt automatyczny”, `needs_review` jako „wymaga
 * przeglądu”, `reviewed` jako „sprawdzone”. Etykieta z API (`review_label`) ma pierwszeństwo, a brak —
 * stała z tabeli. Znaczenie niesie tekst, nie sam kolor.
 */
export const REVIEW_LABELS: Record<MpzpIndexReviewStatus, string> = {
  auto: "odczyt automatyczny",
  auto_agreed: "odczyt automatyczny",
  needs_review: "wymaga przeglądu",
  reviewed: "sprawdzone",
};

export const REVIEW_EXPLANATIONS: Record<MpzpIndexReviewStatus, string> = {
  auto: "Wartość odczytał program z dokumentu i nikt jej jeszcze nie przejrzał.",
  auto_agreed: "Wartość odczytano automatycznie dwiema niezależnymi metodami i wyniki są zgodne; człowiek jej nie przeglądał.",
  needs_review: "Dwa odczyty automatyczne różnią się albo wartość jest sporna — czeka na przegląd; nie traktuj jej jako pewnej.",
  reviewed: "Wartość potwierdził (albo poprawił) człowiek.",
};

export function reviewLabel(ref: MpzpIndexRef): string {
  return ref.review_label?.trim() || REVIEW_LABELS[ref.review_status] || "odczyt automatyczny";
}

export function reviewExplanation(ref: MpzpIndexRef): string {
  return REVIEW_EXPLANATIONS[ref.review_status] ?? REVIEW_EXPLANATIONS.auto;
}

export function needsIndexReview(ref: MpzpIndexRef | null | undefined): boolean {
  return ref?.review_status === "needs_review";
}

/** Data odczytu dokumentu do indeksu w zapisie polskim (data, bez godziny); nieczytelna data — „nieznana”. */
export function readAtText(readAt: string): string {
  const date = new Date(readAt);
  if (Number.isNaN(date.getTime())) return "nieznana";
  return date.toLocaleDateString("pl-PL", { timeZone: "UTC" });
}

/** Stan weryfikacji wersji aktu (MP-06, przyrost 2): „niezweryfikowana od DD.MM.RRRR” albo `null`, gdy wersja zweryfikowana. */
export function verificationText(indexRef: MpzpIndexRef): string | null {
  if (indexRef.unverified_since) return `niezweryfikowana od ${readAtText(indexRef.unverified_since)}`;
  return indexRef.verification_label ?? null;
}
