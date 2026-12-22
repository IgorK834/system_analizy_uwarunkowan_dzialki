"use client";

import { useState } from "react";

import {
  AUDIT_DOCS_URL,
  AuditArchiveError,
  MAX_ARCHIVE_BYTES,
  type VerifyResult,
  readFileBytes,
  verifyAuditArchive,
} from "@/lib/verifyAudit";

type Outcome = { kind: "result"; fileName: string; result: VerifyResult } | { kind: "error"; message: string };

/**
 * Publiczny weryfikator paczki audytowej (#349): manifest i sumy SHA-256 sprawdzane w przeglądarce. Plik nie jest wysyłany
 * na serwer; zawartość paczki nie jest nigdy wykonywana ani wyświetlana jako HTML (nazwy plików trafiają do tekstu).
 */
export default function VerifyPage() {
  const [file, setFile] = useState<File | null>(null);
  const [packageSha, setPackageSha] = useState("");
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState<Outcome | null>(null);

  async function run() {
    if (!file) return;
    setBusy(true);
    setOutcome(null);
    try {
      const bytes = await readFileBytes(file);
      const result = await verifyAuditArchive(bytes, { expectedPackageSha256: packageSha });
      setOutcome({ kind: "result", fileName: file.name, result });
    } catch (exc) {
      setOutcome({
        kind: "error",
        message: exc instanceof AuditArchiveError ? exc.message : "Nie udało się odczytać pliku jako paczki audytowej.",
      });
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="app-shell verify-page">
      <header className="app-header">
        <div>
          <span className="eyebrow">Weryfikator</span>
          <h1>Weryfikacja paczki audytowej</h1>
        </div>
        <p>
          Sprawdza plik ZIP z paczką audytową względem jej manifestu i sum SHA-256.{" "}
          <strong>Plik nie jest wysyłany na serwer</strong> — cała weryfikacja odbywa się w tej przeglądarce.{" "}
          <a href={AUDIT_DOCS_URL} target="_blank" rel="noopener noreferrer">
            Dokumentacja paczki audytowej
          </a>
        </p>
        <p data-testid="verify-integrity-note">
          Zgodność dowodzi integralności (brak przypadkowego uszkodzenia), a nie autentyczności: paczka nie jest podpisana
          kryptograficznie, więc nie wykryje celowego fałszerstwa.
        </p>
      </header>

      <div className="verify-body">
        <form
          className="verify-form"
          onSubmit={(event) => {
            event.preventDefault();
            void run();
          }}
        >
          <label>
            Plik paczki (.zip, do {MAX_ARCHIVE_BYTES / 1024 / 1024} MiB)
            <input
              type="file"
              accept=".zip,application/zip"
              data-testid="verify-file"
              onChange={(event) => {
                setFile(event.target.files?.[0] ?? null);
                setOutcome(null);
              }}
            />
          </label>
          <label>
            Oczekiwana suma SHA-256 całej paczki (opcjonalnie, z nagłówka pobrania lub od nadawcy)
            <input
              value={packageSha}
              onChange={(event) => setPackageSha(event.target.value)}
              spellCheck={false}
              autoComplete="off"
              placeholder="64 znaki szesnastkowe"
              data-testid="verify-package-sha"
            />
          </label>
          <button type="submit" className="secondary-button" disabled={busy || !file}>
            {busy ? "Sprawdzanie…" : "Sprawdź paczkę"}
          </button>
        </form>

        {outcome?.kind === "error" && (
          <p role="alert" className="analysis-error" data-testid="verify-error">
            {outcome.message}
          </p>
        )}

        {outcome?.kind === "result" && <VerifyOutcome fileName={outcome.fileName} result={outcome.result} />}
      </div>
    </main>
  );
}

function VerifyOutcome({ fileName, result }: { fileName: string; result: VerifyResult }) {
  const ok = result.state === "ok";
  const files = [...new Set(result.problems.flatMap((problem) => (problem.file ? [problem.file] : [])))];
  return (
    <section aria-label="Wynik weryfikacji" className="verify-result" data-testid="verify-result" data-state={result.state}>
      <h2>{ok ? "Zgodna z manifestem" : "Niezgodna z manifestem"}</h2>
      <p role="status">
        {ok
          ? `Wszystkie ${result.fileCount} plików (${fileName}) zgadzają się z manifestem: rozmiar i SHA-256.`
          : `Wykryto ${result.problems.length} niezgodności w ${fileName}.`}
      </p>
      <p data-testid="verify-signed">
        {result.packageHashChecked
          ? result.problems.some((problem) => problem.code === "package_hash")
            ? "Suma całej paczki NIE zgadza się z podaną."
            : "Suma całej paczki zgadza się z podaną."
          : "Nie podano sumy całej paczki — zgodność z manifestem nie dowodzi, że paczka jest oryginałem (manifest i pliki mogły zostać podmienione razem)."}
      </p>
      <p>
        SHA-256 pliku: <code data-testid="verify-computed-sha">{result.packageSha256}</code>
      </p>
      {!ok && files.length > 0 && (
        <p data-testid="verify-files">
          Pliki z niezgodnościami:{" "}
          {files.map((name, index) => (
            <span key={name}>
              {index > 0 ? ", " : ""}
              <code>{name}</code>
            </span>
          ))}
        </p>
      )}
      {!ok && (
        <ul data-testid="verify-problems">
          {result.problems.map((problem, index) => (
            <li key={index}>{problem.message}</li>
          ))}
        </ul>
      )}
    </section>
  );
}
