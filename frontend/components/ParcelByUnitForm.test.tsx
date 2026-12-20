import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ParcelByUnitForm } from "@/components/ParcelByUnitForm";
import { ApiError, getUnitIndexStatus, listUnitObreby, searchUnits, verifyParcelByUnit } from "@/lib/api";
import type { ParcelByUnitResponse, UnitSearchItem } from "@/lib/types";

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    ...actual,
    getUnitIndexStatus: vi.fn(),
    searchUnits: vi.fn(),
    listUnitObreby: vi.fn(),
    verifyParcelByUnit: vi.fn(),
  };
});

const SOURCE = { source_id: "uldk", attribution: "ULDK, GUGiK" };
const gora: UnitSearchItem = {
  code: "141801_4",
  name: "Góra Kalwaria - miasto",
  county_name: "powiat piaseczyński",
  voivodeship_name: "mazowieckie",
  label: "Góra Kalwaria - miasto (powiat piaseczyński, mazowieckie)",
};
const goraRural: UnitSearchItem = { ...gora, code: "141801_5", name: "Góra Kalwaria - obszar wiejski" };
const obreby = [
  { code: "141801_4.0701", number: "0701", name: "07-01", label: "0701" },
  { code: "141801_4.0702", number: "0702", name: "07-02", label: "0702" },
];

function found(overrides: Partial<ParcelByUnitResponse> = {}): ParcelByUnitResponse {
  return {
    status: "available",
    parcel_identifier: "141801_4.0701.23/8",
    teryt: "1418014",
    obreb: obreby[0],
    suggestions: [],
    suggestions_complete: true,
    unit_index_checked: true,
    source: SOURCE,
    ...overrides,
  };
}

async function pickGmina(user: ReturnType<typeof userEvent.setup>, text = "Góra") {
  await user.type(screen.getByRole("combobox", { name: "Gmina" }), text);
  await user.click(await screen.findByRole("option", { name: /miasto/ }));
}

