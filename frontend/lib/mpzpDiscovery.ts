import { verifiedHttpsHref } from "@/lib/safeLink";
import type {
  MpzpDiscoveryAct,
  MpzpDiscoveryAmendment,
  MpzpDiscoveryLinkField,
  MpzpDiscoverySection,
  MpzpDiscoveryStatus,
} from "@/lib/types";

/**
 * Etykiety i reguły prezentacji discovery MPZP z KIMPZP (AU-004).
 *
 * Statusy są rozłączne: „brak serwisu” i błąd usługi nigdy nie są pokazywane
 * jako „nie znaleziono planu”, a przy kilku aktach UI nie wskazuje żadnego.
 */
const STATUS_LABELS: Record<MpzpDiscoveryStatus, string> = {
  available: "KIMPZP wskazało akty planu",
  no_match: "Nie znaleziono planu w punktach działki",
  no_coverage: "Brak usługi gminnej w KIMPZP",
  unavailable: "Błąd usługi MPZP",
  unknown: "Nie ustalono",
};

const STATUS_NOTES: Record<MpzpDiscoveryStatus, string | null> = {
  available: null,
  no_match:
    "Usługa gminna nie zwróciła planu dla punktów działki. To nie dowodzi braku planu — sprawdź w gminie.",
  no_coverage:
    "KIMPZP nie ma usługi gminnej dla tego obszaru („brak serwisu dla wskazanego obszaru”). To brak danych, a nie potwierdzenie braku planu.",
  unavailable:
    "Usługa MPZP zwróciła błąd albo nie odpowiedziała; nie wiadomo, po której stronie. Nie ustalono, czy obowiązuje plan — błąd źródła nie oznacza braku ograniczeń.",
  unknown: "Odpowiedź KIMPZP nie została rozpoznana albo rozpoznania nie wykonano. Wymagana ręczna weryfikacja.",
};

const LEGAL_STATUS_LABELS: Record<MpzpDiscoveryAct["legal_status"], string> = {
  binding: "obowiązujący",
  not_binding: "nieobowiązujący",
  unknown: "status nieustalony",
};

const AMENDMENT_KIND_LABELS: Record<MpzpDiscoveryAmendment["kind"], string> = {
  text_change: "Zmiana tekstowa",
  change: "Zmiana",
  note: "Opis zmian",
};

const LINK_LABELS: Record<MpzpDiscoveryLinkField, string> = {
  text_url: "Tekst uchwały",
  legend_url: "Legenda",
  drawing_url: "Rysunek planu",
  bip_url: "Strona BIP",
  www_url: "Strona aktu",
};

const LINK_ORDER: MpzpDiscoveryLinkField[] = ["text_url", "legend_url", "drawing_url", "bip_url", "www_url"];

export function discoveryStatusLabel(status: MpzpDiscoveryStatus): string {
  return STATUS_LABELS[status] ?? STATUS_LABELS.unknown;
}

const RETRY_ADVICE =
  "Ponów analizę później; jeśli błąd się powtarza, sprawdź MPZP na stronie internetowej lub w BIP gminy.";
const COMMUNE_ADVICE = "Sprawdź MPZP na stronie internetowej lub w BIP gminy.";
const NOT_DETERMINED = "Nie ustalono, czy obowiązuje plan — błąd źródła nie oznacza braku ograniczeń.";

/** Która strona zawiodła; null, gdy kody tego nie mówią (także zapisy sprzed rozróżnienia). */
function failedSides(codes: readonly string[]): string | null {
  const sides = [
    codes.includes("KIMPZP_NATIONAL_SERVICE_ERROR") && "Krajowa usługa KIMPZP (GUGiK) nie odpowiedziała poprawnie.",
    codes.includes("KIMPZP_MUNICIPAL_SERVICE_ERROR") && "KIMPZP odpowiedział, ale usługa gminna za nim zwróciła błąd.",
  ].filter(Boolean);
  return sides.length > 0 ? sides.join(" ") : null;
}

