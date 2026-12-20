import type { ReviewEntry, ReviewQueue } from "@/lib/mpzpReview";

export function buildEntry(overrides: Partial<ReviewEntry> = {}): ReviewEntry {
  return {
    value_id: 11,
    act_key: "krakow-1",
    teryt: "1261011",
    version_id: 3,
    zone_symbol: "1MN",
    parameter_name: "max_building_height",
    review_status: "needs_review",
    review_flags: ["manual_review_required", "ocr_page_weak"],
    value: 12,
    unit: "m",
    raw_value: "12 m",
    page_number: 4,
    quote: "wysokość zabudowy nie większa niż 12 m <b>pogrubione</b>",
    char_start: 100,
    char_end: 150,
    confidence: 0.62,
    document_url: "https://example.test/a.pdf",
    read_at: "2026-12-01T10:00:00Z",
    extraction_method: "ocr",
    has_evidence: true,
    page_quality: "weak",
    act_request_count: 5,
    ...overrides,
  };
}

export function buildQueue(entries: ReviewEntry[] = [buildEntry(), buildEntry({ value_id: 12, parameter_name: "max_intensity", value: 1.2, unit: null, page_quality: null, has_evidence: false, extraction_method: "pdfplumber", review_flags: ["conflict"], act_request_count: 0 })]): ReviewQueue {
  return { entries, counts: { needs_review: entries.length } };
}
