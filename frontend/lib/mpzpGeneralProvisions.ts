import type { MpzpGeneralProvision, MpzpGeneralProvisionKind, MpzpParkingFor } from "@/lib/types";

/** Teksty przepisów ogólnych planu — te same, co w raporcie PDF (`backend/.../reporting/domain/mpzp_texts.py`). */
export const GENERAL_PROVISIONS_HEADING = "Przepisy ogólne planu";
export const GENERAL_PROVISIONS_NOTE =
  "Te zasady dotyczą całego planu i nie są przypisane do strefy działki. Ustalenia szczegółowe dla terenu mogą stanowić inaczej.";
export const GENERAL_PROVISIONS_INCOMPLETE =
  "Lista odczytana automatycznie może być niepełna — sprawdź każdy przepis w tekście uchwały.";
export const PARKING_FOR_LABELS: Record<MpzpParkingFor, string> = {
  car: "samochody",
  bicycle: "rowery",
  parking_card: "pojazdy z kartą parkingową (osoby z niepełnosprawnościami)",
  not_stated: "rodzaj pojazdu nie podany w przepisie",
};
export const GENERAL_PROVISION_BOUNDARY_NOTE = "Zapis może być dopuszczeniem, a nie wymogiem — rozstrzyga cytat.";
export const GENERAL_PROVISION_KIND_LABELS: Record<MpzpGeneralProvisionKind, string> = {
  parking: "Miejsca parkingowe",
  retail_sales_area: "Powierzchnia sprzedaży obiektów handlowych",
  boundary_distance: "Odległość od granicy lub linii",
};

/** Rodzaj zapisu; przy normie parkingowej także to, czego dotyczy (analiza sprzed tego pola — sam rodzaj). */
export function generalProvisionLabel(provision: Pick<MpzpGeneralProvision, "kind" | "parking_for">): string {
  const label = GENERAL_PROVISION_KIND_LABELS[provision.kind];
  return provision.parking_for ? `${label} — ${PARKING_FOR_LABELS[provision.parking_for]}` : label;
}

function formatPlNumber(value: number): string {
  return String(Number(value.toFixed(3))).replace(".", ",");
}

/** Wartość z rodzajem granicy i jednostką: „co najmniej 1,2 miejsca/lokal”, „od 5 do 10 miejsca/1000 m²”. */
export function generalProvisionValue(provision: MpzpGeneralProvision): string {
  let unit = provision.unit.replace("m2", "m²");
  // Proporcja („1 na 5 stanowisk”) nie jest liczbą miejsc; udział ma już jednostkę „%”.
  if (provision.share_of && unit.startsWith("miejsca/")) unit = `na ${unit.slice("miejsca/".length)}`;
  const number = formatPlNumber(provision.value);
  if (provision.bound === "range" && provision.upper_value != null) {
    return `od ${number} do ${formatPlNumber(provision.upper_value)} ${unit}`;
  }
  const prefix = provision.bound === "min" ? "co najmniej " : provision.bound === "max" ? "najwyżej " : "";
  return `${prefix}${number} ${unit}`;
}

export function generalProvisionAlternativeNote(group: number): string {
  return `wariant „lub” nr ${group}: nie sumuje się z drugim wariantem`;
}

/** Przeznaczenie, podstawa albo warunek, całość udziału i oznaczenie wariantu; `null`, gdy całość mówi sam cytat. */
export function generalProvisionScope(provision: MpzpGeneralProvision): string | null {
  const share = provision.share_of && provision.unit === "%" ? `udział liczony od: ${provision.share_of}` : null;
  const scope = [provision.applies_to, share, provision.basis].filter(Boolean).join(", ");
  if (provision.alternative_group == null) return scope || null;
  const note = generalProvisionAlternativeNote(provision.alternative_group);
  return scope ? `${scope} — ${note}` : note;
}

export type GeneralProvisionSection = {
  key: string;
  kind: MpzpGeneralProvisionKind;
  label: string;
  context: string;
  provisions: MpzpGeneralProvision[];
};

/** Pozycje pod wspólnym zdaniem nadrzędnym (rodzaj, czego dotyczy + kontekst) tworzą jedną grupę, w kolejności z dokumentu. */
export function generalProvisionSections(provisions: MpzpGeneralProvision[]): GeneralProvisionSection[] {
  const sections = new Map<string, GeneralProvisionSection>();
  for (const provision of provisions) {
    const context = provision.context.join(" › ");
    const label = generalProvisionLabel(provision);
    const key = `${label}|${context}`;
    const section = sections.get(key) ?? { key, kind: provision.kind, label, context, provisions: [] };
    section.provisions.push(provision);
    sections.set(key, section);
  }
  return [...sections.values()];
}
