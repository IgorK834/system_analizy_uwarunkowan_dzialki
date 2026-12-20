"use client";

import { use } from "react";

import { AnalysisWorkspace } from "@/components/AnalysisWorkspace";

/** Zapisana analiza z linku udostępnienia (#332): `/a/{id}?t=<token>`; token czyta hook po stronie przeglądarki. */
export default function SavedAnalysisPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const analysisId = /^[1-9][0-9]{0,17}$/.test(id) ? Number(id) : 0;
  return <AnalysisWorkspace savedAnalysisId={analysisId} />;
}
