import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { CollapsibleSection } from "@/components/CollapsibleSection";

describe("CollapsibleSection — dostępność (AU-301)", () => {
  it("domyślnie zwinięta: przycisk z aria-expanded=false, aria-controls wskazuje ukrytą treść", () => {
    render(
      <CollapsibleSection title="Źródła" hint="3">
        <p>Treść sekcji</p>
      </CollapsibleSection>,
    );
    const toggle = screen.getByRole("button", { name: /Źródła/ });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    const body = document.getElementById(toggle.getAttribute("aria-controls") ?? "");
    expect(body).not.toBeNull();
    expect(body).toHaveAttribute("hidden");
    expect(screen.queryByText("Treść sekcji", { ignore: "[hidden] *" })).toBeNull();
    // Dopisek (liczba pozycji) jest częścią nazwy przycisku, więc czytnik ekranu ją zapowiada.
    expect(toggle).toHaveTextContent("Źródła (3)");
  });

  it("przycisk jest w nagłówku wskazanego poziomu", () => {
    render(
      <CollapsibleSection title="Ostrzeżenia" headingLevel={4}>
        <p>x</p>
      </CollapsibleSection>,
    );
    expect(screen.getByRole("heading", { level: 4, name: /Ostrzeżenia/ })).toBeInTheDocument();
  });

  it("rozwinięta domyślnie, gdy defaultOpen; treść widoczna", () => {
    render(
      <CollapsibleSection title="Podsumowanie" defaultOpen>
        <p>Treść sekcji</p>
      </CollapsibleSection>,
    );
    expect(screen.getByRole("button", { name: /Podsumowanie/ })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("Treść sekcji")).toBeVisible();
  });

  it("obsługa klawiaturą: Tab ustawia fokus, Enter i spacja przełączają, aria-expanded się zmienia", async () => {
    const user = userEvent.setup();
    render(
      <CollapsibleSection title="Geometria">
        <p>Treść sekcji</p>
      </CollapsibleSection>,
    );
    const toggle = screen.getByRole("button", { name: /Geometria/ });

    await user.tab();
    expect(toggle).toHaveFocus();

    await user.keyboard("{Enter}");
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("Treść sekcji")).toBeVisible();

    await user.keyboard(" ");
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(toggle).toHaveFocus();
    expect(screen.getByText("Treść sekcji")).not.toBeVisible();
  });

  it("zwinięcie nie odmontowuje treści (stan wewnątrz sekcji nie ginie)", async () => {
    const user = userEvent.setup();
    render(
      <CollapsibleSection title="Pobieranie" defaultOpen>
        <input aria-label="Pole" defaultValue="" />
      </CollapsibleSection>,
    );
    await user.type(screen.getByLabelText("Pole"), "abc");
    await user.click(screen.getByRole("button", { name: /Pobieranie/ }));
    await user.click(screen.getByRole("button", { name: /Pobieranie/ }));
    expect(screen.getByLabelText("Pole")).toHaveValue("abc");
  });

  it("wariant bez nagłówka to sam przycisk", () => {
    render(
      <CollapsibleSection title="Pliki z obrysem" headingLevel="none">
        <p>x</p>
      </CollapsibleSection>,
    );
    expect(screen.queryByRole("heading")).toBeNull();
    expect(screen.getByRole("button", { name: /Pliki z obrysem/ })).toBeInTheDocument();
  });
});
