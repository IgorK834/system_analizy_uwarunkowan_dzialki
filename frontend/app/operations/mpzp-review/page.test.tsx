import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import MpzpReviewPage from "@/app/operations/mpzp-review/page";
import { buildEntry, buildQueue } from "@/test/mpzpReviewFixtures";

const KEY = "klucz-recenzenta";
type Handler = (url: string, init?: RequestInit) => Response | Promise<Response>;

function stubApi(handler: Handler) {
  const mock = vi.fn(async (url: string, init?: RequestInit) => handler(String(url), init));
  vi.stubGlobal("fetch", mock);
  return mock;
}

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const png = () => new Response(new Uint8Array([1, 2, 3]), { status: 200, headers: { "Content-Type": "image/png" } });

async function load(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText("Klucz administracyjny"), KEY);
  await user.click(screen.getByRole("button", { name: "Wczytaj kolejkę" }));
}

describe("MpzpReviewPage", () => {
  let created: string[];
  let revoked: string[];
  let logs: ReturnType<typeof vi.spyOn>[];

  beforeEach(() => {
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.example.test");
    created = [];
    revoked = [];
    vi.stubGlobal("URL", Object.assign(URL, {
      createObjectURL: () => {
        created.push(`blob:test/${created.length}`);
        return created[created.length - 1];
      },
      revokeObjectURL: (url: string) => revoked.push(url),
    }));
    logs = (["log", "info", "warn", "error", "debug"] as const).map((name) => vi.spyOn(console, name).mockImplementation(() => undefined));
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("bez klucza nic nie pobiera; z kluczem pokazuje listę z cytatem jako tekstem i oznaczeniem przeglądu", async () => {
    const api = stubApi(() => json(buildQueue()));
    const user = userEvent.setup();
    render(<MpzpReviewPage />);
    expect(screen.getByRole("button", { name: "Wczytaj kolejkę" })).toBeDisabled();
    expect(api).not.toHaveBeenCalled();
    await load(user);
    const table = await screen.findByTestId("review-queue");
    expect(within(table).getByTestId("review-row-11")).toHaveTextContent("wymaga przeglądu (skan)");
    expect(within(table).getByTestId("review-row-11")).toHaveTextContent("słaba");
    expect(within(table).getByTestId("review-row-11")).toHaveTextContent("strona 4");
    // HTML w cytacie jest tekstem, nie znacznikiem
    expect(table).toHaveTextContent("<b>pogrubione</b>");
    expect(table.querySelector("b")).toBeNull();
    expect(screen.getByTestId("review-counts")).toHaveTextContent("W kolejce (wszystkie akty): 2");
    const [url, init] = api.mock.calls[0] as [string, RequestInit];
    expect(url).not.toContain(KEY);
    expect((init.headers as Record<string, string>)["X-Admin-Key"]).toBe(KEY);
    expect(window.location.href).not.toContain(KEY);
  });

  it("filtr TERYT i sortowanie trafiają do zapytania; zły prefiks blokuje wczytanie", async () => {
    const api = stubApi(() => json(buildQueue()));
    const user = userEvent.setup();
    render(<MpzpReviewPage />);
    await user.type(screen.getByLabelText("Klucz administracyjny"), KEY);
    await user.type(screen.getByLabelText("Prefiks TERYT"), "12a");
    expect(screen.getByRole("button", { name: "Wczytaj kolejkę" })).toBeDisabled();
    expect(screen.getByText("Prefiks TERYT to same cyfry (do 7).")).toBeInTheDocument();
    await user.clear(screen.getByLabelText("Prefiks TERYT"));
    await user.type(screen.getByLabelText("Prefiks TERYT"), "1261");
    await user.selectOptions(screen.getByLabelText("Sortowanie"), "page_quality");
    await user.click(screen.getByRole("button", { name: "Wczytaj kolejkę" }));
    await screen.findByTestId("review-queue");
    expect(String(api.mock.calls[0][0])).toContain("sort=page_quality");
    expect(String(api.mock.calls[0][0])).toContain("teryt_prefix=1261");
    await user.selectOptions(screen.getByLabelText("Sortowanie"), "act_traffic");
    await user.click(screen.getByRole("button", { name: "Wczytaj kolejkę" }));
    await waitFor(() => expect(String(api.mock.calls[1][0])).toContain("sort=act_traffic"));
  });

  it("stronicowanie używa przesunięcia; następna strona jest nieaktywna na niepełnej stronie", async () => {
    const full = Array.from({ length: 25 }, (_, index) => buildEntry({ value_id: 100 + index }));
    const api = stubApi((url) => json(buildQueue(url.includes("offset=25") ? [buildEntry({ value_id: 200 })] : full)));
    const user = userEvent.setup();
    render(<MpzpReviewPage />);
    await load(user);
    await screen.findByTestId("review-queue");
    expect(screen.getByTestId("review-counts")).toHaveTextContent("Pokazano 1–25");
    expect(screen.getByRole("button", { name: "Poprzednia strona" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Następna strona" }));
    await screen.findByTestId("review-row-200");
    expect(String(api.mock.calls[1][0])).toContain("offset=25");
    expect(screen.getByRole("button", { name: "Następna strona" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Poprzednia strona" }));
    await waitFor(() => expect(String(api.mock.calls[2][0])).toContain("offset=0"));
  });

  it("pusta kolejka jest komunikatem statusu, a nie błędem", async () => {
    stubApi(() => json({ entries: [], counts: {} }));
    const user = userEvent.setup();
    render(<MpzpReviewPage />);
    await load(user);
    expect(await screen.findByTestId("review-empty")).toHaveTextContent("Kolejka przeglądu jest pusta");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it.each([
    [403, "auth", "Brak dostępu"],
    [401, "auth", "Brak dostępu"],
    [503, "server", "Błąd serwera (503)"],
    [500, "server", "Błąd serwera (500)"],
  ])("HTTP %i pokazuje błąd wprost i nie udaje pustej kolejki", async (status, kind, text) => {
    stubApi(() => json({ detail: "szczegół" }, status));
    const user = userEvent.setup();
    render(<MpzpReviewPage />);
    await load(user);
    const alert = await screen.findByTestId("queue-error");
    expect(alert).toHaveAttribute("data-kind", kind);
    expect(alert).toHaveTextContent(text);
    expect(screen.queryByTestId("review-empty")).not.toBeInTheDocument();
    expect(screen.queryByTestId("review-queue")).not.toBeInTheDocument();
  });

  it("błąd sieci ma własny komunikat", async () => {
    stubApi(() => {
      throw new TypeError("Failed to fetch");
    });
    const user = userEvent.setup();
    render(<MpzpReviewPage />);
    await load(user);
    expect(await screen.findByTestId("queue-error")).toHaveAttribute("data-kind", "network");
    expect(screen.getByTestId("queue-error")).toHaveTextContent("Brak połączenia z serwerem");
  });

  it("szczegół pokazuje cytat, miejsce i obraz dowodu pobrany z nagłówkiem klucza; wartość bez obrazu mówi o tym wprost", async () => {
    const api = stubApi((url) => (url.includes("evidence.png") ? png() : json(buildQueue())));
    const user = userEvent.setup();
    render(<MpzpReviewPage />);
    await load(user);
    await screen.findByTestId("review-queue");
    await user.click(within(screen.getByTestId("review-row-11")).getByRole("button", { name: /Przejrzyj/ }));
    const detail = await screen.findByTestId("review-detail");
    expect(within(detail).getByTestId("detail-quote")).toHaveTextContent("wysokość zabudowy nie większa niż 12 m");
    expect(within(detail).getByTestId("review-required")).toBeInTheDocument();
    const image = await within(detail).findByRole("img");
    expect(image).toHaveAttribute("src", "blob:test/0");
    expect(image.getAttribute("src")).not.toContain(KEY);
    const call = api.mock.calls.find(([url]) => String(url).includes("evidence.png")) as unknown as [string, RequestInit];
    expect(call[0]).not.toContain(KEY);
    expect((call[1].headers as Record<string, string>)["X-Admin-Key"]).toBe(KEY);
    await user.click(within(screen.getByTestId("review-row-12")).getByRole("button", { name: /Przejrzyj/ }));
    expect(await screen.findByTestId("no-evidence")).toBeInTheDocument();
    expect(revoked).toContain("blob:test/0");
  });

  it("404 obrazu (CropError) ma osobny komunikat, a decyzję nadal można podjąć po cytacie", async () => {
    stubApi((url) => (url.includes("evidence.png") ? json({ detail: "Dokument pod adresem wersji zmienił się" }, 404) : json(buildQueue())));
    const user = userEvent.setup();
    render(<MpzpReviewPage />);
    await load(user);
    await user.click(await screen.findByRole("button", { name: /Przejrzyj wartość 11/ }));
    const error = await screen.findByTestId("evidence-error");
    expect(error).toHaveTextContent("Nie można pokazać obrazu dowodu (404): Dokument pod adresem wersji zmienił się");
    expect(screen.getByRole("button", { name: "Zapisz decyzję" })).toBeDisabled(); // bez uzasadnienia
  });

  it("decyzja wymaga uzasadnienia, wysyła je i odświeża kolejkę", async () => {
    let decided = false;
    const api = stubApi((url) => {
      if (url.includes("evidence.png")) return png();
      if (url.endsWith("/decision")) {
        decided = true;
        return json({ value_id: 11, from_status: "needs_review", to_status: "reviewed" });
      }
      return json(decided ? buildQueue([buildEntry({ value_id: 12, has_evidence: false })]) : buildQueue());
    });
    const user = userEvent.setup();
    render(<MpzpReviewPage />);
    await load(user);
    await user.click(await screen.findByRole("button", { name: /Przejrzyj wartość 11/ }));
    const submit = await screen.findByRole("button", { name: "Zapisz decyzję" });
    expect(submit).toBeDisabled();
    expect(screen.getByText(/Uzasadnienie jest obowiązkowe/)).toBeInTheDocument();
    await user.type(screen.getByLabelText("Uzasadnienie (obowiązkowe)"), "ab");
    expect(submit).toBeDisabled();
    await user.type(screen.getByLabelText("Uzasadnienie (obowiązkowe)"), "c zgodne z obrazem");
    await user.click(submit);
    expect(await screen.findByRole("status")).toHaveTextContent("Zapisano decyzję „Zatwierdź” dla wartości #11 (needs_review → reviewed)");
    const decisionCall = api.mock.calls.find(([url]) => String(url).endsWith("/values/11/decision")) as unknown as [string, RequestInit];
    expect(JSON.parse(decisionCall[1].body as string)).toEqual({ action: "approve", reason: "abc zgodne z obrazem" });
    expect(decisionCall[0]).not.toContain(KEY);
    await waitFor(() => expect(screen.queryByTestId("review-row-11")).not.toBeInTheDocument());
    expect(screen.queryByTestId("review-detail")).not.toBeInTheDocument();
  });

  it("korekta wymaga wartości zgodnego typu i wysyła ją z jednostką; pozostałe działania są dostępne", async () => {
    const api = stubApi((url) =>
      url.includes("evidence.png") ? png() : url.endsWith("/decision") ? json({ value_id: 11, from_status: "needs_review", to_status: "reviewed" }) : json(buildQueue()),
    );
    const user = userEvent.setup();
    render(<MpzpReviewPage />);
    await load(user);
    await user.click(await screen.findByRole("button", { name: /Przejrzyj wartość 11/ }));
    const action = await screen.findByLabelText("Działanie");
    expect(within(action).getAllByRole("option").map((option) => option.textContent)).toEqual(["Zatwierdź", "Odrzuć", "Popraw", "Otwórz ponownie"]);
    await user.selectOptions(action, "reopen");
    expect(screen.getByText(/zostanie w kolejce przeglądu/)).toBeInTheDocument();
    await user.selectOptions(action, "correct");
    await user.type(screen.getByLabelText("Uzasadnienie (obowiązkowe)"), "OCR pomylił cyfry");
    const submit = screen.getByRole("button", { name: "Zapisz decyzję" });
    expect(submit).toBeDisabled();
    expect(screen.getByText("Podaj poprawioną wartość.")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Poprawiona wartość"), "tekst");
    expect(screen.getByText("Wartość musi być liczbą (tak jak odczyt).")).toBeInTheDocument();
    await user.clear(screen.getByLabelText("Poprawiona wartość"));
    await user.type(screen.getByLabelText("Poprawiona wartość"), "14,5");
    expect(submit).toBeEnabled();
    await user.click(submit);
    await screen.findByRole("status");
    const call = api.mock.calls.find(([url]) => String(url).endsWith("/decision")) as unknown as [string, RequestInit];
    expect(JSON.parse(call[1].body as string)).toEqual({ action: "correct", reason: "OCR pomylił cyfry", normalized_value: 14.5, unit: "m" });
  });

  it.each([
    [409, "Konflikt (409): Wersja aktu nie jest już aktywna."],
    [422, "Serwer odrzucił dane (422): Korekta musi mieć ten sam typ"],
    [500, "Błąd serwera (500): awaria"],
    [403, "Brak dostępu"],
  ])("odmowa decyzji HTTP %i jest pokazana wprost, a formularz zostaje", async (status, message) => {
    const detail = status === 409 ? "Wersja aktu nie jest już aktywna." : status === 422 ? "Korekta musi mieć ten sam typ" : "awaria";
    stubApi((url) => (url.includes("evidence.png") ? png() : url.endsWith("/decision") ? json({ detail }, status) : json(buildQueue())));
    const user = userEvent.setup();
    render(<MpzpReviewPage />);
    await load(user);
    await user.click(await screen.findByRole("button", { name: /Przejrzyj wartość 11/ }));
    await user.type(await screen.findByLabelText("Uzasadnienie (obowiązkowe)"), "zgodne z obrazem");
    await user.click(screen.getByRole("button", { name: "Zapisz decyzję" }));
    expect(await screen.findByTestId("decision-error")).toHaveTextContent(message);
    expect(screen.getByTestId("review-detail")).toBeInTheDocument();
    expect(screen.getByLabelText("Uzasadnienie (obowiązkowe)")).toHaveValue("zgodne z obrazem");
  });

  it("błąd sieci przy decyzji nie wygląda jak sukces", async () => {
    stubApi((url) => {
      if (url.includes("evidence.png")) return png();
      if (url.endsWith("/decision")) throw new TypeError("Failed to fetch");
      return json(buildQueue());
    });
    const user = userEvent.setup();
    render(<MpzpReviewPage />);
    await load(user);
    await user.click(await screen.findByRole("button", { name: /Przejrzyj wartość 11/ }));
    await user.type(await screen.findByLabelText("Uzasadnienie (obowiązkowe)"), "zgodne z obrazem");
    await user.click(screen.getByRole("button", { name: "Zapisz decyzję" }));
    expect(await screen.findByTestId("decision-error")).toHaveTextContent("Brak połączenia z serwerem");
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("klucz nie trafia do adresu, magazynów przeglądarki ani konsoli", async () => {
    stubApi((url) => (url.includes("evidence.png") ? png() : url.endsWith("/decision") ? json({ detail: "x" }, 500) : json(buildQueue())));
    const user = userEvent.setup();
    render(<MpzpReviewPage />);
    await load(user);
    await user.click(await screen.findByRole("button", { name: /Przejrzyj wartość 11/ }));
    await user.type(await screen.findByLabelText("Uzasadnienie (obowiązkowe)"), "zgodne z obrazem");
    await user.click(screen.getByRole("button", { name: "Zapisz decyzję" }));
    await screen.findByTestId("decision-error");
    expect(window.location.href).not.toContain(KEY);
    expect(JSON.stringify({ ...window.localStorage })).not.toContain(KEY);
    expect(JSON.stringify({ ...window.sessionStorage })).not.toContain(KEY);
    expect(document.cookie).not.toContain(KEY);
    for (const spy of logs) expect(JSON.stringify(spy.mock.calls)).not.toContain(KEY);
    expect(screen.getByLabelText("Klucz administracyjny")).toHaveAttribute("type", "password");
  });
});
