import { MpzpActsList } from "@/components/MpzpActsList";
import { MpzpDiscoveryCard } from "@/components/MpzpDiscoveryCard";
import { MpzpDocumentSelectionCard } from "@/components/MpzpDocumentSelectionCard";
import { MpzpGeneralProvisions } from "@/components/MpzpGeneralProvisions";
import { MpzpMunicipalSymbolsCard } from "@/components/MpzpMunicipalSymbolsCard";
import { MpzpStatusBanner } from "@/components/MpzpStatusBanner";
import { MpzpZoneCard } from "@/components/MpzpZoneCard";
import { dominantNote } from "@/lib/mpzpChain";
import { isInForceUnconfirmed } from "@/lib/mpzpUnconfirmed";
import type { MpzpActGeneralProvisions, MpzpActResult, MpzpDiscoverySection, MpzpStatus, MpzpZoneResult } from "@/lib/types";

export function MpzpSection({
  zones,
  discovery,
  acts,
  status,
  generalProvisions = [],
}: {
  zones: MpzpZoneResult[];
  discovery: MpzpDiscoverySection | null;
  acts: MpzpActResult[];
  status: MpzpStatus | null;
  generalProvisions?: MpzpActGeneralProvisions[];
}) {
  const hasActs = acts.length > 0 || (discovery?.acts.length ?? 0) > 0;
  const unconfirmed = isInForceUnconfirmed(status?.reason_codes);
  const partial = dominantNote(status);
  return (
    <section className="result-section" aria-label="Strefy MPZP">
      <h3>MPZP</h3>
      <MpzpStatusBanner status={status} />
      <MpzpMunicipalSymbolsCard section={status?.municipal_symbols} />
      <MpzpDocumentSelectionCard selection={status?.document_selection} acts={acts} />
      {zones.length === 0 && (
        <p className="section-empty" data-testid="mpzp-zones-empty">
          Nie ustalono stref MPZP przecinających działkę.
          {hasActs ? " Poniżej akty planów wskazane przez źródła (akt nie jest strefą)." : ""}
        </p>
      )}
      {zones.length > 0 && partial && (
        <p className="manual-review" role="note" data-testid="mpzp-zones-dominant">
          {partial}
        </p>
      )}
      {zones.length > 0 && (
        <ul className="result-list" aria-label="Wszystkie strefy MPZP działki">
          {zones.map((zone, index) => (
            <MpzpZoneCard
              key={zone.zone_id ?? `${zone.zone_symbol}-${index}`}
              zone={zone}
              unconfirmed={unconfirmed}
            />
          ))}
        </ul>
      )}
      <MpzpGeneralProvisions acts={generalProvisions} />
      <MpzpActsList acts={acts} rejected={status?.rejected_acts ?? []} />
      {discovery && <MpzpDiscoveryCard discovery={discovery} unconfirmed={unconfirmed} />}
    </section>
  );
}
