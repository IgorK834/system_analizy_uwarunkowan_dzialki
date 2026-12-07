import { describe, expect, it } from "vitest";

import { valueSourceLabels } from "@/lib/mpzpValueSource";

describe("valueSourceLabels", () => {
  it("tłumaczy znane flagi, pomija nieznane i powtórzenia", () => {
    expect(valueSourceLabels(["table_cell", "ratio_to_percent", "table_cell"])).toEqual(["z tabeli parametrów"]);
    expect(valueSourceLabels(["from_amendment", "amended_zone"])).toEqual([
      "nowe brzmienie z uchwały zmieniającej",
      "strefa zmieniona uchwałą zmieniającą",
    ]);
    expect(valueSourceLabels(["ocr_page_weak"])).toEqual(["słaba jakość skanu strony"]);
  });

  it("brak flag to brak etykiet", () => {
    expect(valueSourceLabels(undefined)).toEqual([]);
    expect(valueSourceLabels(null)).toEqual([]);
    expect(valueSourceLabels([])).toEqual([]);
  });
});
