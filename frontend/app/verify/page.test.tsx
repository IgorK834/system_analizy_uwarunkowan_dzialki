import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it, vi } from "vitest";

import VerifyPage from "./page";

const FIXTURES = path.resolve(__dirname, "../../test/fixtures/audit-packages");
const fixtureFile = (name: string) =>
  new File([new Uint8Array(readFileSync(path.join(FIXTURES, name)))], name, { type: "application/zip" });

describe("/verify", () => {
  it("nie wysyła pliku na serwer i potwierdza zgodną paczkę", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const user = userEvent.setup();
    render(<VerifyPage />);
    expect(screen.getByRole("link", { name: /Dokumentacja paczki audytowej/ })).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByRole("button", { name: "Sprawdź paczkę" })).toBeDisabled();
    // Decyzja 2026-12-21: SHA-256 bez podpisu — integralność, nie autentyczność.
    expect(screen.getByTestId("verify-integrity-note")).toHaveTextContent(/integralności.*nie autentyczności.*nie jest podpisana kryptograficznie/);

    await user.upload(screen.getByTestId("verify-file"), fixtureFile("01-multizone-ok.zip"));
    await user.click(screen.getByRole("button", { name: "Sprawdź paczkę" }));

    const result = await screen.findByTestId("verify-result");
    expect(result).toHaveAttribute("data-state", "ok");
    expect(screen.getByText("Zgodna z manifestem")).toBeInTheDocument();
    expect(screen.getByTestId("verify-signed")).toHaveTextContent("Nie podano sumy całej paczki");
    expect(screen.getByTestId("verify-computed-sha")).toHaveTextContent(/^[0-9a-f]{64}$/);
    expect(fetchSpy).not.toHaveBeenCalled();
    fetchSpy.mockRestore();
  });

  it("zgodna paczka z poprawną sumą całej paczki", async () => {
    const expected = JSON.parse(readFileSync(path.join(FIXTURES, "expected.json"), "utf8")) as Array<{ id: string; package_sha256: string }>;
    const sha = expected.find((item) => item.id === "02-project-ok-with-hash")!.package_sha256;
    const user = userEvent.setup();
    render(<VerifyPage />);
    await user.upload(screen.getByTestId("verify-file"), fixtureFile("02-project-ok-with-hash.zip"));
    await user.type(screen.getByTestId("verify-package-sha"), sha);
    await user.click(screen.getByRole("button", { name: "Sprawdź paczkę" }));
    await screen.findByTestId("verify-result");
    expect(screen.getByTestId("verify-signed")).toHaveTextContent("Suma całej paczki zgadza się z podaną.");
  });

  it("wskazuje plik ze zmienionym bajtem i złą sumę całej paczki", async () => {
    const user = userEvent.setup();
    render(<VerifyPage />);
    await user.upload(screen.getByTestId("verify-file"), fixtureFile("05-flip-analysis.zip"));
    await user.type(screen.getByTestId("verify-package-sha"), "0".repeat(64));
    await user.click(screen.getByRole("button", { name: "Sprawdź paczkę" }));
    const result = await screen.findByTestId("verify-result");
    expect(result).toHaveAttribute("data-state", "mismatch");
    expect(screen.getByTestId("verify-files")).toHaveTextContent("analysis.json");
    expect(screen.getByTestId("verify-problems")).toHaveTextContent("zła suma SHA-256: analysis.json");
    expect(screen.getByTestId("verify-signed")).toHaveTextContent("NIE zgadza się");
  });

  it("pokazuje błąd dla pliku, który nie jest ZIP-em, i czyści wynik po zmianie pliku", async () => {
    const user = userEvent.setup();
    render(<VerifyPage />);
    await user.upload(screen.getByTestId("verify-file"), new File(["to nie zip"], "x.zip", { type: "application/zip" }));
    await user.click(screen.getByRole("button", { name: "Sprawdź paczkę" }));
    expect(await screen.findByTestId("verify-error")).toHaveTextContent("To nie jest archiwum ZIP");
    await user.upload(screen.getByTestId("verify-file"), fixtureFile("01-multizone-ok.zip"));
    expect(screen.queryByTestId("verify-error")).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: "Sprawdź paczkę" })).toBeEnabled());
  });

  it("nie renderuje nazw plików jako HTML", async () => {
    const user = userEvent.setup();
    render(<VerifyPage />);
    await user.upload(screen.getByTestId("verify-file"), fixtureFile("10-resized-and-unsafe-name.zip"));
    await user.click(screen.getByRole("button", { name: "Sprawdź paczkę" }));
    await screen.findByTestId("verify-result");
    expect(screen.getByTestId("verify-files")).toHaveTextContent("../uciekinier.txt");
    expect(screen.getByTestId("verify-files").querySelector("img, script")).toBeNull();
  });
});
