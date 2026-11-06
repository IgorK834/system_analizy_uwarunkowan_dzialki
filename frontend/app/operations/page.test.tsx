import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import OperationsPage from "@/app/operations/page";
import { buildDashboard } from "@/test/operationsFixtures";

function stubApi(handler: (url: string, init?: RequestInit) => Response | Promise<Response>) {
  const mock = vi.fn(async (url: string, init?: RequestInit) => handler(String(url), init));
  vi.stubGlobal("fetch", mock);
  return mock;
}

async function login(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText("Klucz administracyjny"), "klucz-ops");
  await user.click(screen.getByRole("button", { name: "Odśwież" }));
}

describe("OperationsPage", () => {
  beforeEach(() => {
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.example.test");
  });

  it("bez klucza nie pobiera niczego, a z kluczem pokazuje rzeczywiste pokrycie, świeżość i błędy", async () => {
    const api = stubApi(() => new Response(JSON.stringify(buildDashboard()), { status: 200 }));
    const user = userEvent.setup();
    render(<OperationsPage />);
    expect(screen.getByRole("button", { name: "Odśwież" })).toBeDisabled();
    expect(api).not.toHaveBeenCalled();
    await login(user);
    const dashboard = await screen.findByTestId("operations-dashboard");
    expect(within(dashboard).getByTestId("coverage-pct")).toHaveTextContent("90,0%");
    expect(dashboard).toHaveTextContent("9 z 10 partycji");
    expect(screen.getByTestId("freshness")).toHaveTextContent("Opóźnienie: 60 min");
    expect(screen.getByTestId("freshness")).toHaveTextContent("Dane w terminie");
    expect(screen.getByTestId("failed-runs")).toHaveTextContent("Łącznie nieudanych przebiegów: 4");
    expect(screen.getByText("qa_rejected: 1")).toBeInTheDocument();
    expect(screen.getByText("zablokowana (wada danych)")).toBeInTheDocument();
    expect(screen.getByTestId("counts")).toHaveTextContent("Akty w partycjach: 1200; pobrano: 5,0 MB");
    expect(screen.getByText(/import:pog_app:health: failing/)).toHaveTextContent(/pokrycie 1,08% z 462 partycji; partycje z błędem: 0/);
    expect(screen.getByTestId("active-release")).toHaveTextContent("#7 (pilotaż, pokrycie 100%)");
    expect(screen.getByTestId("active-release")).toHaveTextContent("#8 — niepełne (nieaktywne)");
  });

  it("brak dostępu pokazuje komunikat i nie wyświetla danych", async () => {
    stubApi(() => new Response("{}", { status: 403 }));
    const user = userEvent.setup();
    render(<OperationsPage />);
    await login(user);
    expect(await screen.findByRole("alert")).toHaveTextContent("Brak dostępu");
    expect(screen.queryByTestId("operations-dashboard")).not.toBeInTheDocument();
  });

  it("publikacja niepełnego wydania mówi, że aktywne wskazanie się nie zmieniło", async () => {
    const api = stubApi((url) =>
      url.endsWith("/publish")
        ? new Response(JSON.stringify({ manifest_id: 9, active: false, complete: false, coverage_pct: 90, status: "partial", note: null }), { status: 200 })
        : new Response(JSON.stringify(buildDashboard()), { status: 200 }),
    );
    const user = userEvent.setup();
    render(<OperationsPage />);
    await login(user);
    await screen.findByTestId("operations-dashboard");
    await user.click(screen.getByRole("button", { name: "Publikuj wydanie" }));
    expect(await screen.findByRole("status")).toHaveTextContent("zapisane jako niepełne (pokrycie 90%) — aktywne wskazanie bez zmian");
    const publishCall = api.mock.calls.find(([url]) => String(url).endsWith("/publish")) as unknown as [string, RequestInit];
    expect(JSON.parse(publishCall[1].body as string)).toMatchObject({ source: "pog_app", stage: "pilot" });
  });

  it("wycofanie wymaga powodu i drugiego potwierdzenia, a konflikt serwera jest pokazany", async () => {
    let rollbackCalls = 0;
    const api = stubApi((url) => {
      if (url.endsWith("/rollback")) {
        rollbackCalls += 1;
        return new Response(JSON.stringify({ detail: "Brak wcześniejszego kompletnego wydania, do którego można wrócić." }), { status: 409 });
      }
      return new Response(JSON.stringify(buildDashboard()), { status: 200 });
    });
    const user = userEvent.setup();
    render(<OperationsPage />);
    await login(user);
    await screen.findByTestId("operations-dashboard");
    const start = screen.getByRole("button", { name: "Wycofaj…" });
    expect(start).toBeDisabled(); // bez powodu
    await user.type(screen.getByLabelText("Powód"), "wadliwe wydanie");
    await user.click(start);
    expect(rollbackCalls).toBe(0); // dopiero potwierdzenie wysyła żądanie
    expect(screen.getByRole("alert")).toHaveTextContent("Potwierdzasz?");
    await user.click(screen.getByRole("button", { name: "Anuluj" }));
    expect(rollbackCalls).toBe(0);
    await user.click(screen.getByRole("button", { name: "Wycofaj…" }));
    await user.click(screen.getByRole("button", { name: "Tak, wycofaj" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Brak wcześniejszego kompletnego wydania"));
    expect(rollbackCalls).toBe(1);
    expect(api).toHaveBeenCalled();
  });

  it("dane nieświeże i pusty stan są nazwane wprost, a bez aktywnego wydania wycofanie jest zablokowane", async () => {
    stubApi(() =>
      new Response(
        JSON.stringify(buildDashboard({
          status_counts: {}, coverage: { succeeded: 0, expected: 0, pct: 0 }, active_release: null, last_release: null, releases: [],
          failing_partitions: [], alerts: [], failed_runs: { total: 0, partitions_failing: 0, top_errors: [] },
          freshness: { last_success_at: null, oldest_partition_success_at: null, lag_seconds: null, stale: true, refresh_interval_seconds: 86400 },
        })),
        { status: 200 },
      ),
    );
    const user = userEvent.setup();
    render(<OperationsPage />);
    await login(user);
    expect(await screen.findByText("brak partycji", { exact: false })).toBeInTheDocument();
    expect(screen.getByTestId("freshness")).toHaveTextContent("brak ukończonego importu");
    expect(screen.getByTestId("freshness")).toHaveTextContent("Dane nieświeże");
    expect(screen.getByText("Brak otwartych alertów.")).toBeInTheDocument();
    expect(screen.getByTestId("active-release")).toHaveTextContent("Aktywne wydanie: brak");
    expect(screen.getByRole("group", { name: "Wycofanie aktywnego wydania" })).toBeDisabled();
  });
});