/** Komunikat pod statusem; przyczyna i zalecenie wynikają z kodów powodów. */
export function discoveryStatusNote(status: MpzpDiscoveryStatus, reasonCodes: readonly string[] = []): string | null {
  const sides = failedSides(reasonCodes);
  if (status === "unavailable" && sides) return `${sides} ${NOT_DETERMINED} ${RETRY_ADVICE}`;
  if (status === "unknown") {
    if (reasonCodes.includes("KIMPZP_NO_RESULT_UNVERIFIED")) {
      return `Usługa gminna odpowiada „brak wyniku” dla całego obszaru, więc to nie jest dowód braku planu. Ponowienie analizy nie pomoże. ${COMMUNE_ADVICE}`;
    }
    if (reasonCodes.includes("KIMPZP_UNRECOGNIZED_RESPONSE")) {
      return `Odpowiedź KIMPZP ma nierozpoznany format — nie ustalono, czy obowiązuje plan. ${RETRY_ADVICE}`;
    }
    if (reasonCodes.includes("KIMPZP_EMPTY_RESPONSE")) {
      return `KIMPZP zwrócił pustą odpowiedź — nie ustalono, czy obowiązuje plan. ${RETRY_ADVICE}`;
    }
    if (reasonCodes.includes("MPZP_DISCOVERY_ERROR")) {
      return `Rozpoznanie KIMPZP nie wykonało się — nie ustalono, czy obowiązuje plan. ${RETRY_ADVICE}`;
    }
  }
  if (status === "available") {
    const incomplete = [
      "KIMPZP_PARTIAL_SERVICE_ERROR",
      "KIMPZP_UNRECOGNIZED_RESPONSE",
      "KIMPZP_EMPTY_RESPONSE",
    ].some((code) => reasonCodes.includes(code));
    if (!incomplete) return null;
    const cause = sides ?? "Część odpowiedzi KIMPZP nie dała się odczytać.";
    return `${cause} Dotyczy części odpowiedzi, więc lista aktów może być niepełna. ${COMMUNE_ADVICE}`;
  }
  return status in STATUS_NOTES ? STATUS_NOTES[status] : STATUS_NOTES.unknown;
}

export function actLegalStatusLabel(status: MpzpDiscoveryAct["legal_status"]): string {
  return LEGAL_STATUS_LABELS[status] ?? LEGAL_STATUS_LABELS.unknown;
}

export function amendmentKindLabel(kind: MpzpDiscoveryAmendment["kind"]): string {
  return AMENDMENT_KIND_LABELS[kind] ?? AMENDMENT_KIND_LABELS.change;
}

/** Komunikat o wielu aktach; null, gdy wskazano co najwyżej jeden. */
export function multipleActsNote(section: MpzpDiscoverySection): string | null {
  if (section.multiple_acts_at_point) {
    return "W punkcie działki KIMPZP wskazuje kilka aktów. System nie wybiera aktu automatycznie — ustal w uchwałach, który rozstrzyga o przeznaczeniu.";
  }
  if (section.multiple_acts_on_parcel) {
    return "Punkty działki wskazują różne akty — działka może leżeć w kilku planach. Aktu nie wybrano automatycznie.";
  }
  return null;
}

export type ActLink = { field: MpzpDiscoveryLinkField; label: string; url: string; href: string | null };

/** Linki aktu w stałej kolejności; `href` tylko dla adresów zweryfikowanych jako HTTPS. */
export function actLinks(act: MpzpDiscoveryAct): ActLink[] {
  const verified = new Set(act.verified_links ?? []);
  return LINK_ORDER.flatMap((field) => {
    const url = act[field];
    if (!url) return [];
    return [{ field, label: LINK_LABELS[field], url, href: verifiedHttpsHref(url, verified.has(field)) }];
  });
}
