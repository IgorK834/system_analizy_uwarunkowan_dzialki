"use client";

import { useEffect, useId, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";

export type SheetState = "collapsed" | "half" | "full";

export type BottomSheetProps = {
  /** Nazwa arkusza (tekst uchwytu i nazwa regionu dla czytnika ekranu). */
  title: string;
  /** Krótki opis widoczny w stanie zwiniętym (np. identyfikator działki). */
  summary?: string;
  state: SheetState;
  onStateChange: (state: SheetState) => void;
  /** Gdy podane, arkusz ma przycisk „Zamknij”, a Escape w stanie połowy go zamyka (arkusz warstw). */
  onClose?: () => void;
  closeLabel?: string;
  /** Arkusz zamknięty — zostaje w drzewie React, więc stan wewnątrz nie ginie. */
  hidden?: boolean;
  /** Arkusz przykryty innym: niewidoczny i niedostępny z klawiatury, ale z zachowanym stanem i przewinięciem. */
  suppressed?: boolean;
  /** Po otwarciu przenosi fokus na uchwyt (arkusz otwarty przez użytkownika). */
  focusOnOpen?: boolean;
  className?: string;
  children: ReactNode;
};

const STEPS: SheetState[] = ["collapsed", "half", "full"];
const DRAG_THRESHOLD_PX = 28;

const STATE_LABELS: Record<SheetState, string> = {
  collapsed: "zwinięty",
  half: "do połowy ekranu",
  full: "na całą wysokość",
};

function step(state: SheetState, direction: 1 | -1): SheetState {
  const index = STEPS.indexOf(state) + direction;
  return STEPS[Math.min(STEPS.length - 1, Math.max(0, index))];
}

/**
 * Arkusz dolny układu mobilnego (AU-307): trzy stany (zwinięty / połowa / pełny). To nie jest okno modalne — mapa
 * nad arkuszem pozostaje używalna — więc jest zwykłym regionem (`section` z nazwą), a nie `dialog`.
 *
 * Dostępność: uchwyt to natywny przycisk (`aria-expanded`, `aria-controls`), który zwija/rozwija arkusz (Enter,
 * spacja, dotyk); strzałki góra/dół zmieniają stan o jeden stopień, Escape cofa o jeden stopień (z połowy zamyka arkusz
 * z `onClose`). Osobny przycisk przełącza połowę i pełną wysokość. Zwinięta treść jest `inert`, więc nie przyjmuje fokusu
 * ani nie jest czytana. Zmiana stanu jest ogłaszana w regionie `role="status"`. Przeciągnięcie uchwytu w górę/dół
 * zmienia stan o jeden stopień (przyciągnięcie po puszczeniu). Cele dotykowe mają co najmniej 44 px.
 */
export function BottomSheet({
  title,
  summary,
  state,
  onStateChange,
  onClose,
  closeLabel = "Zamknij",
  hidden = false,
  suppressed = false,
  focusOnOpen = false,
  className,
  children,
}: BottomSheetProps) {
  const uid = useId();
  const bodyId = `${uid}-body`;
  const handleRef = useRef<HTMLButtonElement | null>(null);
  const dragStartY = useRef<number | null>(null);
  const dragged = useRef(false);
  const [announcement, setAnnouncement] = useState("");
  const firstRender = useRef(true);

  useEffect(() => {
    if (firstRender.current) {
      firstRender.current = false;
      return;
    }
    setAnnouncement(`${title}: arkusz ${STATE_LABELS[state]}`);
  }, [state, title]);

  useEffect(() => {
    if (focusOnOpen && !hidden) handleRef.current?.focus();
  }, [focusOnOpen, hidden]);

  const collapsed = state === "collapsed";

  const handleKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    if (event.key === "ArrowUp") {
      event.preventDefault();
      onStateChange(step(state, 1));
    } else if (event.key === "ArrowDown") {
      event.preventDefault();
      onStateChange(step(state, -1));
    }
  };

  const handleSectionKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    if (event.key !== "Escape" || event.defaultPrevented) return;
    if (state === "full") {
      event.stopPropagation();
      onStateChange("half");
      handleRef.current?.focus();
    } else if (state === "half") {
      event.stopPropagation();
      if (onClose) onClose();
      else {
        onStateChange("collapsed");
        handleRef.current?.focus();
      }
    }
  };

  const handlePointerDown = (event: PointerEvent<HTMLButtonElement>) => {
    dragStartY.current = event.clientY;
    dragged.current = false;
    // Mysz (i pióro) nie ma niejawnego przechwytywania jak dotyk: bez tego puszczenie poza uchwytem zgubiłoby gest.
    event.currentTarget.setPointerCapture?.(event.pointerId);
  };

  const handlePointerUp = (event: PointerEvent<HTMLButtonElement>) => {
    const start = dragStartY.current;
    dragStartY.current = null;
    if (start === null) return;
    const delta = start - event.clientY;
    if (Math.abs(delta) >= DRAG_THRESHOLD_PX) {
      dragged.current = true;
      onStateChange(step(state, delta > 0 ? 1 : -1));
    }
  };

  const handleClick = () => {
    if (dragged.current) {
      dragged.current = false;
      return;
    }
    onStateChange(collapsed ? "half" : "collapsed");
  };

  return (
    // Escape z wnętrza arkusza cofa go o jeden stopień; sekcja nie jest kontrolką — działanie wykonują przyciski wewnątrz.
    // eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions
    <section
      className={className ? `bottom-sheet ${className}` : "bottom-sheet"}
      data-state={state}
      aria-label={title}
      hidden={hidden}
      inert={suppressed || undefined}
      data-suppressed={suppressed || undefined}
      onKeyDown={handleSectionKeyDown}
    >
      <div className="bottom-sheet-header">
        <button
          ref={handleRef}
          type="button"
          className="bottom-sheet-handle"
          aria-expanded={!collapsed}
          aria-controls={bodyId}
          aria-label={`${collapsed ? "Rozwiń" : "Zwiń"} arkusz: ${title}`}
          onClick={handleClick}
          onKeyDown={handleKeyDown}
          onPointerDown={handlePointerDown}
          onPointerUp={handlePointerUp}
          onPointerCancel={() => {
            dragStartY.current = null;
          }}
        >
          <span className="bottom-sheet-grabber" aria-hidden="true" />
          <span className="bottom-sheet-title" aria-hidden="true">
            {title}
          </span>
          {summary && (
            <span className="bottom-sheet-summary" aria-hidden="true">
              {summary}
            </span>
          )}
        </button>
        {!collapsed && (
          <button
            type="button"
            className="bottom-sheet-action"
            aria-label={state === "full" ? "Zmniejsz arkusz do połowy ekranu" : "Rozwiń arkusz na całą wysokość"}
            onClick={() => onStateChange(state === "full" ? "half" : "full")}
          >
            <span aria-hidden="true">{state === "full" ? "▾" : "▴"}</span>
          </button>
        )}
        {onClose && (
          <button type="button" className="bottom-sheet-action" aria-label={closeLabel} onClick={onClose}>
            <span aria-hidden="true">×</span>
          </button>
        )}
      </div>
      <div id={bodyId} className="bottom-sheet-body" inert={collapsed || undefined}>
        {children}
      </div>
      <div className="visually-hidden" role="status">
        {announcement}
      </div>
    </section>
  );
}
