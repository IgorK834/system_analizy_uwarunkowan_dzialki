import type { MpzpMunicipalSymbols } from "@/lib/types";

const share = (value: number) => `${value.toFixed(2).replace(".", ",")}%`;

/** Symbole stref z otwartej usługi planów miasta (ADR-076): wynik, udziały, źródło i zastrzeżenie z backendu. */
export function MpzpMunicipalSymbolsCard({ section }: { section: MpzpMunicipalSymbols | null | undefined }) {
  if (!section) return null;
  const headingId = "mpzp-municipal-symbols-heading";
  return (
    <section className="mpzp-document-selection" aria-labelledby={headingId} data-testid="mpzp-municipal-symbols">
      <h4 id={headingId}>Symbole stref z usługi planów miasta</h4>
      <p className={section.status === "matched" ? "result-preview" : "manual-review"} role="note">
        {section.message}
      </p>
      {section.symbols.length > 0 && (
        <ul>
          {section.symbols.map((item) => (
            <li key={`${item.symbol}-${item.resolution_number ?? ""}`}>
              <strong>{item.symbol}</strong> — {share(item.share_pct)} działki; uchwała wg usługi:{" "}
              {item.resolution_number ?? "brak numeru"}; {item.used_for_reading ? "użyty do odczytu" : "nieużyty do odczytu"}
              {item.legend ? ` (${item.legend})` : ""}
            </li>
          ))}
        </ul>
      )}
      <p className="field-hint">{section.notice}</p>
    </section>
  );
}
