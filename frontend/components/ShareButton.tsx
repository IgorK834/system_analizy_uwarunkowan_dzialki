"use client";

import { useEffect, useRef, useState } from "react";

import { ApiError, createAnalysisLinks } from "@/lib/api";

export const SHARE_PATH_PREFIX = "/a/";

/** Adres udostępnienia: `/a/{id}?t=<token>` w tym samym źródle co aplikacja. */
export function buildShareUrl(origin: string, analysisId: number, token: string): string {
  return `${origin}${SHARE_PATH_PREFIX}${analysisId}?t=${encodeURIComponent(token)}`;
}

type ShareState =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "done"; url: string; copied: boolean; expiresAt: string }
  | { status: "error"; message: string };

function formatExpiry(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime())
    ? ""
    : date.toLocaleDateString("pl-PL", { day: "numeric", month: "long", year: "numeric" });
}

/**
 * „Udostępnij” (#332): wydaje podpisany, wygasający link (`POST /analyze/{id}/links`, `purpose=share`, do 30 dni
 * i nigdy dłużej niż token użytkownika) i kopiuje go do schowka. Gdy przeglądarka odmówi dostępu do schowka, link
 * jest pokazany w polu do ręcznego skopiowania. Kod QR pominięto (wymagałby nowej zależności).
 */
export function ShareButton({
  analysisId,
  accessToken,
}: {
  analysisId: number;
  accessToken: string;
}) {
  const [state, setState] = useState<ShareState>({ status: "idle" });
  const controllerRef = useRef<AbortController | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => () => controllerRef.current?.abort(), []);

  async function share() {
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    setState({ status: "loading" });
    try {
      const links = await createAnalysisLinks(analysisId, accessToken, {
        purpose: "share",
        signal: controller.signal,
      });
      if (controller.signal.aborted) return;
      const url = buildShareUrl(window.location.origin, analysisId, links.access_token);
      let copied = false;
      try {
        await navigator.clipboard.writeText(url);
        copied = true;
      } catch {
        copied = false;
      }
      if (controller.signal.aborted) return;
      setState({ status: "done", url, copied, expiresAt: links.expires_at });
    } catch (caught) {
      if (caught instanceof DOMException && caught.name === "AbortError") return;
      setState({
        status: "error",
        message:
          caught instanceof ApiError && caught.status === 403
            ? "Dostęp do tej analizy wygasł. Uruchom analizę ponownie, aby ją udostępnić."
            : caught instanceof Error
              ? caught.message
              : "Nie udało się utworzyć linku.",
      });
    }
  }

  useEffect(() => {
    if (state.status === "done" && !state.copied) inputRef.current?.select();
  }, [state]);

  const expiry = state.status === "done" ? formatExpiry(state.expiresAt) : "";

  return (
    <div className="share-control" data-testid="share-control">
      <button
        type="button"
        className="secondary-button share-button"
        onClick={() => void share()}
        disabled={state.status === "loading"}
      >
        {state.status === "loading" ? "Tworzenie linku…" : "Udostępnij"}
      </button>
      <div className="share-status" role="status" aria-live="polite">
        {state.status === "done" && (
          <>
            <p className="share-note">
              {state.copied ? "Link skopiowany do schowka." : "Skopiuj link poniżej."}
              {expiry && (
                <>
                  {" "}
                  Ważny do <span data-testid="share-expiry">{expiry}</span>.
                </>
              )}{" "}
              Każdy z linkiem może zobaczyć ten wynik i pobrać raport — nie wysyłaj go osobom, którym nie ufasz.
            </p>
            {!state.copied && (
              <input
                ref={inputRef}
                className="share-url"
                readOnly
                value={state.url}
                aria-label="Link do udostępnienia"
                onFocus={(event) => event.currentTarget.select()}
              />
            )}
          </>
        )}
      </div>
      {state.status === "error" && (
        <p className="share-error" role="alert">
          {state.message}
        </p>
      )}
    </div>
  );
}
