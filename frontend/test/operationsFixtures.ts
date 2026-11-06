import type { ImportDashboard, ReleaseSummary } from "@/lib/operations";

export function buildRelease(overrides: Partial<ReleaseSummary> = {}): ReleaseSummary {
  return {
    id: 7, stage: "pilot", status: "active", is_active: true, complete: true, expected: 10, succeeded: 10,
    coverage_pct: 100, manifest_sha256: "a".repeat(64), note: null, created_at: "2026-11-04T10:00:00Z", previous_id: null,
    ...overrides,
  };
}

export function buildDashboard(overrides: Partial<ImportDashboard> = {}): ImportDashboard {
  return {
    source: "pog_app",
    generated_at: "2026-11-04T12:00:00Z",
    expected_partitions: 10,
    status_counts: { succeeded: 9, blocked: 1 },
    coverage: { succeeded: 9, expected: 10, pct: 90 },
    freshness: { last_success_at: "2026-11-04T11:00:00Z", oldest_partition_success_at: "2026-11-03T11:00:00Z", lag_seconds: 3600, stale: false, refresh_interval_seconds: 86400 },
    failed_runs: { total: 4, partitions_failing: 1, top_errors: [{ code: "qa_rejected", count: 1 }] },
    counts: { items_total: 1200, bytes_total: 5 * 1024 * 1024 },
    active_release: buildRelease(),
    last_release: buildRelease({ id: 8, status: "partial", is_active: false, complete: false, succeeded: 9, coverage_pct: 90 }),
    releases: [buildRelease({ id: 8, status: "partial", is_active: false, complete: false, succeeded: 9, coverage_pct: 90, note: "QA odrzuciło 126101" }), buildRelease()],
    failing_partitions: [{ teryt: "126101", status: "blocked", error_code: "qa_rejected", consecutive_failures: 1, next_attempt_at: null }],
    alerts: [
      {
        key: "import:pog_app:health",
        state: "failing",
        emit_count: 1,
        last_emitted_at: "2026-11-04T11:30:00Z",
        detail: { coverage_pct: 1.08, expected: 462, failing_partitions: 0, error_codes: [] },
      },
    ],
    ...overrides,
  };
}