describe("ParcelByUnitForm", () => {
  beforeEach(() => {
    vi.mocked(getUnitIndexStatus).mockReset().mockResolvedValue({
      ready: true,
      imported_at: "2026-12-20T20:00:00+00:00",
      source_version: "2025-01-14",
      counts: { unit: 3227 },
      source: SOURCE,
    });
    vi.mocked(searchUnits).mockReset().mockResolvedValue({ query: "Góra", results: [gora, goraRural], total_returned: 2 });
    vi.mocked(listUnitObreby).mockReset().mockResolvedValue({ unit_code: "141801_4", obreby, total_returned: 2 });
    vi.mocked(verifyParcelByUnit).mockReset().mockResolvedValue(found());
  });

  it("Góra Kalwaria → 0701 → 23/8 kończy się analizą działki 141801_4.0701.23/8", async () => {
    const user = userEvent.setup();
    const onAnalyze = vi.fn();
    render(<ParcelByUnitForm loading={false} onAnalyze={onAnalyze} />);

    await pickGmina(user);
    expect(listUnitObreby).toHaveBeenCalledWith("141801_4");
    await user.selectOptions(await screen.findByRole("combobox", { name: "Obręb" }), "141801_4.0701");
    await user.type(screen.getByLabelText("Numer działki"), "23/8");
    await user.click(screen.getByRole("button", { name: "Analizuj działkę" }));

    await waitFor(() => expect(onAnalyze).toHaveBeenCalledTimes(1));
    expect(verifyParcelByUnit).toHaveBeenCalledWith("141801_4.0701", "23/8");
    expect(onAnalyze).toHaveBeenCalledWith({ method: "parcel_id", parcel_identifier: "141801_4.0701.23/8" });
  });

  it("nie analizuje, dopóki ULDK nie potwierdzi numeru; brak działki podpowiada istniejące numery", async () => {
    const user = userEvent.setup();
    const onAnalyze = vi.fn();
    vi.mocked(verifyParcelByUnit).mockResolvedValue(
      found({ status: "no_match", parcel_identifier: "141801_4.0701.23/12", suggestions: ["23/11", "23/10"] }),
    );
    render(<ParcelByUnitForm loading={false} onAnalyze={onAnalyze} />);

    await pickGmina(user);
    await user.selectOptions(await screen.findByRole("combobox", { name: "Obręb" }), "141801_4.0701");
    await user.type(screen.getByLabelText("Numer działki"), "23/12");
    await user.click(screen.getByRole("button", { name: "Analizuj działkę" }));

    const alert = await screen.findByTestId("unit-no-match");
    expect(alert).toHaveAttribute("role", "alert");
    expect(alert).toHaveTextContent("Nie znaleziono działki 23/12 w obrębie 0701");
    expect(onAnalyze).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "23/11" }));
    expect(screen.getByLabelText("Numer działki")).toHaveValue("23/11");
    expect(screen.queryByTestId("unit-no-match")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Numer działki")).toHaveFocus();
  });

  it("brak działki bez sprawdzonych sąsiadów mówi o opóźnieniu usługi, nie o braku sąsiednich numerów", async () => {
    const user = userEvent.setup();
    vi.mocked(verifyParcelByUnit).mockResolvedValue(found({ status: "no_match", suggestions: [], suggestions_complete: false }));
    render(<ParcelByUnitForm loading={false} onAnalyze={vi.fn()} />);
    await pickGmina(user);
    await user.selectOptions(await screen.findByRole("combobox", { name: "Obręb" }), "141801_4.0701");
    await user.type(screen.getByLabelText("Numer działki"), "5");
    await user.click(screen.getByRole("button", { name: "Analizuj działkę" }));
    expect(await screen.findByText(/Nie udało się sprawdzić numerów z sąsiedztwa/)).toBeVisible();
  });

  it("awaria ULDK (503) jest błędem, a nie informacją o braku działki", async () => {
    const user = userEvent.setup();
    const onAnalyze = vi.fn();
    vi.mocked(verifyParcelByUnit).mockRejectedValue(new ApiError(503, "Usługa analizy jest chwilowo niedostępna."));
    render(<ParcelByUnitForm loading={false} onAnalyze={onAnalyze} />);
    await pickGmina(user);
    await user.selectOptions(await screen.findByRole("combobox", { name: "Obręb" }), "141801_4.0701");
    await user.type(screen.getByLabelText("Numer działki"), "23/8");
    await user.click(screen.getByRole("button", { name: "Analizuj działkę" }));
    expect(await screen.findByText(/chwilowo niedostępna/)).toBeVisible();
    expect(screen.queryByTestId("unit-no-match")).not.toBeInTheDocument();
    expect(onAnalyze).not.toHaveBeenCalled();
  });

  it("obsługuje całą ścieżkę z klawiatury: strzałki i Enter na liście gmin, Escape ją zamyka", async () => {
    const user = userEvent.setup();
    render(<ParcelByUnitForm loading={false} onAnalyze={vi.fn()} />);
    const input = screen.getByRole("combobox", { name: "Gmina" });

    await user.type(input, "Góra");
    expect(await screen.findByRole("listbox", { name: "Podpowiedzi gmin" })).toBeVisible();
    expect(input).toHaveAttribute("aria-expanded", "true");
    await user.keyboard("{ArrowDown}");
    expect(input).toHaveAttribute("aria-activedescendant", expect.stringMatching(/-unit-0$/));
    expect(screen.getAllByRole("option")[0]).toHaveAttribute("aria-selected", "true");
    await user.keyboard("{ArrowDown}{ArrowUp}{ArrowUp}");
    expect(screen.getAllByRole("option")[1]).toHaveAttribute("aria-selected", "true");
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(input).toHaveAttribute("aria-expanded", "false");

    await user.clear(input);
    await user.type(input, "Góra");
    await screen.findByRole("listbox");
    await user.keyboard("{ArrowDown}{Enter}");
    expect(input).toHaveValue(gora.label);
    await waitFor(() => expect(listUnitObreby).toHaveBeenCalledWith("141801_4"));
    const select = await screen.findByRole("combobox", { name: "Obręb" });
    await waitFor(() => expect(select).toBeEnabled());
    await user.tab();
    expect(select).toHaveFocus(); // kolejny punkt Tab po gminie to obręb (natywny select: strzałki działają w przeglądarce)
    await user.selectOptions(select, "141801_4.0701");
    await user.tab();
    expect(screen.getByLabelText("Numer działki")).toHaveFocus();
  });

  it("pole numeru ma etykietę, podpowiedź i komunikat błędu powiązane przez aria-describedby", async () => {
    const user = userEvent.setup();
    render(<ParcelByUnitForm loading={false} onAnalyze={vi.fn()} />);
    await pickGmina(user);
    await user.selectOptions(await screen.findByRole("combobox", { name: "Obręb" }), "141801_4.0701");
    const number = screen.getByLabelText("Numer działki");
    expect(number).toHaveAccessibleDescription(/Numer jak w ewidencji gruntów/);
    await user.type(number, "abc");
    await user.click(screen.getByRole("button", { name: "Analizuj działkę" }));
    expect(number).toHaveAttribute("aria-invalid", "true");
    expect(number).toHaveAccessibleDescription("Wpisz numer działki, np. 23 albo 23/8.");
    expect(screen.getByRole("alert")).toHaveTextContent("Wpisz numer działki");
    expect(verifyParcelByUnit).not.toHaveBeenCalled();
    expect(number).toHaveFocus();
  });

  it("wymaga wyboru gminy z listy i obrębu przed sprawdzeniem", async () => {
    const user = userEvent.setup();
    render(<ParcelByUnitForm loading={false} onAnalyze={vi.fn()} />);
    await user.type(screen.getByLabelText("Numer działki"), "23/8");
    await user.click(screen.getByRole("button", { name: "Analizuj działkę" }));
    expect(await screen.findByText("Wybierz gminę z listy podpowiedzi.")).toBeVisible();
    expect(screen.getByRole("combobox", { name: "Gmina" })).toHaveFocus();

    await pickGmina(user);
    await user.click(screen.getByRole("button", { name: "Analizuj działkę" }));
    expect(await screen.findByText("Wybierz obręb.")).toBeVisible();
    expect(verifyParcelByUnit).not.toHaveBeenCalled();
  });

  it("zmiana tekstu gminy po wyborze czyści obręby; jedyny obręb jest wybierany automatycznie", async () => {
    const user = userEvent.setup();
    vi.mocked(listUnitObreby).mockResolvedValue({ unit_code: "141801_4", obreby: [obreby[0]], total_returned: 1 });
    render(<ParcelByUnitForm loading={false} onAnalyze={vi.fn()} />);
    await pickGmina(user);
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Obręb" })).toHaveValue("141801_4.0701"));
    await user.type(screen.getByRole("combobox", { name: "Gmina" }), "x");
    expect(screen.getByRole("combobox", { name: "Obręb" })).toBeDisabled();
    expect(screen.getByRole("combobox", { name: "Obręb" })).toHaveValue("");
  });

  it("nieznana gmina i błąd wyszukiwania dają czytelne komunikaty", async () => {
    const user = userEvent.setup();
    vi.mocked(searchUnits).mockResolvedValueOnce({ query: "Zzz", results: [], total_returned: 0 });
    render(<ParcelByUnitForm loading={false} onAnalyze={vi.fn()} />);
    await user.type(screen.getByRole("combobox", { name: "Gmina" }), "Zzz");
    expect(await screen.findByText(/Nie znaleziono takiej gminy/)).toBeVisible();

    vi.mocked(searchUnits).mockRejectedValueOnce(new ApiError(503, "Rejestr niedostępny."));
    await user.type(screen.getByRole("combobox", { name: "Gmina" }), "a");
    expect(await screen.findByRole("alert")).toHaveTextContent("Rejestr niedostępny.");
  });

  it("błąd listy obrębów jest zgłaszany i nie odblokowuje wyboru", async () => {
    const user = userEvent.setup();
    vi.mocked(listUnitObreby).mockRejectedValue(new ApiError(404, "Nie znaleziono jednostki."));
    render(<ParcelByUnitForm loading={false} onAnalyze={vi.fn()} />);
    await pickGmina(user);
    expect(await screen.findByText(/Nie znaleziono jednostki/)).toBeVisible();
    expect(screen.getByRole("combobox", { name: "Obręb" })).toBeDisabled();
  });

  it("pusty rejestr kieruje do identyfikatora działki zamiast pokazywać martwy formularz", async () => {
    vi.mocked(getUnitIndexStatus).mockResolvedValue({ ready: false, imported_at: null, source_version: null, counts: {}, source: SOURCE });
    render(<ParcelByUnitForm loading={false} onAnalyze={vi.fn()} />);
    expect(await screen.findByText(/Rejestr gmin i obrębów nie został jeszcze zaimportowany/)).toBeVisible();
    expect(screen.queryByRole("combobox", { name: "Gmina" })).not.toBeInTheDocument();
  });

  it("awaria statusu nie blokuje formularza", async () => {
    vi.mocked(getUnitIndexStatus).mockRejectedValue(new Error("offline"));
    render(<ParcelByUnitForm loading={false} onAnalyze={vi.fn()} />);
    expect(await screen.findByRole("combobox", { name: "Gmina" })).toBeEnabled();
  });

  it("zgłasza rodzicowi otwarcie listy i zamyka ją kliknięciem poza formularzem", async () => {
    const user = userEvent.setup();
    const onSuggestingChange = vi.fn();
    render(
      <div>
        <ParcelByUnitForm loading={false} onAnalyze={vi.fn()} onSuggestingChange={onSuggestingChange} />
        <button type="button">Poza</button>
      </div>,
    );
    await user.type(screen.getByRole("combobox", { name: "Gmina" }), "Góra");
    await screen.findByRole("listbox");
    expect(onSuggestingChange).toHaveBeenLastCalledWith(true);
    await user.click(screen.getByRole("button", { name: "Poza" }));
    await waitFor(() => expect(screen.queryByRole("listbox")).not.toBeInTheDocument());
    expect(onSuggestingChange).toHaveBeenLastCalledWith(false);
  });

  it("blokuje pola podczas trwającej analizy", async () => {
    render(<ParcelByUnitForm loading onAnalyze={vi.fn()} />);
    expect(screen.getByRole("combobox", { name: "Gmina" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Analizuję…" })).toBeDisabled();
  });
});
