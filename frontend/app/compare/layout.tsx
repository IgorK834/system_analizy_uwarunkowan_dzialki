import type { Metadata } from "next";
import type { ReactNode } from "react";

// Tokeny z linków są wpisywane w formularzu i nie trafiają do adresu; strona nie jest indeksowana, a `referrer`
// dubluje nagłówek `Referrer-Policy: no-referrer`.
export const metadata: Metadata = {
  title: "Porównanie działek",
  description: "Zestawienie dwóch lub trzech zapisanych, poglądowych analiz działek.",
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};

export default function CompareLayout({ children }: { children: ReactNode }) {
  return children;
}
