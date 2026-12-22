import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api";
import * as watch from "@/lib/watch";

import WatchPage from "./page";

vi.mock("@/lib/watch", async () => {
  const actual = await vi.importActual<typeof import("@/lib/watch")>("@/lib/watch");
  return {
    ...actual,
    getWatch: vi.fn(),
    listWatchChanges: vi.fn(),
    requestWatchCheck: vi.fn(),
    updateWatch: vi.fn(),
    markWatchSeen: vi.fn(),
    deleteWatch: vi.fn(),
  };
});
const m = {
  get: vi.mocked(watch.getWatch),
  list: vi.mocked(watch.listWatchChanges),
  check: vi.mocked(watch.requestWatchCheck),
  update: vi.mocked(watch.updateWatch),
  seen: vi.mocked(watch.markWatchSeen),
  del: vi.mocked(watch.deleteWatch),
};

const info = {
  watch_id: "w1",
  parcel_identifier: "P1",
  label: "Dom",
  status: "active",
  paused_reason: null,
  interval_days: 7,
  created_at: "2026-12-01T10:00:00Z",
  expires_at: null,
  next_check_at: "2026-12-29T10:00:00Z",
  last_check_at: "2026-12-22T10:00:00Z",
  last_outcome: "unverified",
  last_summary: "Bez zmian w sprawdzonych sekcjach. Nie sprawdzono: MPZP.",
  last_unverified: [{ section: "mpzp", section_label: "Miejscowy plan (MPZP)", path: "", reason: "unavailable", side: "current" }],
  last_error_code: null,
  check_pending: false,
  unseen_changes: 1,
  consecutive_failures: 0,
  sections: ["mpzp"],
} as unknown as watch.WatchInfo;
const entry = {
  id: 3,
  created_at: "2026-12-22T10:00:00Z",
  trigger: "release",
  outcome: "changed",
  summary: "1 zmiana: Plan ogólny gminy (POG) (1).",
  change_count: 1,
  changes: [{ section: "pog", description: "Plan ogólny gminy (POG): wersje aktów POG: zmiana" }],
  unverified: [],
  established_sections: [],
  previous_analysis_id: 1,
  new_analysis_id: 2,
  error_code: null,
  seen: false,
} as unknown as watch.WatchChangeEntry;

function store() {
  window.localStorage.setItem(
    watch.WATCH_STORAGE_KEY,
    JSON.stringify([{ id: "w1", token: "dzw_t", parcelIdentifier: "P1", label: "Dom", createdAt: "2026-12-01T10:00:00Z" }]),
  );
}

beforeEach(() => {
  Object.values(m).forEach((mock) => mock.mockReset());
  window.localStorage.clear();
  m.get.mockResolvedValue(info);
  m.list.mockResolvedValue({ items: [entry], total: 1, limit: 10, offset: 0 });
});
afterEach(cleanup);

describe("/watch", () => {
  it("pokazuje pustą listę", async () => {
    render(<WatchPage />);
    expect(await screen.findByTestId("watch-empty")).toBeInTheDocument();
  });

  it("pokazuje stan, niesprawdzone sekcje osobno od zmian i dziennik z opisem zmiany", async () => {
    store();
    render(<WatchPage />);
    const card = await screen.findByTestId("watch-card");
    expect(within(card).getByRole("heading", { name: "Dom" })).toBeInTheDocument();
    expect(within(card).getByTestId("watch-unverified")).toHaveTextContent("Miejscowy plan (MPZP) (źródło niedostępne)");
    expect(within(card).getByTestId("watch-last")).toHaveTextContent("Bez zmian w sprawdzonych sekcjach");
    expect(within(card).getByTestId("watch-log")).toHaveTextContent("wersje aktów POG: zmiana");
    expect(m.get).toHaveBeenCalledWith("w1", "dzw_t");
  });

  it("zleca sprawdzenie, wstrzymuje, oznacza jako przeczytane i usuwa", async () => {
    store();
    m.check.mockResolvedValue({ status: "queued" });
    m.update.mockResolvedValue(info);
    m.seen.mockResolvedValue({ marked: 1 });
    m.del.mockResolvedValue(undefined);
    const user = userEvent.setup();
    render(<WatchPage />);
    await screen.findByTestId("watch-card");
    await user.click(screen.getByRole("button", { name: "Sprawdź teraz" }));
    expect(m.check).toHaveBeenCalledWith("w1", "dzw_t");
    expect(await screen.findByText("Sprawdzenie zlecone.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Wstrzymaj" }));
    expect(m.update).toHaveBeenCalledWith("w1", "dzw_t", { paused: true });
    await user.click(await screen.findByRole("button", { name: /Oznacz jako przeczytane/ }));
    expect(m.seen).toHaveBeenCalledWith("w1", "dzw_t");
    await user.click(await screen.findByRole("button", { name: "Usuń obserwację" }));
    await waitFor(() => expect(m.del).toHaveBeenCalled());
    expect(watch.loadStoredWatches()).toEqual([]);
  });

  it("wygasła obserwacja (403) pozwala usunąć wpis z listy; błąd operacji jest widoczny", async () => {
    store();
    m.get.mockRejectedValue(new ApiError(403, watch.WATCH_DENIED_MESSAGE, { code: "WATCH_ACCESS_DENIED" }));
    const user = userEvent.setup();
    render(<WatchPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("nie istnieje albo wygasła");
    await user.click(screen.getByRole("button", { name: "Usuń z listy" }));
    expect(await screen.findByTestId("watch-empty")).toBeInTheDocument();
  });

  it("błąd zlecenia sprawdzenia nie jest połykany", async () => {
    store();
    m.check.mockRejectedValue(new ApiError(429, "Za wcześnie na kolejne sprawdzenie."));
    const user = userEvent.setup();
    render(<WatchPage />);
    await screen.findByTestId("watch-card");
    await user.click(screen.getByRole("button", { name: "Sprawdź teraz" }));
    expect(await screen.findByText("Za wcześnie na kolejne sprawdzenie.")).toBeInTheDocument();
  });

  it("wstrzymana obserwacja ma przycisk Wznów", async () => {
    store();
    m.get.mockResolvedValue({ ...info, status: "paused", paused_reason: "repeated_failures", last_outcome: null, last_unverified: [], unseen_changes: 0 });
    m.list.mockResolvedValue({ items: [], total: 0, limit: 10, offset: 0 });
    render(<WatchPage />);
    expect(await screen.findByRole("button", { name: "Wznów" })).toBeInTheDocument();
    expect(screen.getByTestId("watch-state")).toHaveTextContent("nieudanych sprawdzeniach");
  });
});
