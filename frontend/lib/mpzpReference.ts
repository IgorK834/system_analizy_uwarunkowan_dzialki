import { hasLabel, label } from "@/lib/labels";
import type { MpzpParameterStatus, MpzpReferenceRole, MpzpReferenceTrace } from "@/lib/types";

/**
 * Wartość ustalona przez odwołanie (MP-11): uchwała w sekcji strefy odsyła do § / ust. / pkt, a wartość leży
 * w miejscu docelowym (`value_at_target`), odwołanie zawęża zakres wartości (`scope_of_value`) albo wartość
 * pochodzi z wyjątku (`exception`) i nie jest ustaleniem bezwarunkowym. Oba cytaty mają strony.
 */
export const REFERENCE_ROLE_TEXT: Record<MpzpReferenceRole, string> = {
  value_at_target: "Wartość ustalona przez odwołanie: uchwała w sekcji strefy odsyła do przepisu, w którym ją podano.",
  scope_of_value: "Odwołanie wskazuje, czego dotyczy wartość (np. dla obiektu, o którym mowa w innym punkcie).",
  exception: "Wartość pochodzi z wyjątku („z zastrzeżeniem…”) i nie jest ustaleniem bezwarunkowym.",
};

/** Adres miejsca docelowego (ostatni krok) albo `null`, gdy wyjątek nie ma adresu. */
export function referenceAddress(trace: MpzpReferenceTrace): string | null {
  for (let index = trace.hops.length - 1; index >= 0; index -= 1) {
    const address = trace.hops[index].address;
    if (address) return address;
  }
  return null;
}

/** Krótka etykieta przy wartości, np. „z § 11 ust. 2 pkt 8” albo „z wyjątku”. */
export function referenceMark(trace: MpzpReferenceTrace): string {
  const address = referenceAddress(trace);
  if (trace.role === "exception") return address ? `z wyjątku (${address})` : "z wyjątku";
  if (trace.role === "scope_of_value") return address ? `zakres wg ${address}` : "zakres wg odwołania";
  return address ? `z ${address}` : "z odwołania";
}

export function pageText(page: number | null): string {
  return page != null ? `str. ${page}` : "strona nieustalona";
}

/** Tekst dla kodu powodu; zastrzeżenie, gdy odwołań nie rozwiązywano, a brak wartości nie jest dowodem. */
export function reasonHint(item: MpzpParameterStatus): string | null {
  if (item.reason_code && hasLabel("reason", item.reason_code)) return label("reason", item.reason_code);
  if (item.status === "not_stated_in_text" && !item.references_followed) {
    return "Odwołań (§, ust., rysunek) nie rozwiązywano — brak wartości nie dowodzi, że uchwała nie ustala jej gdzie indziej.";
  }
  return null;
}
