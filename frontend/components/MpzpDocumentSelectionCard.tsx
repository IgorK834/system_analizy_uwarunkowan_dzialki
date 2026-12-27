import {
  DOMINANT_READY_MESSAGE,
  DOMINANT_TEXT_ACT_LABEL,
  OUTCOME_LABELS,
  OUTCOME_MESSAGES,
  activeAmendments,
  channelName,
  outcomeTone,
  reasonCodeNote,
  stepRoleLabel,
  textMayBeAmended,
} from "@/lib/mpzpChain";
import {
  UNCONFIRMED_READY_LABEL,
  UNCONFIRMED_READY_MESSAGE,
  isInForceUnconfirmed,
  legalStatusText,
  precedenceText,
  stepStateText,
} from "@/lib/mpzpUnconfirmed";
import { formatPlDate } from "@/lib/pogStatus";
import { verifiedHttpsHref } from "@/lib/safeLink";
import type { MpzpActResult, MpzpChainAct, MpzpChainStep, MpzpDocumentSelection } from "@/lib/types";

/**
 * Wybór dokumentu MPZP (ADR-036): który akt jest tekstem właściwym na dzień analizy i z którego kanału
 * (Rejestr Urbanistyczny / KIMPZP) pochodzi adres tekstu; lista aktów łańcucha (plan, zmiany, uchylenia) ze stanem
 * na dzień analizy. Gdy łańcuch jest nierozstrzygnięty albo akty obejmują różne części działki, żaden tekst nie jest
 * wybrany — komunikat mówi to wprost. Dokument bez symbolu: uchwała znana, strefy działki nie ustalono.
 * Zapis sprzed MP-05 nie ma pola i nic nie jest renderowane.
 */
