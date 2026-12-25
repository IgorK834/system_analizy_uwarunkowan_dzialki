import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { BdotReleaseLine } from "@/components/BdotSourceLine";
import type { BdotReleaseInfo } from "@/lib/types";

const release = (id: number, teryt: string, dataAsOf: string | null): BdotReleaseInfo => ({
  data_release_id: id,
  version_label: `bdot10k-${teryt}-test`,
  teryt_powiat: teryt,
  data_as_of: dataAsOf,
  package_sha256: "a".repeat(64),
  imported_at: "2026-09-02T09:00:00Z",
});

describe("BdotReleaseLine", () => {
  it("wypisuje każde wydanie z jego datą stanu danych przy granicy powiatów", () => {
    const releases = [release(1, "1418", "2026-06-01"), release(2, "1465", null)];
    render(<BdotReleaseLine release={releases[0]} releases={releases} formatDate={(value) => value ?? null} testId="r" />);

    const items = screen.getAllByRole("listitem").map((item) => item.textContent);
    expect(items).toHaveLength(2);
    expect(items[0]).toContain("powiat 1418, stan danych na 2026-06-01");
    expect(items[1]).toContain("powiat 1465, stan danych na nieustalony");
  });

  it("dla jednego wydania zostaje pojedynczy wiersz", () => {
    const only = release(1, "1418", "2026-06-01");
    render(<BdotReleaseLine release={only} releases={[only]} formatDate={(value) => value ?? null} testId="r" />);

    expect(screen.queryByRole("list")).toBeNull();
    expect(screen.getByTestId("r").textContent).toContain("Wydanie danych: powiat 1418");
  });
});
