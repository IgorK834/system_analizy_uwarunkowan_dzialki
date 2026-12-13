"use client";

import { useId, useState, type ReactNode } from "react";

type CollapsibleSectionProps = {
  title: string;
  /** Domyślnie zwinięta; karta podsumowania jest jedyną sekcją rozwiniętą na starcie. */
  defaultOpen?: boolean;
  /** Poziom nagłówka sekcji; `none` — sam przycisk (przełącznik wewnątrz grupy, bez własnego nagłówka). */
  headingLevel?: 3 | 4 | "none";
  /** Krótki dopisek obok tytułu (np. liczba pozycji) — dostępny także dla czytnika ekranu. */
  hint?: string;
  testId?: string;
  children: ReactNode;
};

/**
 * Zwijana sekcja panelu wyniku (AU-301): przycisk z `aria-expanded` i `aria-controls` w nagłówku, treść w
 * elemencie `hidden`, gdy sekcja jest zwinięta. Przycisk jest natywnie dostępny z klawiatury (Tab, Enter, spacja).
 * Treść zostaje w drzewie React także po zwinięciu, więc stan wewnątrz (np. trwające pobieranie) nie ginie.
 */
export function CollapsibleSection({
  title,
  defaultOpen = false,
  headingLevel = 3,
  hint,
  testId,
  children,
}: CollapsibleSectionProps) {
  const [open, setOpen] = useState(defaultOpen);
  const uid = useId();
  const bodyId = `${uid}-body`;

  const toggle = (
    <button
      type="button"
      className="result-collapsible-toggle"
      aria-expanded={open}
      aria-controls={bodyId}
      onClick={() => setOpen((value) => !value)}
    >
      <span className="result-collapsible-mark" aria-hidden="true">
        {open ? "▾" : "▸"}
      </span>
      <span>{title}</span>
      {hint && <span className="result-collapsible-hint"> ({hint})</span>}
    </button>
  );

  return (
    <div className="result-collapsible" data-open={open ? "true" : "false"} data-testid={testId}>
      {headingLevel === 3 && <h3 className="result-collapsible-heading">{toggle}</h3>}
      {headingLevel === 4 && <h4 className="result-collapsible-heading">{toggle}</h4>}
      {headingLevel === "none" && toggle}
      <div id={bodyId} className="result-collapsible-body" hidden={!open}>
        {children}
      </div>
    </div>
  );
}
