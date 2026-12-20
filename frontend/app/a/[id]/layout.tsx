import type { Metadata } from "next";
import type { ReactNode } from "react";

// Open Graph bez danych wrażliwych (#332): ogólny opis, bez identyfikatora działki, wyniku ani tokenu. Strona jest
// za tokenem, więc nie jest indeksowana; `referrer` dubluje nagłówek `Referrer-Policy: no-referrer`.
export const metadata: Metadata = {
  title: "Udostępniona analiza działki",
  description: "Zapisana, poglądowa analiza uwarunkowań przestrzennych działki.",
  robots: { index: false, follow: false },
  referrer: "no-referrer",
  openGraph: {
    type: "website",
    locale: "pl_PL",
    siteName: "Analiza uwarunkowań działki",
    title: "Udostępniona analiza działki",
    description: "Zapisana, poglądowa analiza uwarunkowań przestrzennych działki.",
  },
};

export default function SavedAnalysisLayout({ children }: { children: ReactNode }) {
  return children;
}
