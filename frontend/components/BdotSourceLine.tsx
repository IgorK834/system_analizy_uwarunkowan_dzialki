import type { BdotReleaseInfo, SourceMetadata } from "@/lib/types";
import { label as codeLabel } from "@/lib/labels";

/**
 * Wydanie danych BDOT10k: powiat, stan danych (data najnowszej wersji obiektu) i etykieta paczki.
 * Przy granicy powiatów wynik łączy kilka wydań — każde jest wypisane z własną datą.
 */
export function BdotReleaseLine({
  release,
  releases,
  formatDate,
  testId,
}: {
  release: BdotReleaseInfo | null;
  releases?: BdotReleaseInfo[];
  formatDate: (value: string | null | undefined) => string | null;
  testId: string;
}) {
  const describe = (item: BdotReleaseInfo) => {
    const imported = formatDate(item.imported_at);
    return `powiat ${item.teryt_powiat}, stan danych na ${formatDate(item.data_as_of) ?? "nieustalony"}${
      imported ? `, zaimportowano ${imported}` : ""
    } · ${item.version_label}`;
  };
  if (releases && releases.length > 1) {
    return (
      <div className="field-hint" data-testid={testId}>
        <p>Wydania danych ({releases.length} powiatów):</p>
        <ul>
          {releases.map((item) => (
            <li key={item.data_release_id}>{describe(item)}</li>
          ))}
        </ul>
      </div>
    );
  }
  if (!release) return null;
  return (
    <p className="field-hint" data-testid={testId}>
      Wydanie danych: {describe(release)}
    </p>
  );
}

export function BdotSourceLine({
  source,
  testId,
  label,
}: {
  source: SourceMetadata | null;
  testId: string;
  label: string;
}) {
  if (!source) {
    return (
      <p className="section-empty" data-testid={testId}>
        Brak metadanych źródła {label}.
      </p>
    );
  }
  return (
    <p className="field-hint" data-testid={testId}>
      Źródło: {codeLabel("source", source.source_name)}
      {source.source_version ? ` (${source.source_version})` : ""} · pewność{" "}
      {(source.confidence * 100).toFixed(0)}%
      {source.manual_review_required ? " · wymaga weryfikacji" : ""}
    </p>
  );
}
