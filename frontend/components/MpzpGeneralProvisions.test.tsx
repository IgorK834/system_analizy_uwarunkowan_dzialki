import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { MpzpGeneralProvisions } from "@/components/MpzpGeneralProvisions";
import { generalProvisionLabel, generalProvisionScope, generalProvisionValue } from "@/lib/mpzpGeneralProvisions";
import type { MpzpActGeneralProvisions, MpzpGeneralProvision } from "@/lib/types";

function provision(overrides: Partial<MpzpGeneralProvision> = {}): MpzpGeneralProvision {
  return {
    kind: "parking",
    value: 1.2,
    upper_value: null,
    bound: "min",
    unit: "miejsca/lokal",
    applies_to: "zabudowa wielorodzinna",
    basis: "na 1 lokal mieszkalny",
    context: ["§ 9. Ustala się zasady parkowania:"],
    quote: "1,2 miejsca na 1 lokal mieszkalny",
    section_ref: "§ 9 pkt 1",
    page_number: 4,
    char_start: 10,
    char_end: 44,
    document_sha256: null,
    document_version_id: null,
    legal_unit_id: null,
    extraction_method: "text_layer",
    parser_version: "mpzp-parser/3.18-det",
    manual_review_required: true,
    ...overrides,
  };
}

function act(provisions: MpzpGeneralProvision[]): MpzpActGeneralProvisions {
  return {
    act_identifier: "akt-1",
    act_version: null,
    resolution_number: "I/1/2020",
    document_url: "https://example.test/uchwala.pdf",
    document_url_verified: true,
    provisions,
  };
}

describe("MpzpGeneralProvisions", () => {
  it("nie renderuje bloku, gdy lista jest pusta", () => {
    const { container } = render(<MpzpGeneralProvisions acts={[]} />);
    expect(container).toBeEmptyDOMElement();
    render(<MpzpGeneralProvisions acts={[act([])]} />);
    expect(screen.queryByRole("heading", { name: "Przepisy ogólne planu" })).not.toBeInTheDocument();
  });

  it("pokazuje wartość z zakresem stosowania, cytatem, stroną i linkiem, z dala od stref", () => {
    render(<MpzpGeneralProvisions acts={[act([provision()])]} />);
    expect(screen.getByRole("heading", { name: "Przepisy ogólne planu" })).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent("nie są przypisane do strefy działki");
    const block = screen.getByTestId("mpzp-general-act");
    expect(block).toHaveTextContent("co najmniej 1,2 miejsca/lokal — zabudowa wielorodzinna, na 1 lokal mieszkalny");
    expect(block).toHaveTextContent("„1,2 miejsca na 1 lokal mieszkalny”");
    expect(block).toHaveTextContent("str. 4, § 9 pkt 1");
    expect(within(block).getByRole("link", { name: "tekst uchwały" })).toHaveAttribute(
      "href",
      "https://example.test/uchwala.pdf",
    );
    expect(block.querySelector("details")).toHaveAttribute("open");
  });

  it("zwija długą listę i grupuje pozycje po rodzaju i zdaniu nadrzędnym", () => {
    const many = Array.from({ length: 7 }, (_, index) => provision({ char_start: index }));
    render(
      <MpzpGeneralProvisions
        acts={[act([...many, provision({ kind: "boundary_distance", unit: "m", value: 1.5, basis: null })])]}
      />,
    );
    const groups = screen.getByTestId("mpzp-general-act").querySelectorAll("details");
    expect(groups).toHaveLength(2);
    expect(groups[0]).not.toHaveAttribute("open");
    expect(groups[0].querySelector("summary")).toHaveTextContent("Miejsca parkingowe (7)");
    expect(groups[1]).toHaveTextContent("Zapis może być dopuszczeniem");
  });

  it("nazywa, czego dotyczy norma parkingowa, i nie łączy samochodów z rowerami", () => {
    render(
      <MpzpGeneralProvisions
        acts={[
          act([
            provision({ parking_for: "car" }),
            provision({ parking_for: "bicycle", char_start: 11 }),
            provision({ parking_for: "parking_card", char_start: 12 }),
            provision({ parking_for: "not_stated", char_start: 13 }),
          ]),
        ]}
      />,
    );
    const summaries = [...screen.getByTestId("mpzp-general-act").querySelectorAll("summary")].map((node) => node.textContent);
    expect(summaries.map((text) => text?.split(" (1)")[0])).toEqual([
      "Miejsca parkingowe — samochody",
      "Miejsca parkingowe — rowery",
      "Miejsca parkingowe — pojazdy z kartą parkingową (osoby z niepełnosprawnościami)",
      "Miejsca parkingowe — rodzaj pojazdu nie podany w przepisie",
    ]);
  });

  it("dla analizy sprzed pola parking_for i dla innych rodzajów pokazuje sam rodzaj", () => {
    expect(generalProvisionLabel(provision())).toBe("Miejsca parkingowe");
    expect(generalProvisionLabel(provision({ parking_for: null, kind: "boundary_distance" }))).toBe(
      "Odległość od granicy lub linii",
    );
  });

  it("pokazuje udział i proporcję bez liczby miejsc i oznacza warianty „lub”", () => {
    const share = provision({ unit: "%", value: 3, upper_value: 5, bound: "range", share_of: "ogólnej liczby miejsc", applies_to: null, basis: null });
    const ratio = provision({ unit: "miejsca/5 stanowisk", value: 1, share_of: "stanowisk", applies_to: null, basis: "na 5 stanowisk" });
    expect(generalProvisionValue(share)).toBe("od 3 do 5 %");
    expect(generalProvisionScope(share)).toBe("udział liczony od: ogólnej liczby miejsc");
    expect(generalProvisionValue(ratio)).toBe("co najmniej 1 na 5 stanowisk");
    expect(generalProvisionScope(ratio)).toBe("na 5 stanowisk");
    render(<MpzpGeneralProvisions acts={[act([provision({ alternative_group: 1 }), provision({ alternative_group: 1, char_start: 11 })])]} />);
    expect(screen.getAllByText(/wariant „lub” nr 1: nie sumuje się/)).toHaveLength(2);
  });

  it("zapisuje zakres i wartość bez nazwanej granicy", () => {
    expect(generalProvisionValue(provision({ bound: "range", value: 5, upper_value: 10, unit: "miejsca/1000 m2" }))).toBe(
      "od 5 do 10 miejsca/1000 m²",
    );
    expect(generalProvisionValue(provision({ bound: "unspecified", value: 0.7 }))).toBe("0,7 miejsca/lokal");
  });
});
