import type { Metadata } from "next";
import type { ReactNode } from "react";

// Klucze obserwacji są w pamięci przeglądarki i nigdy w adresie; strona nie jest indeksowana.
export const metadata: Metadata = {
  title: "Obserwowane działki",
  description: "Lista zmian w obserwowanych działkach: plan miejscowy, POG, zagrożenia i kontekst.",
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};

export default function WatchLayout({ children }: { children: ReactNode }) {
  return children;
}
