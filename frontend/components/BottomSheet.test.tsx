import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { BottomSheet, type SheetState } from "@/components/BottomSheet";

function Harness({
  initial = "half",
  onClose,
  hidden,
  suppressed,
  focusOnOpen,
}: {
  initial?: SheetState;
  onClose?: () => void;
  hidden?: boolean;
  suppressed?: boolean;
  focusOnOpen?: boolean;
}) {
  const [state, setState] = useState<SheetState>(initial);
  return (
    <BottomSheet
      title="Wynik analizy"
      summary="126105_9.0001.580/4"
      state={state}
      onStateChange={setState}
      onClose={onClose}
      closeLabel="Zamknij arkusz"
      hidden={hidden}
      suppressed={suppressed}
      focusOnOpen={focusOnOpen}
    >
      <button type="button">Akcja w arkuszu</button>
    </BottomSheet>
  );
}

const region = () => screen.getByRole("region", { name: "Wynik analizy" });
const handle = () => screen.getByRole("button", { name: /arkusz: Wynik analizy/ });

describe("BottomSheet", () => {
  it("jest regionem z nazwą, a uchwyt ma aria-expanded i aria-controls wskazujące treść", () => {
    render(<Harness />);
    expect(region()).toHaveAttribute("data-state", "half");
    expect(handle()).toHaveAttribute("aria-expanded", "true");
    expect(handle()).toHaveAccessibleName("Zwiń arkusz: Wynik analizy");
    const bodyId = handle().getAttribute("aria-controls")!;
    expect(document.getElementById(bodyId)).toContainElement(screen.getByRole("button", { name: "Akcja w arkuszu" }));
  });

  it("uchwyt zwija i rozwija arkusz; zwinięta treść jest inert i nie przyjmuje fokusu", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    await user.click(handle());
    expect(region()).toHaveAttribute("data-state", "collapsed");
    expect(handle()).toHaveAttribute("aria-expanded", "false");
    expect(handle()).toHaveAccessibleName("Rozwiń arkusz: Wynik analizy");
    const body = document.getElementById(handle().getAttribute("aria-controls")!)!;
    expect(body).toHaveAttribute("inert");
    expect(screen.queryByRole("button", { name: "Zmniejsz arkusz do połowy ekranu" })).not.toBeInTheDocument();
    await user.click(handle());
    expect(region()).toHaveAttribute("data-state", "half");
    expect(body).not.toHaveAttribute("inert");
  });

  it("przycisk przełącza połowę i pełną wysokość", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    await user.click(screen.getByRole("button", { name: "Rozwiń arkusz na całą wysokość" }));
    expect(region()).toHaveAttribute("data-state", "full");
    await user.click(screen.getByRole("button", { name: "Zmniejsz arkusz do połowy ekranu" }));
    expect(region()).toHaveAttribute("data-state", "half");
  });

  it("strzałki na uchwycie zmieniają stan o jeden stopień i nie wychodzą poza skrajne", async () => {
    const user = userEvent.setup();
    render(<Harness initial="collapsed" />);
    handle().focus();
    await user.keyboard("{ArrowDown}");
    expect(region()).toHaveAttribute("data-state", "collapsed");
    await user.keyboard("{ArrowUp}");
    expect(region()).toHaveAttribute("data-state", "half");
    await user.keyboard("{ArrowUp}");
    expect(region()).toHaveAttribute("data-state", "full");
    await user.keyboard("{ArrowUp}");
    expect(region()).toHaveAttribute("data-state", "full");
    await user.keyboard("{ArrowDown}");
    expect(region()).toHaveAttribute("data-state", "half");
  });

  it("Escape cofa o jeden stopień: pełny → połowa → zwinięty, a fokus wraca na uchwyt", async () => {
    const user = userEvent.setup();
    render(<Harness initial="full" />);
    screen.getByRole("button", { name: "Akcja w arkuszu" }).focus();
    await user.keyboard("{Escape}");
    expect(region()).toHaveAttribute("data-state", "half");
    expect(handle()).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(region()).toHaveAttribute("data-state", "collapsed");
    expect(handle()).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(region()).toHaveAttribute("data-state", "collapsed");
  });

  it("z onClose: przycisk i Escape w połowie zamykają arkusz", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(<Harness onClose={onClose} />);
    await user.click(screen.getByRole("button", { name: "Zamknij arkusz" }));
    expect(onClose).toHaveBeenCalledTimes(1);
    screen.getByRole("button", { name: "Akcja w arkuszu" }).focus();
    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(2);
  });

  it("przeciągnięcie uchwytu o co najmniej próg zmienia stan, a następny klik nie przełącza go ponownie", () => {
    render(<Harness />);
    fireEvent.pointerDown(handle(), { clientY: 500 });
    fireEvent.pointerUp(handle(), { clientY: 400 });
    expect(region()).toHaveAttribute("data-state", "full");
    fireEvent.click(handle());
    expect(region()).toHaveAttribute("data-state", "full");
    fireEvent.pointerDown(handle(), { clientY: 300 });
    fireEvent.pointerUp(handle(), { clientY: 420 });
    expect(region()).toHaveAttribute("data-state", "half");
  });

  it("krótki ruch palca jest kliknięciem, a przerwane przeciągnięcie jest ignorowane", () => {
    render(<Harness />);
    fireEvent.pointerDown(handle(), { clientY: 500 });
    fireEvent.pointerUp(handle(), { clientY: 495 });
    fireEvent.click(handle());
    expect(region()).toHaveAttribute("data-state", "collapsed");
    fireEvent.pointerDown(handle(), { clientY: 500 });
    fireEvent.pointerCancel(handle());
    fireEvent.pointerUp(handle(), { clientY: 300 });
    expect(region()).toHaveAttribute("data-state", "collapsed");
  });

  it("ogłasza zmianę stanu w regionie status (nie ogłasza stanu początkowego)", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    expect(screen.getByRole("status")).toHaveTextContent("");
    await user.click(handle());
    expect(screen.getByRole("status")).toHaveTextContent("Wynik analizy: arkusz zwinięty");
  });

  it("zamknięty arkusz jest ukryty, przykryty jest inert, a otwarcie przenosi fokus na uchwyt", () => {
    const { rerender } = render(<Harness hidden focusOnOpen />);
    expect(screen.queryByRole("region", { name: "Wynik analizy" })).not.toBeInTheDocument();
    rerender(<Harness hidden={false} focusOnOpen />);
    expect(handle()).toHaveFocus();
    rerender(<Harness suppressed />);
    expect(region()).toHaveAttribute("inert");
    expect(region()).toHaveAttribute("data-suppressed");
  });
});
