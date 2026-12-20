import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type * as maplibregl from "maplibre-gl";

import { SearchPanel } from "@/components/SearchPanel";
import { ApiError, getAddressIndexStatus, getUnitIndexStatus, searchAddresses, searchUnits } from "@/lib/api";
import type { AddressSearchResult } from "@/lib/types";

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return { ...actual, searchAddresses: vi.fn(), getAddressIndexStatus: vi.fn(), getUnitIndexStatus: vi.fn(), searchUnits: vi.fn() };
});

const searchAddressesMock = vi.mocked(searchAddresses);
const warsawResult: AddressSearchResult = {
  id: "hash:abc123def456",
  label: "Warszawa, Marszałkowska 1",
  match_ranges: [],
  point: { type: "Point", coordinates: [21.012, 52.23] },
  address_parts: {
    country: "Polska",
    voivodeship: null,
    county: null,
    municipality: null,
    city: "Warszawa",
    street: "Marszałkowska",
    house_number: "1",
  },
  result_type: "house_number",
  confidence: 0.9,
  source: { source_id: "emuia_uug", attribution: "GUGiK / EMUiA" },
};

describe("SearchPanel", () => {
  beforeEach(() => {
    vi.mocked(getUnitIndexStatus).mockReset().mockResolvedValue({
      ready: true, imported_at: null, source_version: null, counts: {}, source: { source_id: "prg_admin_units", attribution: "PRG" },
    });
    vi.mocked(getAddressIndexStatus).mockReset().mockResolvedValue({ ready: true, entry_count: 100, release_id: 1 });
    searchAddressesMock.mockReset();
    searchAddressesMock.mockResolvedValue({
      query: "Warszawa",
      results: [warsawResult],
      total_returned: 1,
    });
  });

  it("informuje o ograniczeniu przy pustym indeksie", async () => {
    vi.mocked(getAddressIndexStatus).mockResolvedValue({ ready: false, entry_count: 0, release_id: null });
    render(<SearchPanel loading={false} onAnalyze={vi.fn()} />);
    await userEvent.click(screen.getByRole("tab", { name: "Adres" }));
    expect(await screen.findByText("Wyszukiwanie ograniczone: indeks adresowy niezaimportowany")).toBeVisible();
  });

  it("awaria statusu nie oznacza pustego indeksu i nie blokuje sugestii", async () => {
    vi.mocked(getAddressIndexStatus).mockRejectedValue(new Error("offline"));
    render(<SearchPanel loading={false} onAnalyze={vi.fn()} />);
    await userEvent.click(screen.getByRole("tab", { name: "Adres" }));
    await userEvent.type(screen.getByLabelText("Adres"), "Warszawa");
    expect(await screen.findByRole("option", { name: /Marszałkowska 1/ })).toBeVisible();
    expect(screen.queryByText(/Wyszukiwanie ograniczone/)).not.toBeInTheDocument();
  });

  it("domyślnie pokazuje instrukcję wyboru punktu z mapy", () => {
    render(<SearchPanel loading={false} onAnalyze={vi.fn()} />);

    expect(screen.getByRole("tab", { name: "Mapa" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(screen.getByText(/Kliknij wybrane miejsce na mapie/)).toBeVisible();
  });

  it("pobiera sugestie po debounce, ale nie analizuje podczas wpisywania", async () => {
    const user = userEvent.setup();
    const onAnalyze = vi.fn();
    render(<SearchPanel loading={false} onAnalyze={onAnalyze} />);

    await user.click(screen.getByRole("tab", { name: "Adres" }));
    await user.type(screen.getByLabelText("Adres"), "Warszawa");

    expect(onAnalyze).not.toHaveBeenCalled();
    await waitFor(() =>
      expect(searchAddressesMock).toHaveBeenCalledWith(
        "Warszawa",
        expect.objectContaining({ signal: expect.any(AbortSignal) }),
      ),
    );
    expect(await screen.findByRole("option", { name: /Marszałkowska 1/ })).toHaveTextContent(
      "Adres",
    );
    expect(onAnalyze).not.toHaveBeenCalled();

    await user.click(screen.getByRole("option", { name: /Marszałkowska 1/ }));
    expect(onAnalyze).toHaveBeenCalledWith({
      method: "address",
      query: warsawResult.label,
      selected_lon: 21.012,
      selected_lat: 52.23,
      selected_result_id: warsawResult.id,
    });
    expect(onAnalyze).toHaveBeenCalledOnce();
  });

  it("pozwala wybrać sugestię strzałką i Enterem", async () => {
    const user = userEvent.setup();
    const onAnalyze = vi.fn();
    render(<SearchPanel loading={false} onAnalyze={onAnalyze} />);

    await user.click(screen.getByRole("tab", { name: "Adres" }));
    const input = screen.getByLabelText("Adres");
    await user.type(input, "Warszawa");
    await screen.findByRole("option", { name: /Marszałkowska 1/ });
    await user.type(input, "{ArrowDown}{Enter}");

    expect(onAnalyze).toHaveBeenCalledWith({
      method: "address",
      query: warsawResult.label,
      selected_lon: 21.012,
      selected_lat: 52.23,
      selected_result_id: warsawResult.id,
    });
  });

  it("nie odpytuje API dla zbyt krótkiego adresu i pokazuje błąd sugestii", async () => {
    const user = userEvent.setup();
    render(<SearchPanel loading={false} onAnalyze={vi.fn()} />);

    await user.click(screen.getByRole("tab", { name: "Adres" }));
    const input = screen.getByLabelText("Adres");
    await user.type(input, "Wa");
    await new Promise((resolve) => window.setTimeout(resolve, 330));
    expect(searchAddressesMock).not.toHaveBeenCalled();

    searchAddressesMock.mockRejectedValueOnce(
      new ApiError(503, "Geokodowanie jest niedostępne"),
    );
    await user.type(input, "r");
    expect(await screen.findByText("Geokodowanie jest niedostępne")).toBeVisible();
  });

  it("pokazuje pomocny komunikat, gdy źródło nie zwróci sugestii", async () => {
    searchAddressesMock.mockResolvedValueOnce({
      query: "Odysei 51",
      results: [],
      total_returned: 0,
    });
    const user = userEvent.setup();
    render(<SearchPanel loading={false} onAnalyze={vi.fn()} />);

    await user.click(screen.getByRole("tab", { name: "Adres" }));
    await user.type(screen.getByLabelText("Adres"), "Odysei 51");

    expect(
      await screen.findByText(/Brak podpowiedzi/),
    ).toHaveTextContent("zawęzić wyszukiwanie");
  });

  it("po wyborze miejscowości pozwala dopisać ulicę bez uruchamiania analizy", async () => {
    const cityResult: AddressSearchResult = {
      ...warsawResult,
      id: "prg_address_dictionary:city-warszawa",
      label: "Warszawa",
      address_parts: {
        ...warsawResult.address_parts,
        street: null,
        house_number: null,
      },
      result_type: "city",
    };
    searchAddressesMock
      .mockResolvedValueOnce({
        query: "Wars",
        results: [cityResult],
        total_returned: 1,
      })
      .mockResolvedValue({
        query: "Warszawa, Marsz",
        results: [warsawResult],
        total_returned: 1,
      });
    const user = userEvent.setup();
    const onAnalyze = vi.fn();
    render(<SearchPanel loading={false} onAnalyze={onAnalyze} />);

    await user.click(screen.getByRole("tab", { name: "Adres" }));
    const input = screen.getByLabelText("Adres");
    await user.type(input, "Wars");
    await user.click(await screen.findByRole("option", { name: /Warszawa/ }));

    await waitFor(() => expect(input).toHaveFocus());
    expect(input).toHaveValue("Warszawa, ");
    expect(onAnalyze).not.toHaveBeenCalled();

    await user.type(input, "Marsz");
    await waitFor(() =>
      expect(searchAddressesMock).toHaveBeenLastCalledWith(
        "Warszawa, Marsz",
        expect.objectContaining({ signal: expect.any(AbortSignal) }),
      ),
    );
    expect(onAnalyze).not.toHaveBeenCalled();
  });

  it("przekazuje środek i bbox bieżącego widoku mapy do rankingu", async () => {
    const map = {
      getCenter: () => ({ lng: 21.01, lat: 52.23 }),
      getBounds: () => ({
        getWest: () => 20.9,
        getSouth: () => 52.1,
        getEast: () => 21.2,
        getNorth: () => 52.4,
      }),
    } as unknown as maplibregl.Map;
    const user = userEvent.setup();
    render(<SearchPanel loading={false} onAnalyze={vi.fn()} map={map} />);

    await user.click(screen.getByRole("tab", { name: "Adres" }));
    await user.type(screen.getByLabelText("Adres"), "Warszawa");

    await waitFor(() =>
      expect(searchAddressesMock).toHaveBeenCalledWith(
        "Warszawa",
        expect.objectContaining({
          bias: { lon: 21.01, lat: 52.23 },
          bbox: [20.9, 52.1, 21.2, 52.4],
        }),
      ),
    );
  });

  it("waliduje identyfikator i wysyła poprawny kontrakt", async () => {
    const user = userEvent.setup();
    const onAnalyze = vi.fn();
    render(<SearchPanel loading={false} onAnalyze={onAnalyze} />);

    await user.click(
      screen.getByRole("tab", { name: "Identyfikator działki" }),
    );
    const input = screen.getByLabelText("Identyfikator działki");
    await user.type(input, "12AB");
    await user.click(screen.getByRole("button", { name: "Analizuj działkę" }));
    expect(screen.getByText(/Dozwolone są cyfry/)).toBeVisible();
    expect(onAnalyze).not.toHaveBeenCalled();

    await user.clear(input);
    await user.type(input, "122101_1.0001.1234/2");
    await user.click(screen.getByRole("button", { name: "Analizuj działkę" }));
    expect(onAnalyze).toHaveBeenCalledWith({
      method: "parcel_id",
      parcel_identifier: "122101_1.0001.1234/2",
    });
  });

  it("blokuje formularze podczas analizy", async () => {
    const user = userEvent.setup();
    render(<SearchPanel loading onAnalyze={vi.fn()} />);
    await user.click(
      screen.getByRole("tab", { name: "Identyfikator działki" }),
    );

    expect(screen.getByLabelText("Identyfikator działki")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Analizuję…" })).toBeDisabled();
  });
  describe("lista podpowiedzi jako popover (AU-008)", () => {
    const fiveResults = Array.from({ length: 5 }, (_, index) => ({
      ...warsawResult,
      id: `hash:suggestion-${index}`,
      label: `Warszawa, Marszałkowska ${index + 1}`,
    }));

    async function openFiveSuggestions() {
      searchAddressesMock.mockResolvedValue({
        query: "Warszawa",
        results: fiveResults,
        total_returned: 5,
      });
      const user = userEvent.setup();
      const view = render(<SearchPanel loading={false} onAnalyze={vi.fn()} />);
      await user.click(screen.getByRole("tab", { name: "Adres" }));
      await user.type(screen.getByLabelText("Adres"), "Warszawa");
      await screen.findAllByRole("option");
      return { user, ...view };
    }

    it("renderuje listę wewnątrz opakowania pola i podnosi panel tylko, gdy lista jest otwarta", async () => {
      const { container } = await openFiveSuggestions();

      const list = screen.getByRole("listbox");
      expect(list.parentElement).toHaveClass("address-field");
      expect(list.parentElement).toContainElement(screen.getByLabelText("Adres"));
      expect(screen.getAllByRole("option")).toHaveLength(5);
      expect(container.querySelector(".search-panel")).toHaveClass("search-panel-suggesting");
    });

    it("panel nie jest podniesiony przed otwarciem listy ani w innych zakładkach", async () => {
      const user = userEvent.setup();
      const { container } = render(<SearchPanel loading={false} onAnalyze={vi.fn()} />);
      const panel = () => container.querySelector(".search-panel");

      expect(panel()).not.toHaveClass("search-panel-suggesting");
      await user.click(screen.getByRole("tab", { name: "Adres" }));
      expect(panel()).not.toHaveClass("search-panel-suggesting");
    });

    it("zachowuje klawiaturę i aria-activedescendant", async () => {
      const { user } = await openFiveSuggestions();
      const input = screen.getByLabelText("Adres");

      await user.type(input, "{ArrowDown}{ArrowDown}");
      expect(input).toHaveAttribute("aria-activedescendant", "address-suggestion-1");
      expect(screen.getAllByRole("option")[1]).toHaveAttribute("aria-selected", "true");
      await user.type(input, "{ArrowUp}{ArrowUp}");
      expect(input).toHaveAttribute("aria-activedescendant", "address-suggestion-4");
      expect(input).toHaveAttribute("aria-controls", "address-suggestions");
      expect(screen.getByRole("listbox")).toHaveAttribute("id", "address-suggestions");
    });

    it("Escape zamyka listę i opuszcza panel do poziomu spoczynkowego", async () => {
      const { user, container } = await openFiveSuggestions();

      await user.type(screen.getByLabelText("Adres"), "{ArrowDown}{Escape}");

      expect(screen.queryByRole("listbox")).toBeNull();
      expect(screen.getByLabelText("Adres")).not.toHaveAttribute("aria-activedescendant");
      expect(container.querySelector(".search-panel")).not.toHaveClass("search-panel-suggesting");
    });

    it("Escape bez otwartej listy nie robi nic", async () => {
      const user = userEvent.setup();
      render(<SearchPanel loading={false} onAnalyze={vi.fn()} />);
      await user.click(screen.getByRole("tab", { name: "Adres" }));

      await user.type(screen.getByLabelText("Adres"), "{Escape}");

      expect(screen.queryByRole("listbox")).toBeNull();
    });

    it("kliknięcie poza panelem zamyka listę, kliknięcie w panelu nie", async () => {
      const { user } = await openFiveSuggestions();

      await user.click(screen.getByRole("heading", { name: "Znajdź działkę" }));
      expect(screen.getByRole("listbox")).toBeVisible();

      await user.click(document.body);
      expect(screen.queryByRole("listbox")).toBeNull();
    });
  });
});


describe("SearchPanel — teren złożony (AU-211)", () => {
  beforeEach(() => {
    vi.mocked(getAddressIndexStatus).mockReset().mockResolvedValue({ ready: true, entry_count: 100, release_id: 1 });
  });

  async function openArea(onAnalyze = vi.fn(), props: Partial<React.ComponentProps<typeof SearchPanel>> = {}) {
    const user = userEvent.setup();
    render(<SearchPanel loading={false} onAnalyze={onAnalyze} {...props} />);
    await user.click(screen.getByRole("tab", { name: "Teren" }));
    return { user, onAnalyze };
  }

  it("buduje listę działek i wysyła metodę parcels z nazwą", async () => {
    const { user, onAnalyze } = await openArea();
    const input = screen.getByLabelText("Identyfikator kolejnej działki");
    await user.type(input, "141801_4.0701.23/7{Enter}");
    await user.type(input, "141801_4.0701.23/8");
    await user.click(screen.getByRole("button", { name: "Dodaj działkę" }));
    expect(screen.getByTestId("area-count")).toHaveTextContent("Działek: 2 / 20");
    expect(within(screen.getByRole("list", { name: "Działki terenu" })).getAllByRole("listitem")).toHaveLength(2);
    await user.type(screen.getByLabelText(/Nazwa terenu/), " Dwie ");
    await user.click(screen.getByRole("button", { name: "Analizuj teren" }));
    expect(onAnalyze).toHaveBeenCalledWith({
      method: "parcels",
      parcel_identifiers: ["141801_4.0701.23/7", "141801_4.0701.23/8"],
      label: "Dwie",
    });
  });

  it("wymaga co najmniej dwóch działek, odrzuca duplikat i zły format, pozwala usunąć działkę", async () => {
    const { user, onAnalyze } = await openArea();
    const input = screen.getByLabelText("Identyfikator kolejnej działki");
    expect(screen.getByRole("button", { name: "Analizuj teren" })).toBeDisabled();
    await user.type(input, "zły id");
    await user.click(screen.getByRole("button", { name: "Dodaj działkę" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Dozwolone są cyfry");
    await user.clear(input);
    await user.type(input, "141801_4.0701.23/7");
    await user.click(screen.getByRole("button", { name: "Dodaj działkę" }));
    await user.type(input, "141801_4.0701.23/7");
    await user.click(screen.getByRole("button", { name: "Dodaj działkę" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Ta działka jest już na liście.");
    expect(screen.getByRole("button", { name: "Analizuj teren" })).toBeDisabled(); // tylko jedna działka
    await user.click(screen.getByRole("button", { name: "Usuń działkę 141801_4.0701.23/7" }));
    expect(screen.queryByRole("list", { name: "Działki terenu" })).not.toBeInTheDocument();
    expect(onAnalyze).not.toHaveBeenCalled();
  });

  it("nie pozwala dodać 21. działki", async () => {
    const { user } = await openArea();
    const input = screen.getByLabelText("Identyfikator kolejnej działki");
    // Wklejanie zamiast pisania znak po znaku: 20 × ~16 naciśnięć przekraczało limit 5 s na obciążonej maszynie.
    for (let n = 1; n <= 20; n += 1) {
      await user.clear(input);
      await user.click(input);
      await user.paste(`141801_4.0701.${n}`);
      await user.click(screen.getByRole("button", { name: "Dodaj działkę" }));
    }
    expect(screen.getByTestId("area-count")).toHaveTextContent("Działek: 20 / 20");
    await user.type(input, "141801_4.0701.99");
    await user.click(screen.getByRole("button", { name: "Dodaj działkę" }));
    expect(screen.getByRole("alert")).toHaveTextContent("najwyżej 20");
  });

  it("z zakładki pojedynczej działki przenosi wpisany identyfikator na listę terenu", async () => {
    const user = userEvent.setup();
    render(<SearchPanel loading={false} onAnalyze={vi.fn()} />);
    await user.click(screen.getByRole("tab", { name: "Identyfikator działki" }));
    await user.type(screen.getByLabelText("Identyfikator działki"), "x");
    await user.click(screen.getByRole("button", { name: "Dodaj do terenu" }));
    expect(screen.getByText(/Wpisz co najmniej 5 znaków/)).toBeVisible(); // zły identyfikator zostaje w zakładce
    await user.clear(screen.getByLabelText("Identyfikator działki"));
    await user.type(screen.getByLabelText("Identyfikator działki"), "141801_4.0701.23/7");
    await user.click(screen.getByRole("button", { name: "Dodaj do terenu" }));
    expect(screen.getByRole("tab", { name: "Teren" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("list", { name: "Działki terenu" })).toHaveTextContent("141801_4.0701.23/7");
    await user.click(screen.getByRole("tab", { name: "Identyfikator działki" }));
    expect(screen.getByRole("button", { name: "Dodaj do terenu (1)" })).toBeVisible();
  });

  it("panel zakładki Teren dostaje klasę wynoszącą go nad panel warstw (nie jest zasłaniany)", async () => {
    const { user } = await openArea();
    const panel = screen.getByRole("region", { name: "Wybór działki do analizy" });
    expect(panel).toHaveClass("search-panel-area");
    await user.click(screen.getByRole("tab", { name: "Mapa" }));
    expect(panel).toHaveClass("search-panel-area"); // wynik „działka w moim położeniu” bywa wyższy niż rezerwa (#330)
    await user.click(screen.getByRole("tab", { name: "Adres" }));
    expect(panel).not.toHaveClass("search-panel-area");
  });

  it("przełącza na rysowanie wielokąta i informuje o rysowaniu", async () => {
    const { user } = await openArea();
    await user.click(screen.getByRole("radio", { name: "Rysuj wielokąt" }));
    expect(screen.getByRole("button", { name: "Rysuj wielokąt" })).toBeVisible();
    await user.click(screen.getByRole("radio", { name: "Kilka działek" }));
    expect(screen.getByLabelText("Identyfikator kolejnej działki")).toBeVisible();
  });

  it("zakładka „Gmina i obręb” jest dostępna z klawiatury, a ręczne tabulatory zachowują kolejność zakładek", async () => {
    const user = userEvent.setup();
    render(<SearchPanel loading={false} onAnalyze={vi.fn()} />);
    const tabs = screen.getAllByRole("tab").map((tab) => tab.textContent);
    expect(tabs).toEqual(["Mapa", "Adres", "Gmina i obręb", "Identyfikator działki", "Teren"]);
    screen.getByRole("tab", { name: "Gmina i obręb" }).focus();
    await user.keyboard("{Enter}");
    expect(await screen.findByRole("combobox", { name: "Gmina" })).toBeVisible();
    expect(screen.getByRole("tabpanel")).toHaveAttribute("id", "search-unit");
  });

  it("zakładka „Mapa” zawiera przycisk działki w moim położeniu", () => {
    render(<SearchPanel loading={false} onAnalyze={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Znajdź działkę w moim położeniu" })).toBeInTheDocument();
  });

  it("lista gmin podnosi panel nad kontrolki mapy (klasa popoveru) tylko, gdy jest otwarta", async () => {
    vi.mocked(searchUnits).mockResolvedValue({
      query: "Gó",
      results: [{ code: "141801_4", name: "Góra Kalwaria - miasto", county_name: "powiat piaseczyński", voivodeship_name: "mazowieckie", label: "Góra Kalwaria - miasto (powiat piaseczyński, mazowieckie)" }],
      total_returned: 1,
    });
    const user = userEvent.setup();
    const { container } = render(<SearchPanel loading={false} onAnalyze={vi.fn()} />);
    await user.click(screen.getByRole("tab", { name: "Gmina i obręb" }));
    expect(container.querySelector("section")).toHaveClass("search-panel");
    expect(container.querySelector("section")).not.toHaveClass("search-panel-suggesting");
    await user.type(await screen.findByRole("combobox", { name: "Gmina" }), "Gó");
    await screen.findByRole("listbox");
    await waitFor(() => expect(container.querySelector("section")).toHaveClass("search-panel-suggesting"));
  });
});
