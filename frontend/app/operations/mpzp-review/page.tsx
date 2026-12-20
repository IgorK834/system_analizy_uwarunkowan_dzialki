"use client";

import Link from "next/link";
import { useCallback, useState } from "react";

import MpzpReviewDetail from "@/components/MpzpReviewDetail";
import MpzpReviewQueue from "@/components/MpzpReviewQueue";
import {
  type Failure,
  type ReviewQueue,
  type ReviewSort,
  SORT_LABELS,
  describeFailure,
  fetchReviewQueue,
  isValidTerytPrefix,
} from "@/lib/mpzpReview";

const PAGE_SIZE = 25;

/**
 * Kolejka przeglądu wartości MPZP (#377): lista z cytatem, miejscem i jakością strony → szczegół z obrazem dowodu → decyzja z
 * uzasadnieniem. Klucz administracyjny żyje tylko w stanie tej strony (jak w panelu importów): bez zapisu w przeglądarce,
 * w adresie i w logach.
 */
export default function MpzpReviewPage() {
  const [adminKey, setAdminKey] = useState("");
  const [terytPrefix, setTerytPrefix] = useState("");
  const [sort, setSort] = useState<ReviewSort>("default");
  const [offset, setOffset] = useState(0);
  const [queue, setQueue] = useState<ReviewQueue | null>(null);
  const [failure, setFailure] = useState<Failure | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [selectedId, setSelectedId] = useState<number | null>(null);

  const terytValid = isValidTerytPrefix(terytPrefix);

  const load = useCallback(
    async (nextOffset: number) => {
      setBusy(true);
      setFailure(null);
      try {
        const result = await fetchReviewQueue(adminKey, { limit: PAGE_SIZE, offset: nextOffset, terytPrefix, sort });
        setQueue(result);
        setOffset(nextOffset);
        setSelectedId((current) => (result.entries.some((item) => item.value_id === current) ? current : null));
      } catch (exc) {
        setQueue(null);
        setSelectedId(null);
        setFailure(describeFailure(exc, "queue"));
      } finally {
        setBusy(false);
      }
    },
    [adminKey, terytPrefix, sort],
  );

  const selected = queue?.entries.find((item) => item.value_id === selectedId) ?? null;

  return (
    <main className="app-shell operations-page">
      <header className="app-header">
        <div>
          <span className="eyebrow">Operacje</span>
          <h1>Kolejka przeglądu wartości MPZP</h1>
        </div>
        <p>
          Wartości odczytane ze skanów wymagają przeglądu niezależnie od pewności odczytu. Dostęp wyłącznie z kluczem recenzenta.{" "}
          <Link href="/operations">Panel importów</Link>
        </p>
      </header>

      <form
        className="operations-form"
        onSubmit={(event) => {
          event.preventDefault();
          setNotice(null);
          void load(0);
        }}
      >
        <label>
          Klucz administracyjny
          <input type="password" autoComplete="off" value={adminKey} onChange={(event) => setAdminKey(event.target.value)} />
        </label>
        <label>
          Prefiks TERYT
          <input value={terytPrefix} onChange={(event) => setTerytPrefix(event.target.value)} inputMode="numeric" maxLength={7} aria-invalid={!terytValid} />
        </label>
        <label>
          Sortowanie
          <select value={sort} onChange={(event) => setSort(event.target.value as ReviewSort)}>
            {(Object.keys(SORT_LABELS) as ReviewSort[]).map((item) => (
              <option key={item} value={item}>
                {SORT_LABELS[item]}
              </option>
            ))}
          </select>
        </label>
        <button type="submit" className="secondary-button" disabled={busy || !adminKey || !terytValid}>
          Wczytaj kolejkę
        </button>
        {!terytValid && <p role="note">Prefiks TERYT to same cyfry (do 7).</p>}
      </form>

      {failure && (
        <p role="alert" className="analysis-error" data-testid="queue-error" data-kind={failure.kind}>
          {failure.message}
        </p>
      )}
      {notice && <p role="status">{notice}</p>}

      {queue && (
        <>
          <p data-testid="review-counts">
            W kolejce (wszystkie akty): {queue.counts.needs_review ?? 0}. Pokazano {queue.entries.length > 0 ? `${offset + 1}–${offset + queue.entries.length}` : "0"}.
          </p>
          {queue.entries.length === 0 ? (
            <p role="status" data-testid="review-empty">
              {offset > 0 ? "Ta strona kolejki jest pusta — wróć do poprzedniej." : "Kolejka przeglądu jest pusta: nie ma wartości do sprawdzenia dla tego filtra."}
            </p>
          ) : (
            <MpzpReviewQueue entries={queue.entries} selectedId={selectedId} onSelect={setSelectedId} />
          )}
          <nav aria-label="Strony kolejki">
            <button type="button" className="secondary-button" disabled={busy || offset === 0} onClick={() => void load(Math.max(0, offset - PAGE_SIZE))}>
              Poprzednia strona
            </button>{" "}
            <button type="button" className="secondary-button" disabled={busy || queue.entries.length < PAGE_SIZE} onClick={() => void load(offset + PAGE_SIZE)}>
              Następna strona
            </button>
          </nav>
        </>
      )}

      {selected && (
        <MpzpReviewDetail
          key={selected.value_id}
          adminKey={adminKey}
          entry={selected}
          onDecided={(message) => {
            setNotice(message);
            setSelectedId(null);
            void load(offset);
          }}
        />
      )}
    </main>
  );
}
