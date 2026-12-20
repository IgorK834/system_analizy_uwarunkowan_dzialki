import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { AnalysisProgress } from "@/components/AnalysisProgress";
import type { AnalysisJobStatus } from "@/lib/types";

function job(overrides: Partial<AnalysisJobStatus> = {}): AnalysisJobStatus {
  return {
    job_id: "0b6f3a4e-2f4d-4c6e-9e0a-5d3f4a1b2c3d",
    status: "running",
    sections: [
      { key: "parcel", label: "Działka i geometria", status: "done", started_at: null, finished_at: null },
      { key: "environment", label: "Uzbrojenie, ryzyka i rzeźba terenu", status: "running", started_at: null, finished_at: null },
      { key: "mpzp", label: "Miejscowy plan (MPZP)", status: "pending", started_at: null, finished_at: null },
      { key: "pog", label: "Plan ogólny gminy (POG)", status: "failed", started_at: null, finished_at: null },
      { key: "finalize", label: "Ocena jakości i zapis", status: "cancelled", started_at: null, finished_at: null },
    ],
    partial_results: {},
    version: 2,
    analysis_id: null,
    result: null,
    error: null,
    cancel_requested: false,
    attempts: 1,
    created_at: "2026-12-20T12:00:00Z",
    started_at: null,
    first_section_at: null,
    finished_at: null,
    ...overrides,
  };
}

describe("AnalysisProgress", () => {
  it("bez postępu pokazuje sam komunikat o trwającej analizie", () => {
    render(<AnalysisProgress progress={null} />);

    expect(screen.getByRole("status")).toHaveTextContent("Trwa analiza działki…");
    expect(screen.queryByRole("list")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Anuluj" })).not.toBeInTheDocument();
  });

  it("pokazuje status każdej sekcji tekstem, nie tylko znakiem", () => {
    render(<AnalysisProgress progress={job()} />);

    const items = within(screen.getByRole("list", { name: "Postęp analizy" })).getAllByRole("listitem");
    expect(items.map((item) => item.getAttribute("data-status"))).toEqual([
      "done",
      "running",
      "pending",
      "failed",
      "cancelled",
    ]);
    expect(items[0]).toHaveTextContent("Działka i geometriagotowe");
    expect(items[1]).toHaveTextContent("w toku");
    expect(items[2]).toHaveTextContent("oczekuje");
    expect(items[3]).toHaveTextContent("błąd");
    expect(items[4]).toHaveTextContent("anulowano");
  });

  it("w kolejce informuje, że analiza czeka", () => {
    render(<AnalysisProgress progress={job({ status: "queued" })} />);

    expect(screen.getByRole("status")).toHaveTextContent("Analiza czeka w kolejce…");
  });

  it("pokazuje działkę z wyniku cząstkowego jeszcze przed końcem analizy", () => {
    render(
      <AnalysisProgress
        progress={job({
          partial_results: {
            parcel: { parcel: { parcel_identifier: "146510_8.0502.1/3", metrics: { area_sqm: 1234.4 } } },
          },
        })}
      />,
    );

    expect(screen.getByText(/Działka 146510_8\.0502\.1\/3 · 1\s?234 m²/)).toBeInTheDocument();
  });

  it("pokazuje sam identyfikator, gdy brak powierzchni, i nic, gdy brak działki", () => {
    const { rerender } = render(
      <AnalysisProgress progress={job({ partial_results: { parcel: { parcel: { parcel_identifier: "X1" } } } })} />,
    );
    expect(screen.getByText("Działka X1")).toBeInTheDocument();

    rerender(<AnalysisProgress progress={job({ partial_results: { parcel: { parcel: {} } } })} />);
    expect(screen.queryByText(/^Działka /, { selector: "p" })).not.toBeInTheDocument();
  });

  it("przycisk Anuluj wywołuje onCancel", async () => {
    const onCancel = vi.fn();
    render(<AnalysisProgress progress={job()} onCancel={onCancel} />);

    await userEvent.click(screen.getByRole("button", { name: "Anuluj" }));

    expect(onCancel).toHaveBeenCalledTimes(1);
  });
});
