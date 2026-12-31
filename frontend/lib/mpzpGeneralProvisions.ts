import type { MpzpGeneralProvision, MpzpGeneralProvisionKind } from "@/lib/types";

/** Teksty przepisów ogólnych planu — te same, co w raporcie PDF (`backend/.../reporting/domain/mpzp_texts.py`). */
export const GENERAL_PROVISIONS_HEADING = "Przepisy ogólne planu";
export const GENERAL_PROVISIONS_NOTE =
  "Te zasady dotyczą całego planu i nie są przypisane do strefy działki. Ustalenia szczegółowe dla terenu mogą stanowić inaczej.";
export const GENERAL_PROVISIONS_INCOMPLETE =
  "Lista odczytana automatycznie może być niepełna — sprawdź każdy przepis w tekście uchwały.";
export const GENERAL_PROVISION_BOUNDARY_NOTE = "Zapis może być dopuszczeniem, a nie wymogiem — rozstrzyga cytat.";
export const GENERAL_PROVISION_KIND_LABELS: Record<MpzpGeneralProvisionKind, string> = {
  parking: "Miejsca parkingowe",
  retail_sales_area: "Powierzchnia sprzedaży obiektów handlowych",
  boundary_distance: "Odległość od granicy lub linii",
};

function formatPlNumber(value: number): string {
  return String(Number(value.toFixed(3))).replace(".", ",");
}

/** Wartość z rodzajem granicy i jednostką: „co najmniej 1,2 miejsca/lokal”, „od 5 do 10 miejsca/1000 m²”. */
export function generalProvisionValue(provision: MpzpGeneralProvision): string {
  const unit = provision.unit.replace("m2", "m²");
  const number = formatPlNumber(provision.value);
  if (provision.bound === "range" && provision.upper_value != null) {
    return `od ${number} do ${formatPlNumber(provision.upper_value)} ${unit}`;
  }
  const prefix = provision.bound === "min" ? "co najmniej " : provision.bound === "max" ? "najwyżej " : "";
  return `${prefix}${number} ${unit}`;
}

/** Przeznaczenie i podstawa wskaźnika z tekstu; `null`, gdy całość mówi sam cytat. */
export function generalProvisionScope(provision: MpzpGeneralProvision): string | null {
  return [provision.applies_to, provision.basis].filter(Boolean).join(", ") || null;
}

export type GeneralProvisionSection = {
  key: string;
  kind: MpzpGeneralProvisionKind;
  context: string;
  provisions: MpzpGeneralProvision[];
};

/** Pozycje pod wspólnym zdaniem nadrzędnym (rodzaj + kontekst) tworzą jedną grupę, w kolejności z dokumentu. */
export function generalProvisionSections(provisions: MpzpGeneralProvision[]): GeneralProvisionSection[] {
  const sections = new Map<string, GeneralProvisionSection>();
  for (const provision of provisions) {
    const context = provision.context.join(" › ");
    const key = `${provision.kind}|${context}`;
    const section = sections.get(key) ?? { key, kind: provision.kind, context, provisions: [] };
    section.provisions.push(provision);
    sections.set(key, section);
  }
  return [...sections.values()];
}
