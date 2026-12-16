import { describe, expect, it } from "vitest";

import { createErrorTracker, isOrtoSourceError } from "@/lib/basemapFailure";

describe("wykrywanie awarii ortofotomapy", () => {
  it("zgłasza awarię dopiero po progu błędów w oknie czasu", () => {
    let t = 0;
    const tracker = createErrorTracker(3, 1000, () => t);
    expect(tracker.record()).toBe(false);
    t = 100;
    expect(tracker.record()).toBe(false);
    t = 200;
    expect(tracker.record()).toBe(true);
  });

  it("błędy rozproszone poza oknem czasu nie sumują się", () => {
    let t = 0;
    const tracker = createErrorTracker(3, 1000, () => t);
    for (const at of [0, 1500, 3000, 4500]) {
      t = at;
      expect(tracker.record()).toBe(false);
    }
  });

  it("reset czyści zebrane błędy", () => {
    const tracker = createErrorTracker(2, 1000, () => 0);
    tracker.record();
    tracker.reset();
    expect(tracker.record()).toBe(false);
    expect(tracker.record()).toBe(true);
  });

  it("używa domyślnych wartości i zegara systemowego", () => {
    const tracker = createErrorTracker();
    expect([tracker.record(), tracker.record(), tracker.record()]).toEqual([false, false, false]);
    expect(tracker.record()).toBe(true);
  });

  it("rozpoznaje tylko błędy źródła orto", () => {
    expect(isOrtoSourceError({ sourceId: "orto" })).toBe(true);
    expect(isOrtoSourceError({ sourceId: "osm" })).toBe(false);
    expect(isOrtoSourceError({})).toBe(false);
  });
});