export function MpzpDocumentSelectionCard({
  selection,
  acts = [],
}: {
  selection: MpzpDocumentSelection | null | undefined;
  /** Akty z listy: tylko adresy zweryfikowane w nich jako HTTPS są klikalne (łańcuch nie niesie flagi). */
  acts?: MpzpActResult[];
}) {
  if (!selection) return null;
  const verified = verifiedUrls(acts);
  const safeHref = (url: string) => (verified.has(url) ? verifiedHttpsHref(url, true) : null);
  const unconfirmedReady = selection.outcome === "ready" && isInForceUnconfirmed(selection.reason_codes);
  const dominant = selection.dominant_act ?? null;
  const tone = unconfirmedReady || dominant ? "warn" : outcomeTone(selection.outcome);
  const outcomeLabel = unconfirmedReady ? UNCONFIRMED_READY_LABEL : OUTCOME_LABELS[selection.outcome];
  const outcomeMessage = unconfirmedReady
    ? UNCONFIRMED_READY_MESSAGE
    : dominant && selection.outcome === "ready"
      ? DOMINANT_READY_MESSAGE
      : OUTCOME_MESSAGES[selection.outcome];
  const textActLabel = dominant
    ? DOMINANT_TEXT_ACT_LABEL
    : unconfirmedReady
      ? "Akt, którego tekst odczytano"
      : "Akt z tekstem właściwym";
  const channel = channelName(selection.document_channel);
  const symbolsChannel = channelName(selection.zone_symbols_channel);
  const amended = textMayBeAmended(selection);
  const documentHref = selection.document_url ? safeHref(selection.document_url) : null;
  const notes = selection.reason_codes
    .map((code) => ({ code, text: reasonCodeNote(code) }))
    .filter((item): item is { code: string; text: string } => item.text !== null);
  const headingId = "mpzp-document-selection-heading";

  return (
    <section
      className="mpzp-document-selection"
      aria-labelledby={headingId}
      data-testid="mpzp-document-selection"
      data-outcome={selection.outcome}
      data-chain-outcome={selection.chain_outcome}
    >
      <h4 id={headingId}>Wybór dokumentu uchwały</h4>
      <p className={tone === "ok" ? "result-preview" : "manual-review"} role="note" data-testid="document-selection-message">
        <strong>{outcomeLabel}.</strong> {outcomeMessage}
      </p>
      {selection.message && selection.message !== outcomeMessage && (
        <p className="field-hint" data-testid="document-selection-backend-message">
          {selection.message}
        </p>
      )}
      {dominant && (
        <p className="manual-review" role="note" data-testid="document-selection-dominant">
          {dominant.message}
        </p>
      )}
      <dl className="result-summary document-selection-facts" aria-label="Źródło dokumentu uchwały">
        <div>
          <dt>{textActLabel}</dt>
          <dd data-testid="document-selection-text-act">{selection.text_act ?? "nie wybrano"}</dd>
        </div>
        <div>
          <dt>Źródło adresu tekstu</dt>
          <dd data-testid="document-selection-channel">
            {selection.document_url ? (channel ?? "nieznane") : "brak adresu tekstu"}
          </dd>
        </div>
        {(selection.zone_symbols.length > 0 || selection.outcome === "document_without_symbol") && (
          <div>
            <dt>Symbole stref</dt>
            <dd data-testid="document-selection-symbols">
              {selection.zone_symbols.length > 0
                ? `${selection.zone_symbols.join(", ")}${symbolsChannel ? ` (${symbolsChannel})` : ""}`
                : "nie ustalono"}
            </dd>
          </div>
        )}
        <div>
          <dt>Stan na</dt>
          <dd>{formatPlDate(selection.as_of) ?? selection.as_of}</dd>
        </div>
      </dl>
      {selection.document_url && (
        <p data-testid="document-selection-link">
          {documentHref ? (
            <a href={documentHref} target="_blank" rel="noopener noreferrer">
              Otwórz tekst uchwały{channel ? ` (${channel})` : ""}
            </a>
          ) : (
            <>
              Tekst uchwały: <span className="mono" title="Adres bez HTTPS — pokazany jako tekst">{selection.document_url}</span>
            </>
          )}
        </p>
      )}
      {amended && (
        <p className="manual-review" role="note" data-testid="document-selection-amended">
          Obowiązują zmiany planu, a tekst jednolity nie jest dostępny: odczytano uchwałę bazową, więc wartości mogą być
          nieaktualne. Sprawdź zmiany z listy poniżej.
        </p>
      )}
      {notes.length > 0 && (
        <ul className="link-list" aria-label="Uwagi do wyboru dokumentu" data-testid="document-selection-notes">
          {notes.map((item) => (
            <li key={item.code} data-reason-code={item.code}>
              {item.text}
            </li>
          ))}
        </ul>
      )}
      {selection.chain.length > 0 && (
        <details
          className="mpzp-chain"
          data-testid="mpzp-chain"
          open={dominant !== null || selection.outcome === "chain_unresolved" || selection.outcome === "complementary_parts"}
        >
          <summary>Akty w łańcuchu ({selection.chain.length})</summary>
          <ul className="result-list" aria-label="Akty w łańcuchu dokumentu">
            {selection.chain.map((act, index) => (
              <ChainActItem key={`${act.label}-${index}`} act={act} safeHref={safeHref} partial={dominant !== null} />
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

function verifiedUrls(acts: MpzpActResult[]): Set<string> {
  const urls = new Set<string>();
  for (const act of acts) {
    for (const field of act.verified_links ?? []) {
      const url = act[field];
      if (url) urls.add(url);
    }
    for (const amendment of act.amendments) {
      if (amendment.document_url && amendment.document_url_verified) urls.add(amendment.document_url);
    }
  }
  return urls;
}

function ChainActItem({
  act,
  safeHref,
  partial,
}: {
  act: MpzpChainAct;
  safeHref: (url: string) => string | null;
  /** Tekst aktu dotyczy tylko części działki — nie jest „tekstem właściwym” dla całości. */
  partial: boolean;
}) {
  const from = formatPlDate(act.effective_from);
  const to = formatPlDate(act.effective_to);
  const amendments = activeAmendments(act.steps);
  const unconfirmed = isInForceUnconfirmed(act.reason_codes);
  return (
    <li
      className="result-item"
      data-testid="mpzp-chain-act"
      data-text-act={act.is_text_act ? "true" : undefined}
      data-precedence={act.precedence}
    >
      <strong>{act.label}</strong>
      {act.is_text_act && (
        <span className="status-badge" data-testid="chain-text-act">
          {" "}
          {unconfirmed || partial ? "odczytany tekst" : "tekst właściwy"}
        </span>
      )}
      <p className="result-preview">
        {act.sources.map((source) => channelName(source)).join(", ") || "źródło nieznane"}
        {from && `; obowiązuje od ${from}`}
        {to && `; do ${to}`}
        {unconfirmed &&
          `; ${legalStatusText(act.legal_status, true)}; ${precedenceText(act.precedence, true)}`}
        {act.text_channel && act.text_document_url ? `; adres tekstu: ${channelName(act.text_channel)}` : ""}
      </p>
      {amendments.length > 0 && (
        <p className="manual-review" role="note" data-testid="chain-act-amended">
          Obowiązujące zmiany planu: {amendments.length} — tekst bazowy może być nieaktualny.
        </p>
      )}
      {act.steps.length > 0 && (
        <ol className="chain-steps" aria-label={`Kroki łańcucha aktu ${act.label}`}>
          {act.steps.map((step, index) => (
            <StepItem
              key={`${step.role}-${step.resolution_number ?? index}-${index}`}
              step={step}
              safeHref={safeHref}
              unconfirmed={unconfirmed}
            />
          ))}
        </ol>
      )}
      {act.reason_codes
        .map((code) => ({ code, text: reasonCodeNote(code) }))
        .filter((item) => item.text !== null)
        .map((item) => (
          <p key={item.code} className="field-hint" data-reason-code={item.code}>
            {item.text}
          </p>
        ))}
    </li>
  );
}

function StepItem({
  step,
  safeHref,
  unconfirmed,
}: {
  step: MpzpChainStep;
  safeHref: (url: string) => string | null;
  unconfirmed: boolean;
}) {
  const href = step.document_url ? safeHref(step.document_url) : null;
  const from = formatPlDate(step.effective_from);
  const label = `${stepRoleLabel(step.role)}${step.resolution_number ? ` ${step.resolution_number}` : ""}`;
  return (
    <li data-testid="mpzp-chain-step" data-role={step.role} data-state={step.state}>
      {href ? (
        <a href={href} target="_blank" rel="noopener noreferrer">
          {label}
        </a>
      ) : (
        label
      )}
      {" — "}
      {stepStateText(step, unconfirmed)}
      {from && ` (od ${from})`}
      {step.name && <span className="field-hint"> · {step.name}</span>}
    </li>
  );
}
