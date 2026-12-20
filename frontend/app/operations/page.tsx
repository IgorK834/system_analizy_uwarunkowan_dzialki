"use client";

import Link from "next/link";
import { useCallback, useState } from "react";

import {
  type ImportDashboard,
  OperationsError,
  RELEASE_STATUS_LABELS,
  STAGE_LABELS,
  describeAlertDetail,
  fetchImportDashboard,
  formatBytes,
  formatLag,
  publishRelease,
  rollbackRelease,
} from "@/lib/operations";

/**
 * Panel operacyjny importów krajowych (BK-806): rzeczywiste pokrycie, świeżość, opóźnienie, nieudane przebiegi, liczności i
 * wydania z wycofaniem. Operacje administracyjne wymagają klucza `X-Admin-Key` (nie jest zapisywany w przeglądarce).
 */
export default function OperationsPage() {
  const [adminKey, setAdminKey] = useState("");
  const [source, setSource] = useState("pog_app");
  const [dashboard, setDashboard] = useState<ImportDashboard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [stage, setStage] = useState("pilot");
  const [reason, setReason] = useState("");
  const [confirmRollback, setConfirmRollback] = useState(false);

  const load = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      setDashboard(await fetchImportDashboard(adminKey, source));
    } catch (exc) {
      setDashboard(null);
      setError(exc instanceof OperationsError ? exc.message : "Nie udało się pobrać danych panelu.");
    } finally {
      setBusy(false);
    }
  }, [adminKey, source]);

  const act = useCallback(
    async (run: () => Promise<string>) => {
      setBusy(true);
      setError(null);
      setNotice(null);
      try {
        setNotice(await run());
        setDashboard(await fetchImportDashboard(adminKey, source));
      } catch (exc) {
        setError(exc instanceof OperationsError ? exc.message : "Operacja nie powiodła się.");
      } finally {
        setBusy(false);
        setConfirmRollback(false);
      }
    },
    [adminKey, source],
  );

  return (
    <main className="app-shell operations-page">
      <header className="app-header">
        <div>
          <span className="eyebrow">Operacje</span>
          <h1>Import krajowy — panel operacyjny</h1>
        </div>
        <p>
          Dostęp wyłącznie z kluczem administracyjnym. Pokrycie pochodzi z rzeczywistych wyników partycji.{" "}
          <Link href="/operations/mpzp-review">Kolejka przeglądu wartości MPZP</Link>
        </p>
      </header>

      <form
        className="operations-form"
        onSubmit={(event) => {
          event.preventDefault();
          void load();
        }}
      >
        <label>
          Klucz administracyjny
          <input type="password" autoComplete="off" value={adminKey} onChange={(event) => setAdminKey(event.target.value)} />
        </label>
        <label>
          Źródło
          <input value={source} onChange={(event) => setSource(event.target.value)} pattern="[a-z0-9_-]{2,64}" />
        </label>
        <button type="submit" className="secondary-button" disabled={busy || !adminKey}>
          Odśwież
        </button>
      </form>

      {error && (
        <p role="alert" className="analysis-error">
          {error}
        </p>
      )}
      {notice && <p role="status">{notice}</p>}

      {dashboard && (
        <div data-testid="operations-dashboard">
          <section aria-label="Pokrycie">
            <h2>Pokrycie</h2>
            <progress
              max={100}
              value={dashboard.coverage.pct}
              aria-label={`Pokrycie ${dashboard.coverage.pct}%`}
            />{" "}
            <strong data-testid="coverage-pct">{dashboard.coverage.pct.toFixed(1).replace(".", ",")}%</strong>{" "}
            ({dashboard.coverage.succeeded} z {dashboard.coverage.expected} partycji)
            <p>
              Stany partycji:{" "}
              {Object.entries(dashboard.status_counts)
                .map(([name, count]) => `${name}: ${count}`)
                .join(", ") || "brak partycji"}
            </p>
          </section>

          <section aria-label="Świeżość">
            <h2>Świeżość i opóźnienie</h2>
            <p data-testid="freshness">
              Ostatni udany import: {dashboard.freshness.last_success_at ?? "brak"}. Opóźnienie:{" "}
              {formatLag(dashboard.freshness.lag_seconds)}.{" "}
              {dashboard.freshness.stale ? <strong>Dane nieświeże.</strong> : "Dane w terminie."}
            </p>
          </section>

          <section aria-label="Nieudane przebiegi">
            <h2>Nieudane przebiegi</h2>
            <p data-testid="failed-runs">
              Łącznie nieudanych przebiegów: {dashboard.failed_runs.total}; partycje z błędem: {dashboard.failed_runs.partitions_failing}.
            </p>
            {dashboard.failed_runs.top_errors.length > 0 && (
              <ul>
                {dashboard.failed_runs.top_errors.map((item) => (
                  <li key={item.code}>
                    {item.code}: {item.count}
                  </li>
                ))}
              </ul>
            )}
            {dashboard.failing_partitions.length > 0 && (
              <table className="result-table">
                <caption>Partycje z błędem</caption>
                <thead>
                  <tr>
                    <th scope="col">TERYT</th>
                    <th scope="col">Stan</th>
                    <th scope="col">Kod błędu</th>
                    <th scope="col">Kolejne porażki</th>
                    <th scope="col">Następna próba</th>
                  </tr>
                </thead>
                <tbody>
                  {dashboard.failing_partitions.map((item) => (
                    <tr key={item.teryt}>
                      <td>{item.teryt}</td>
                      <td>{item.status === "blocked" ? "zablokowana (wada danych)" : "ponawiana"}</td>
                      <td>{item.error_code ?? "nie określono"}</td>
                      <td>{item.consecutive_failures}</td>
                      <td>{item.next_attempt_at ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>

          <section aria-label="Liczności">
            <h2>Liczności</h2>
            <p data-testid="counts">
              Akty w partycjach: {dashboard.counts.items_total}; pobrano: {formatBytes(dashboard.counts.bytes_total)}.
            </p>
          </section>

          <section aria-label="Alerty">
            <h2>Otwarte alerty</h2>
            {dashboard.alerts.length === 0 ? (
              <p>Brak otwartych alertów.</p>
            ) : (
              <ul>
                {dashboard.alerts.map((alert) => (
                  <li key={alert.key}>
                    {alert.key}: {alert.state} (wysłano {alert.emit_count}×)
                    {describeAlertDetail(alert.detail) ? ` — ${describeAlertDetail(alert.detail)}` : ""}
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section aria-label="Wydania">
            <h2>Wydania</h2>
            <p data-testid="active-release">
              Aktywne wydanie:{" "}
              {dashboard.active_release
                ? `#${dashboard.active_release.id} (${STAGE_LABELS[dashboard.active_release.stage]}, pokrycie ${dashboard.active_release.coverage_pct}%)`
                : "brak"}
              . Ostatnie wydanie:{" "}
              {dashboard.last_release
                ? `#${dashboard.last_release.id} — ${RELEASE_STATUS_LABELS[dashboard.last_release.status] ?? dashboard.last_release.status}`
                : "brak"}
              .
            </p>
            {dashboard.releases.length > 0 && (
              <table className="result-table">
                <caption>Historia wydań (nic nie jest kasowane)</caption>
                <thead>
                  <tr>
                    <th scope="col">#</th>
                    <th scope="col">Etap</th>
                    <th scope="col">Stan</th>
                    <th scope="col">Pokrycie</th>
                    <th scope="col">Kompletne</th>
                    <th scope="col">Uwagi</th>
                  </tr>
                </thead>
                <tbody>
                  {dashboard.releases.map((release) => (
                    <tr key={release.id}>
                      <td>{release.id}</td>
                      <td>{STAGE_LABELS[release.stage]}</td>
                      <td>{RELEASE_STATUS_LABELS[release.status] ?? release.status}</td>
                      <td>
                        {release.succeeded}/{release.expected} ({release.coverage_pct}%)
                      </td>
                      <td>{release.complete ? "tak" : "nie"}</td>
                      <td>{release.note ?? ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

            <fieldset disabled={busy}>
              <legend>Publikacja wydania</legend>
              <label>
                Etap
                <select value={stage} onChange={(event) => setStage(event.target.value)}>
                  <option value="pilot">pilotaż</option>
                  <option value="region">region</option>
                  <option value="national">kraj</option>
                </select>
              </label>
              <button
                type="button"
                className="secondary-button"
                onClick={() =>
                  void act(async () => {
                    const result = await publishRelease(adminKey, source, stage);
                    return result.active
                      ? `Wydanie #${result.manifest_id} aktywne (pokrycie ${result.coverage_pct}%).`
                      : `Wydanie #${result.manifest_id} zapisane jako niepełne (pokrycie ${result.coverage_pct}%) — aktywne wskazanie bez zmian.`;
                  })
                }
              >
                Publikuj wydanie
              </button>
            </fieldset>

            <fieldset disabled={busy || !dashboard.active_release}>
              <legend>Wycofanie aktywnego wydania</legend>
              <label>
                Powód
                <input value={reason} onChange={(event) => setReason(event.target.value)} />
              </label>
              {!confirmRollback ? (
                <button type="button" className="secondary-button" disabled={reason.trim().length < 3} onClick={() => setConfirmRollback(true)}>
                  Wycofaj…
                </button>
              ) : (
                <>
                  <span role="alert">Wskazanie wróci do poprzedniego kompletnego wydania. Potwierdzasz?</span>
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() =>
                      void act(async () => {
                        const result = await rollbackRelease(adminKey, source, reason.trim());
                        return `Aktywne jest teraz wydanie #${result.active_manifest_id}.`;
                      })
                    }
                  >
                    Tak, wycofaj
                  </button>
                  <button type="button" className="secondary-button" onClick={() => setConfirmRollback(false)}>
                    Anuluj
                  </button>
                </>
              )}
            </fieldset>
          </section>
        </div>
      )}
    </main>
  );
}
