"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import {
  deleteWatch,
  formatWatchDate,
  getWatch,
  listWatchChanges,
  loadStoredWatches,
  markWatchSeen,
  OUTCOME_LABELS,
  pausedReasonLabel,
  removeStoredWatch,
  requestWatchCheck,
  TRIGGER_LABELS,
  unverifiedReason,
  updateWatch,
  watchTitle,
  type StoredWatch,
  type WatchChangeEntry,
  type WatchInfo,
} from "@/lib/watch";
import { ApiError } from "@/lib/api";

type Row = { stored: StoredWatch; info: WatchInfo | null; changes: WatchChangeEntry[]; error: string | null; gone: boolean };

async function loadRow(stored: StoredWatch): Promise<Row> {
  try {
    const info = await getWatch(stored.id, stored.token);
    const log = await listWatchChanges(stored.id, stored.token, { limit: 10 });
    return { stored, info, changes: log.items, error: null, gone: false };
  } catch (error) {
    if (error instanceof ApiError && error.status === 403) {
      return { stored, info: null, changes: [], error: error.message, gone: true };
    }
    return { stored, info: null, changes: [], error: error instanceof Error ? error.message : "Błąd odczytu.", gone: false };
  }
}

export default function WatchPage() {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setRows(await Promise.all(loadStoredWatches().map(loadRow)));
  }, []);
  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function act(task: () => Promise<unknown>, success?: string) {
    setNotice(null);
    try {
      await task();
      if (success) setNotice(success);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Operacja nie powiodła się.");
    }
    await refresh();
  }

  return (
    <main className="compare-page watch-page">
      <header className="app-header">
        <h1>Obserwowane działki</h1>
        <p>
          <Link href="/">Wróć do mapy</Link>
        </p>
      </header>
      <div className="compare-body">
        <p className="compare-note">
          Serwer okresowo analizuje obserwowane działki ponownie i zapisuje, co się zmieniło. Źródło, które nie odpowiedziało,
          nie jest zmianą ani brakiem ograniczeń — takie sekcje są oznaczone jako niesprawdzone. Klucze obserwacji są tylko w tej
          przeglądarce. Wynik ma charakter poglądowy.
        </p>
        {notice && (
          <p role="status" className="share-note">
            {notice}
          </p>
        )}
        {rows === null && <p>Wczytywanie…</p>}
        {rows !== null && rows.length === 0 && (
          <p data-testid="watch-empty">Brak obserwowanych działek. Użyj przycisku „Obserwuj działkę” przy wyniku analizy.</p>
        )}
        {rows?.map((row) => (
          <section key={row.stored.id} className="watch-card" data-testid="watch-card" aria-label={watchTitle(row.stored)}>
            <h2>{watchTitle(row.stored)}</h2>
            {row.stored.label && <p className="compare-note">{row.stored.parcelIdentifier}</p>}
            {row.error && (
              <p role="alert" className="share-error">
                {row.error}
              </p>
            )}
            {row.gone && (
              <button type="button" className="secondary-button" onClick={() => { removeStoredWatch(row.stored.id); void refresh(); }}>
                Usuń z listy
              </button>
            )}
            {row.info && (
              <>
                <p data-testid="watch-state">
                  {row.info.status === "paused" ? `Obserwacja ${pausedReasonLabel(row.info.paused_reason)}. ` : ""}
                  Sprawdzanie co {row.info.interval_days} dni. Ostatnie: {formatWatchDate(row.info.last_check_at)}. Następne:{" "}
                  {row.info.status === "paused" ? "—" : formatWatchDate(row.info.next_check_at)}.
                  {row.info.check_pending ? " Sprawdzenie w toku." : ""}
                </p>
                {row.info.last_outcome && (
                  <p data-testid="watch-last">
                    <strong>{OUTCOME_LABELS[row.info.last_outcome]}.</strong> {row.info.last_summary}
                  </p>
                )}
                {row.info.last_unverified.length > 0 && (
                  <p className="compare-note" data-testid="watch-unverified">
                    Niesprawdzone sekcje:{" "}
                    {row.info.last_unverified.map((item) => `${item.section_label} (${unverifiedReason(item.reason)})`).join(", ")}.
                  </p>
                )}
                <div className="result-actions">
                  <button
                    type="button"
                    className="secondary-button"
                    disabled={row.info.check_pending}
                    onClick={() => act(() => requestWatchCheck(row.stored.id, row.stored.token), "Sprawdzenie zlecone.")}
                  >
                    Sprawdź teraz
                  </button>
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => act(() => updateWatch(row.stored.id, row.stored.token, { paused: row.info?.status !== "paused" }))}
                  >
                    {row.info.status === "paused" ? "Wznów" : "Wstrzymaj"}
                  </button>
                  {row.info.unseen_changes > 0 && (
                    <button type="button" className="secondary-button" onClick={() => act(() => markWatchSeen(row.stored.id, row.stored.token))}>
                      Oznacz jako przeczytane ({row.info.unseen_changes})
                    </button>
                  )}
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() =>
                      act(async () => {
                        await deleteWatch(row.stored.id, row.stored.token);
                        removeStoredWatch(row.stored.id);
                      })
                    }
                  >
                    Usuń obserwację
                  </button>
                </div>
                <ul className="watch-log" data-testid="watch-log">
                  {row.changes.map((entry) => (
                    <li key={entry.id} data-seen={entry.seen ? "true" : "false"}>
                      <strong>{formatWatchDate(entry.created_at)}</strong> — {OUTCOME_LABELS[entry.outcome]} ({TRIGGER_LABELS[entry.trigger]}).{" "}
                      {entry.summary}
                      {entry.changes.length > 0 && (
                        <ul>
                          {entry.changes.map((change, index) => (
                            <li key={`${entry.id}-${index}`}>{change.description}</li>
                          ))}
                        </ul>
                      )}
                    </li>
                  ))}
                </ul>
              </>
            )}
          </section>
        ))}
      </div>
    </main>
  );
}
