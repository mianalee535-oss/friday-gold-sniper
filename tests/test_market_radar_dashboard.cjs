"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { validateScanPayload, validateAuditPayload, MAX_IMPORT_BYTES } = require("../market-radar-dashboard/app.js");

test("accepts a valid research-only Radar scan", () => {
  assert.equal(validateScanPayload({
    status: "SCANNED", research_only: true, actionable: false,
    events: [{ event_id: "abc123", event_type: "LEVEL_PROXIMITY",
      time: "2027-01-01T00:00:00+00:00", evidence: { distance_points: 2 },
      interpretation: "Price is near a mapped level.", research_only: true, actionable: false }]
  }), true);
});

test("rejects actionable or malformed Radar scan payloads", () => {
  const base = { status: "SCANNED", research_only: true, actionable: false, events: [] };
  assert.equal(validateScanPayload({ ...base, actionable: true }), false);
  assert.equal(validateScanPayload({ ...base, events: [{ event_id: "x" }] }), false);
  assert.equal(validateScanPayload({ ...base, status: "OK" }), false);
  assert.equal(validateScanPayload({ ...base, events: Array(5001).fill({}) }), false);
});

test("accepts an audited research-only outcome report", () => {
  assert.equal(validateAuditPayload({
    status: "AUDITED", research_only: true, actionable: false,
    summary: { HIT_TARGET: 1, HIT_STOP: 1, EXPIRED: 0, AMBIGUOUS: 1, INCOMPLETE: 0 },
    outcomes: [{ prediction_id: "p1", outcome: "HIT_TARGET", bars_observed: 2, horizon_bars: 3 }]
  }), true);
});

test("rejects invalid outcome labels, negative counts and actionable reports", () => {
  const base = { status: "AUDITED", research_only: true, actionable: false,
    summary: { HIT_TARGET: 0, HIT_STOP: 0, EXPIRED: 0, AMBIGUOUS: 0, INCOMPLETE: 0 },
    outcomes: [] };
  assert.equal(validateAuditPayload({ ...base, actionable: true }), false);
  assert.equal(validateAuditPayload({ ...base, summary: { ...base.summary, HIT_STOP: -1 } }), false);
  assert.equal(validateAuditPayload({ ...base, outcomes: [{ prediction_id: "p", outcome: "WIN", bars_observed: 1, horizon_bars: 2 }] }), false);
  assert.equal(validateAuditPayload({ ...base, outcomes: [{ prediction_id: "p", outcome: "EXPIRED", bars_observed: -1, horizon_bars: 2 }] }), false);
  assert.equal(validateAuditPayload({ ...base, summary: { ...base.summary, HIT_TARGET: 1 } }), false);
  assert.equal(validateAuditPayload({ ...base, outcomes: [
    { prediction_id: "p", outcome: "EXPIRED", bars_observed: 1, horizon_bars: 2 },
    { prediction_id: "p", outcome: "EXPIRED", bars_observed: 1, horizon_bars: 2 }
  ] }), false);
});

test("keeps the local import size bounded", () => {
  assert.equal(MAX_IMPORT_BYTES, 10 * 1024 * 1024);
});
