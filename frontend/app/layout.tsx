import type { Metadata } from "next";
import type { ReactNode } from "react";

import "./globals.css";

export const metadata: Metadata = {
  title: "Analiza uwarunkowań działki",
  description: "Poglądowa analiza uwarunkowań przestrzennych działki.",
  // #332: Open Graph wyłącznie z ogólnym opisem aplikacji — bez danych działki.
  openGraph: {
    type: "website",
    locale: "pl_PL",
    siteName: "Analiza uwarunkowań działki",
    title: "Analiza uwarunkowań działki",
    description: "Poglądowa analiza uwarunkowań przestrzennych działki.",
  },
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="pl">
      <body>{children}</body>
    </html>
  );
}
