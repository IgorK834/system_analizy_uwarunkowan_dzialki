"use client";

import { useEffect, useState } from "react";

import {
  ACTION_LABELS,
  type Failure,
  type ReviewAction,
  type ReviewEntry,
  PAGE_QUALITY_LABELS,
  describeFailure,
  describeFlag,
  fetchEvidenceImage,
  formatConfidence,
  formatValue,
  parseCorrectedValue,
  requiresReview,
  submitReviewDecision,
} from "@/lib/mpzpReview";

const MIN_REASON = 3;
const MAX_REASON = 1000;

interface Props {
  adminKey: string;
  entry: ReviewEntry;
  /** Wywoływane po zapisie decyzji (kolejka jest wtedy odświeżana przez rodzica). */
  onDecided: (message: string) => void;
}

type ImageState = { kind: "loading" } | { kind: "ready"; url: string } | { kind: "none" } | { kind: "error"; failure: Failure };

/** Szczegół wartości: cytat jako tekst, obraz dowodu (pobierany z nagłówkiem klucza) i formularz decyzji z obowiązkowym uzasadnieniem. */
export default function MpzpReviewDetail({ adminKey, entry, onDecided }: Props) {
  const [image, setImage] = useState<ImageState>(entry.has_evidence ? { kind: "loading" } : { kind: "none" });
  const [action, setAction] = useState<ReviewAction>("approve");
  const [reason, setReason] = useState("");
  const [correctedValue, setCorrectedValue] = useState("");
  const [correctedUnit, setCorrectedUnit] = useState(entry.unit ?? "");
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);

  useEffect(() => {
    if (!entry.has_evidence) {
      setImage({ kind: "none" });
      return;
    }
    let cancelled = false;
    let objectUrl: string | null = null;
    setImage({ kind: "loading" });
    fetchEvidenceImage(adminKey, entry.value_id)
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setImage({ kind: "ready", url: objectUrl });
      })
      .catch((exc: unknown) => {
        if (!cancelled) setImage({ kind: "error", failure: describeFailure(exc, "evidence") });
      });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [adminKey, entry.value_id, entry.has_evidence]);

  const trimmedReason = reason.trim();
  const parsedCorrection = action === "correct" ? parseCorrectedValue(correctedValue) : null;
  const numericOriginal = typeof entry.value === "number";
  let correctionError: string | null = null;
  if (action === "correct") {
    if (parsedCorrection === null) correctionError = "Podaj poprawioną wartość.";
    else if (numericOriginal && typeof parsedCorrection !== "number") correctionError = "Wartość musi być liczbą (tak jak odczyt).";
    else if (!numericOriginal && entry.value !== null && typeof parsedCorrection === "number") correctionError = "Wartość musi być tekstem (tak jak odczyt).";
  }
  const reasonError = trimmedReason.length < MIN_REASON ? `Uzasadnienie jest obowiązkowe (co najmniej ${MIN_REASON} znaki).` : null;
  const canSubmit = !busy && !reasonError && !correctionError;

  async function submit() {
    if (!canSubmit) return;
    setBusy(true);
    setFailure(null);
    try {
      const result = await submitReviewDecision(adminKey, entry.value_id, {
        action,
        reason: trimmedReason,
        ...(action === "correct" && parsedCorrection !== null ? { normalizedValue: parsedCorrection, unit: correctedUnit.trim() || undefined } : {}),
      });
      onDecided(`Zapisano decyzję „${ACTION_LABELS[action]}” dla wartości #${result.value_id} (${result.from_status} → ${result.to_status}).`);
    } catch (exc) {
      setFailure(describeFailure(exc, "decision"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-label="Szczegół wartości" className="mpzp-review-detail" data-testid="review-detail">
      <h2>
        Wartość #{entry.value_id}: {entry.parameter_name}
      </h2>
      {requiresReview(entry) && <p data-testid="review-required">Wartość ze skanu — przegląd jest wymagany niezależnie od pewności odczytu.</p>}
      <dl className="mpzp-review-facts">
        <dt>Akt</dt>
        <dd>{entry.act_key}</dd>
        <dt>Strefa</dt>
        <dd>{entry.zone_symbol}</dd>
        <dt>Wartość</dt>
        <dd data-testid="detail-value">{formatValue(entry)}</dd>
        <dt>Zapis w dokumencie</dt>
        <dd>{entry.raw_value ?? "brak"}</dd>
        <dt>Miejsce w dokumencie</dt>
        <dd>
          {entry.page_number !== null ? `strona ${entry.page_number}` : "strona nieznana"}
          {entry.char_start !== null && entry.char_end !== null ? `, znaki ${entry.char_start}–${entry.char_end}` : ""}
        </dd>
        <dt>Pewność odczytu</dt>
        <dd>{formatConfidence(entry.confidence)}</dd>
        <dt>Jakość strony</dt>
        <dd>{entry.page_quality ? PAGE_QUALITY_LABELS[entry.page_quality] : "nie dotyczy (dokument tekstowy)"}</dd>
        <dt>Powody przeglądu</dt>
        <dd>{entry.review_flags.length > 0 ? entry.review_flags.map(describeFlag).join("; ") : "brak flag"}</dd>
      </dl>

      <figure>
        <figcaption>Cytat z dokumentu</figcaption>
        {/* Cytat jest tekstem (React nie interpretuje HTML), więc nie ma tu bezpiecznego odpowiednika innerHTML. */}
        <blockquote data-testid="detail-quote">{entry.quote ?? "Brak cytatu."}</blockquote>
      </figure>

      <div aria-label="Obraz dowodu">
        <h3>Obraz dowodu</h3>
        {image.kind === "loading" && <p role="status">Pobieranie wycinka skanu…</p>}
        {image.kind === "ready" && (
          <img src={image.url} alt={`Wycinek strony ${entry.page_number ?? ""} skanu z wartością ${entry.parameter_name}`} className="mpzp-review-evidence" />
        )}
        {image.kind === "none" && <p data-testid="no-evidence">Ta wartość nie ma obrazu dowodu (dokument tekstowy albo brak obszaru dowodu); oceń ją po cytacie.</p>}
        {image.kind === "error" && (
          <p role="alert" className="analysis-error" data-testid="evidence-error">
            {image.failure.message}
          </p>
        )}
      </div>

      <form
        className="operations-form mpzp-review-form"
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        <fieldset disabled={busy}>
          <legend>Decyzja</legend>
          <label>
            Działanie
            <select value={action} onChange={(event) => setAction(event.target.value as ReviewAction)}>
              {(Object.keys(ACTION_LABELS) as ReviewAction[]).map((item) => (
                <option key={item} value={item}>
                  {ACTION_LABELS[item]}
                </option>
              ))}
            </select>
          </label>
          {action === "reopen" && <p>Wartość zostanie w kolejce przeglądu, a decyzja trafi do dziennika.</p>}
          {action === "correct" && (
            <>
              <label>
                Poprawiona wartość
                <input value={correctedValue} onChange={(event) => setCorrectedValue(event.target.value)} inputMode="decimal" />
              </label>
              <label>
                Jednostka
                <input value={correctedUnit} onChange={(event) => setCorrectedUnit(event.target.value)} maxLength={32} />
              </label>
              {correctionError && <p role="note">{correctionError}</p>}
            </>
          )}
          <label>
            Uzasadnienie (obowiązkowe)
            <textarea value={reason} onChange={(event) => setReason(event.target.value)} maxLength={MAX_REASON} rows={3} />
          </label>
          {reasonError && <p role="note">{reasonError}</p>}
          <button type="submit" className="secondary-button" disabled={!canSubmit}>
            Zapisz decyzję
          </button>
        </fieldset>
        {failure && (
          <p role="alert" className="analysis-error" data-testid="decision-error">
            {failure.message}
          </p>
        )}
      </form>
    </section>
  );
}
