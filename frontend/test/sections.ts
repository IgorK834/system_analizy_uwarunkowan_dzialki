import { fireEvent, screen } from "@testing-library/react";

/** Rozwija wszystkie zwinięte sekcje panelu wyniku (AU-301) — pozycje techniczne są domyślnie zwinięte. */
export function expandAllSections(): void {
  for (const toggle of screen.queryAllByRole("button", { expanded: false })) {
    if (toggle.classList.contains("result-collapsible-toggle")) fireEvent.click(toggle);
  }
}
