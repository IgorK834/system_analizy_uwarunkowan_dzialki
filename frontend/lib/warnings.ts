import { plainWarning } from "@/lib/labels";
import type { SourceMetadata, WarningMessage } from "@/lib/types";

/**
 * Spójna lista ostrzeżeń i źródeł (#329). Lustro `backend/app/schemas/warning_consolidation.py`: backend zwraca już
 * zgrupowane wpisy, a te funkcje domykają kontrakt dla starszych odpowiedzi i dla kart, które pracują na surowej liście.
 * Oba warianty są sprawdzane na tych samych przypadkach z `shared/warnings-parity.json`.
 */
const RANK: Record<WarningMessage["severity"], number> = { info: 0, warning: 1, error: 2 };

/** Kody opisujące stan danych, nie awarię: poziom nie przekracza wartości z tabeli (`error` to wyłącznie awaria). */
export const SEVERITY_CAPS: ReadonlyMap<string, WarningMessage["severity"]> = new Map([
  ["OUZ_DATA_UNAVAILABLE", "info"],
  ["OUZ_GEOMETRY_UNAVAILABLE", "warning"],
  ["POG_SCENARIO_UNKNOWN", "warning"],
  ["POG_VECTOR_DATA_REQUIRED", "warning"],
]);

export function normalizeWarningText(text: string): string {
  return plainWarning(text).toLowerCase().replace(/\s+/g, " ").replace(/[.\s]+$/, "");
}

function cappedSeverity(code: string, severity: WarningMessage["severity"]): WarningMessage["severity"] {
  const cap = SEVERITY_CAPS.get(code);
  return cap !== undefined && RANK[severity] > RANK[cap] ? cap : severity;
}

function distinct<T>(values: T[]): T[] {
  return Array.from(new Set(values));
}

/** Ostrzeżenia o tej samej treści zbite do jednego wpisu (kody i sekcje scalone, poziom najwyższy z grupy). */
export function consolidateWarnings(warnings: WarningMessage[]): WarningMessage[] {
  const groups = new Map<string, WarningMessage[]>();
  for (const warning of warnings) {
    const key = normalizeWarningText(warning.message);
    groups.set(key, [...(groups.get(key) ?? []), warning]);
  }
  return Array.from(groups.values()).map((members) => {
    const first = members[0];
    const severity = members
      .map((member) => cappedSeverity(member.code, member.severity))
      .reduce((worst, current) => (RANK[current] > RANK[worst] ? current : worst));
    const codes = distinct(members.flatMap((member) => (member.codes?.length ? member.codes : [member.code])));
    const sections = distinct(
      members.flatMap((member) => member.sections ?? (member.source_name ? [member.source_name] : [])),
    );
    return members.length === 1
      ? { ...first, severity, codes, sections }
      : { ...first, message: plainWarning(first.message), severity, codes, sections };
  });
}

/** Źródła bez duplikatów po `source_id` (bez niego po nazwie), `data_release_id` i wersji aktu. */
export function uniqueSources(sources: SourceMetadata[]): SourceMetadata[] {
  const kept = new Map<string, SourceMetadata>();
  for (const source of sources) {
    const identity = source.source_id ?? `name:${source.source_name.trim().toLowerCase()}`;
    const key = JSON.stringify([identity, source.data_release_id ?? null, source.act_version ?? null]);
    const existing = kept.get(key);
    if (!existing) {
      kept.set(key, source);
    } else if (source.confidence < existing.confidence || (source.manual_review_required && !existing.manual_review_required)) {
      kept.set(key, {
        ...existing,
        confidence: Math.min(existing.confidence, source.confidence),
        manual_review_required: existing.manual_review_required || source.manual_review_required,
      });
    }
  }
  return Array.from(kept.values());
}
