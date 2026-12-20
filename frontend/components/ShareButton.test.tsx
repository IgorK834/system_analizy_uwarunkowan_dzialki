import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { buildShareUrl, ShareButton } from "@/components/ShareButton";
import { ApiError, createAnalysisLinks } from "@/lib/api";

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return { ...actual, createAnalysisLinks: vi.fn() };
});

const linksMock = vi.mocked(createAnalysisLinks);
const links = {
  analysis_id: 9,
  purpose: "share" as const,
  access_token: "v2.1.k1.sig",
  expires_at: "2027-01-18T10:00:00Z",
  expires_in_seconds: 100,
  report_url: "",
  audit_package_url: "",
};

describe("ShareButton (#332)", () => {
  beforeEach(() => linksMock.mockReset());

  it("buduje adres /a/{id}?t= z zakodowanym tokenem", () => {
    expect(buildShareUrl("https://x.test", 9, "a b")).toBe("https://x.test/a/9?t=a%20b");
  });

  it("wydaje link share i kopiuje go do schowka", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
    linksMock.mockResolvedValue(links);
    render(<ShareButton analysisId={9} accessToken="tok" />);

    await userEvent.click(screen.getByRole("button", { name: "Udostępnij" }));

    await waitFor(() => expect(screen.getByText(/Link skopiowany do schowka/)).toBeInTheDocument());
    expect(linksMock).toHaveBeenCalledWith(9, "tok", expect.objectContaining({ purpose: "share" }));
    expect(writeText).toHaveBeenCalledWith(`${window.location.origin}/a/9?t=v2.1.k1.sig`);
    expect(screen.getByText(/Ważny do/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Link do udostępnienia")).toBeNull();
  });

  it("gdy schowek odmawia, pokazuje link do ręcznego skopiowania", async () => {
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: vi.fn().mockRejectedValue(new Error("denied")) },
    });
    linksMock.mockResolvedValue(links);
    render(<ShareButton analysisId={9} accessToken="tok" />);

    await userEvent.click(screen.getByRole("button", { name: "Udostępnij" }));

    const input = await screen.findByLabelText("Link do udostępnienia");
    expect(input).toHaveValue(`${window.location.origin}/a/9?t=v2.1.k1.sig`);
    expect(screen.getByText(/Skopiuj link poniżej/)).toBeInTheDocument();
  });

  it("pokazuje czytelny błąd, gdy token wygasł albo usługa zawiodła", async () => {
    linksMock.mockRejectedValueOnce(new ApiError(403, "x"));
    render(<ShareButton analysisId={9} accessToken="tok" />);
    await userEvent.click(screen.getByRole("button", { name: "Udostępnij" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Dostęp do tej analizy wygasł");

    linksMock.mockRejectedValueOnce(new ApiError(503, "Usługa niedostępna"));
    await userEvent.click(screen.getByRole("button", { name: "Udostępnij" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Usługa niedostępna"));

    linksMock.mockRejectedValueOnce("coś");
    await userEvent.click(screen.getByRole("button", { name: "Udostępnij" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Nie udało się utworzyć linku"));
  });
});
