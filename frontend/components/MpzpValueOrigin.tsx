import {
  needsIndexReview,
  readAtText,
  reviewExplanation,
  reviewLabel,
  verificationText,
} from "@/lib/mpzpIndexRef";
import {
  REFERENCE_ROLE_TEXT,
  pageText,
  referenceAddress,
  referenceMark,
} from "@/lib/mpzpReference";
import { shortSha } from "@/lib/safeLink";
import type { MpzpIndexRef, MpzpReferenceTrace } from "@/lib/types";

/**
 * Pochodzenie wartości MPZP w tabelach strefy: oznaczenie odczytu z indeksu aktów (MP-06) i ślad odwołania
 * (MP-11). Oznaczenie jest krótkie i widoczne od razu; data odczytu, identyfikatory wersji i oba cytaty są
 * w rozwijanych szczegółach (natywny `<details>` — działa z klawiatury, Enter/Spacja).
 */
export function IndexRefMark({ indexRef }: { indexRef: MpzpIndexRef }) {
  const label = reviewLabel(indexRef);
  const review = needsIndexReview(indexRef);
  const verification = verificationText(indexRef);
  return (
    <span
      className={`index-ref index-ref-${indexRef.review_status}`}
      data-testid="index-ref"
      data-review-status={indexRef.review_status}
    >
      <span className="index-ref-label" data-testid="index-ref-label">
        <span aria-hidden="true">{review ? "⚠ " : ""}</span>
        {label}
        <span className="visually-hidden"> — {reviewExplanation(indexRef)}</span>
      </span>
      {verification && (
        <span className="index-ref-unverified" data-testid="index-ref-unverified">
          {" · "}
          {verification}
          <span className="visually-hidden">
            {" "}
            — dokumentu źródłowego nie udało się ostatnio pobrać; wartość może być nieaktualna
          </span>
        </span>
      )}
      <details className="index-ref-details">
        <summary aria-label={`Szczegóły odczytu: ${label}`}>szczegóły odczytu</summary>
        <dl className="index-ref-facts" data-testid="index-ref-facts">
          <div>
            <dt>Data odczytu dokumentu</dt>
            <dd>{readAtText(indexRef.read_at)}</dd>
          </div>
          <div>
            <dt>Wersja aktu w indeksie</dt>
            <dd className="mono">#{indexRef.version_id}</dd>
          </div>
          <div>
            <dt>Wartość w indeksie</dt>
            <dd className="mono">#{indexRef.value_id}</dd>
          </div>
          {indexRef.review_carried_from != null && (
            <div>
              <dt>Przegląd przeniesiony z wartości</dt>
              <dd className="mono">#{indexRef.review_carried_from}</dd>
            </div>
          )}
          {indexRef.document_sha256 && (
            <div>
              <dt>Dokument (SHA-256)</dt>
              <dd className="mono" title={indexRef.document_sha256}>
                {shortSha(indexRef.document_sha256)}
              </dd>
            </div>
          )}
        </dl>
        <p className="field-hint">{reviewExplanation(indexRef)}</p>
      </details>
    </span>
  );
}

/** Wartość ustalona przez odwołanie: znacznik „z § …” i rozwinięcie z cytatem miejsca odwołania i docelowego. */
export function ViaReferenceMark({ trace }: { trace: MpzpReferenceTrace }) {
  const mark = referenceMark(trace);
  const address = referenceAddress(trace);
  return (
    <span className="via-reference" data-testid="via-reference" data-reference-role={trace.role}>
      <span className="via-reference-label" data-testid="via-reference-label">
        {mark}
        <span className="visually-hidden"> — {REFERENCE_ROLE_TEXT[trace.role]}</span>
      </span>
      <details className="via-reference-details">
        <summary aria-label={`Pokaż odwołanie: ${mark}`}>odwołanie</summary>
        <p className="field-hint">{REFERENCE_ROLE_TEXT[trace.role]}</p>
        <ol className="via-reference-hops" aria-label={address ? `Odwołanie do ${address}` : "Odwołanie"}>
          {trace.hops.map((hop, index) => (
            <li key={`${hop.address ?? "wyjatek"}-${index}`} data-testid="via-reference-hop">
              <blockquote className="field-hint" data-testid="via-reference-from">
                <strong>Miejsce odwołania ({pageText(hop.from_page)}):</strong> „{hop.from_quote}”
              </blockquote>
              <blockquote className="field-hint" data-testid="via-reference-to">
                <strong>
                  Miejsce docelowe{hop.address ? ` ${hop.address}` : ""} ({pageText(hop.to_page)}):
                </strong>{" "}
                „{hop.to_quote}”
              </blockquote>
            </li>
          ))}
        </ol>
      </details>
    </span>
  );
}
