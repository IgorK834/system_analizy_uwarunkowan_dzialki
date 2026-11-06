import { afterEach, describe, expect, it, vi } from "vitest";

import { saveBlob } from "@/lib/download";

afterEach(() => vi.restoreAllMocks());

describe("saveBlob", () => {
  it("klika tymczasowy odnośnik z nazwą pliku i zwalnia adres obiektu", () => {
    const create = vi.fn(() => "blob:test");
    const revoke = vi.fn();
    vi.stubGlobal("URL", { createObjectURL: create, revokeObjectURL: revoke });
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    const blob = new Blob(["a"]);

    saveBlob(blob, "plik.csv");

    expect(create).toHaveBeenCalledWith(blob);
    expect(click).toHaveBeenCalledOnce();
    expect(revoke).toHaveBeenCalledWith("blob:test");
    expect(document.querySelector("a[download]")).toBeNull(); // odnośnik jest usuwany z DOM
    vi.unstubAllGlobals();
  });
});
