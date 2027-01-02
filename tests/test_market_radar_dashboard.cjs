"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { validateScanPayload, validateAuditPayload, validateLiquidityPayload, isSafeLiquidityPreviewFilename, MAX_IMPORT_BYTES } = require("../market-radar-dashboard/app.js");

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
    summary: { HIT_TARGET: 1, HIT_STOP: 0, EXPIRED: 0, AMBIGUOUS: 0, INCOMPLETE: 0 },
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

test("accepts a valid research-only liquidity intelligence snapshot", () => {
  assert.equal(validateLiquidityPayload({
    status: "READY", research_only: true, actionable: false,
    multi_timeframe_alignment: { status: "INSUFFICIENT", bias: "UNAVAILABLE",
      timeframe_directions: { M5: "NEUTRAL" }, timeframes_observed: 1 },
    timeframes: { M5: {
      status: "READY", last_closed_candle: "2027-01-01T00:00:00+00:00",
      liquidity: { active_count: 1, swept_count: 1, accepted_break_count: 0,
        levels: [
          { kind: "BUY_SIDE", price: 2000, source: "EQH_CLUSTER",
            state: "SWEPT_RECLAIMED", formed_at: "2027-01-01T00:00:00+00:00",
            confirmed_at: "2027-01-01T00:10:00+00:00" },
          { kind: "SELL_SIDE", price: 1998, source: "CONFIRMED_SWING_LOW",
            state: "ACTIVE", formed_at: "2027-01-01T00:05:00+00:00",
            confirmed_at: "2027-01-01T00:15:00+00:00" }
        ] },
      structure: { events: [{ kind: "BULLISH_CHOCH", level: 2001,
        time: "2027-01-01T00:15:00+00:00" }] },
      zones: [{ kind: "BULL_OB", low: 1998, high: 2000, state: "MITIGATED", fill_status: "PARTIALLY_FILLED",
        bars_since_confirmation: 12, touches: 2, max_fill_ratio: 0.65,
        first_mitigation: "2027-01-01T00:20:00+00:00",
        last_mitigation: "2027-01-01T00:25:00+00:00",
        invalidation_time: null,
        lifecycle: [{ event: "FIRST_TOUCH", time: "2027-01-01T00:20:00+00:00" }] }],
      zone_relationships: [],
      trap_hypotheses: [{ kind: "BEARISH_TRAP", level: 2000,
        time: "2027-01-01T00:15:00+00:00" }]
    } }
  }), true);
});

test("accepts protected swing levels and failed-break lifecycle evidence", () => {
  const level = { kind: "BUY_SIDE", price: 2000, source: "TEST",
    state: "BREAK_RECLAIMED", formed_at: "t0", confirmed_at: "t1",
    break: { time: "t2", reclaimed_at: "t3", outcome: "FAILED_BREAK_RECLAIMED" } };
  const payload = {
    status: "READY", research_only: true, actionable: false,
    multi_timeframe_alignment: { status: "INSUFFICIENT", bias: "UNAVAILABLE",
      timeframe_directions: { M5: "NEUTRAL" }, timeframes_observed: 1 },
    timeframes: { M5: { status: "READY", last_closed_candle: "t3",
      liquidity: { levels: [level], active_count: 0, swept_count: 0,
        accepted_break_count: 0, failed_break_count: 1 },
      structure: { prior_direction: "BULLISH", events: [],
        protected_swings: { direction: "BULLISH", status: "READY",
          protected_low: { price: 1990, formed_at: "t0", confirmed_at: "t1" },
          protected_high: null } },
      zones: [], zone_relationships: [],
      trap_hypotheses: [{ kind: "FAILED_BREAK_RECLAIMED", level: 2000, time: "t2" }] } }
  };
  assert.equal(validateLiquidityPayload(payload), true);
});

test("rejects actionable or malformed liquidity intelligence snapshots", () => {
  const base = { status: "READY", research_only: true, actionable: false,
    multi_timeframe_alignment: { status: "INSUFFICIENT", bias: "UNAVAILABLE",
      timeframe_directions: { M5: "NEUTRAL" }, timeframes_observed: 1 },
    timeframes: { M5: { status: "READY", last_closed_candle: "t",
      liquidity: { levels: [], active_count: 0, swept_count: 0, accepted_break_count: 0 },
      structure: { events: [] }, zones: [], zone_relationships: [], trap_hypotheses: [] } } };
  assert.equal(validateLiquidityPayload({ ...base, actionable: true }), false);
  assert.equal(validateLiquidityPayload({ ...base, multi_timeframe_alignment: {
    ...base.multi_timeframe_alignment, timeframes_observed: 2 } }), false);
  assert.equal(validateLiquidityPayload({ ...base, timeframes: { M1: base.timeframes.M5 } }), false);
  assert.equal(validateLiquidityPayload({ ...base, timeframes: { M5: { ...base.timeframes.M5,
    liquidity: { levels: [{ kind: "BUY_SIDE", price: NaN }] } } } }), false);
  assert.equal(validateLiquidityPayload({ ...base, timeframes: { M5: { ...base.timeframes.M5,
    zones: [{ kind: "BULL_OB", low: 2010, high: 2000, state: "ACTIVE" }] } } }), false);
});

test("rejects liquidity snapshots whose summary counts disagree with level states", () => {
  const base = { status: "READY", research_only: true, actionable: false,
    multi_timeframe_alignment: { status: "INSUFFICIENT", bias: "UNAVAILABLE",
      timeframe_directions: { M5: "NEUTRAL" }, timeframes_observed: 1 },
    timeframes: { M5: { status: "READY", last_closed_candle: "t",
      liquidity: { levels: [{ kind: "BUY_SIDE", price: 2000, source: "TEST",
        state: "ACTIVE", formed_at: "t", confirmed_at: "t" }],
        active_count: 0, swept_count: 1, accepted_break_count: 0 },
      structure: { events: [] }, zones: [], zone_relationships: [], trap_hypotheses: [] } } };
  assert.equal(validateLiquidityPayload(base), false);
});

test("rejects liquidity snapshots with missing summary counters", () => {
  const base = { status: "READY", research_only: true, actionable: false,
    timeframes: { M5: { status: "READY", last_closed_candle: "t",
      liquidity: { levels: [], active_count: 0, swept_count: 0, accepted_break_count: 0 },
      structure: { events: [] }, zones: [], zone_relationships: [], trap_hypotheses: [] } } };
  const broken = structuredClone(base);
  delete broken.timeframes.M5.liquidity.swept_count;
  assert.equal(validateLiquidityPayload(broken), false);
});

test("restricts read-only liquidity preview to safe local JSON filenames", () => {
  assert.equal(isSafeLiquidityPreviewFilename("liquidity-intelligence-report.json"), true);
  assert.equal(isSafeLiquidityPreviewFilename("../secrets.json"), false);
  assert.equal(isSafeLiquidityPreviewFilename("https://example.com/data.json"), false);
  assert.equal(isSafeLiquidityPreviewFilename("report.json?x=1"), false);
});

test("rejects zone lifecycle diagnostics outside valid bounds", () => {
  const base = { status: "READY", research_only: true, actionable: false,
    multi_timeframe_alignment: { status: "INSUFFICIENT", bias: "UNAVAILABLE",
      timeframe_directions: { M5: "NEUTRAL" }, timeframes_observed: 1 },
    timeframes: { M5: { status: "READY", last_closed_candle: "t",
      liquidity: { levels: [], active_count: 0, swept_count: 0, accepted_break_count: 0 },
      structure: { events: [] },
      zones: [{ kind: "BULL_FVG", low: 10, high: 12, state: "MITIGATED", fill_status: "PARTIALLY_FILLED",
        bars_since_confirmation: 4, touches: 1, max_fill_ratio: 0.5, first_mitigation: "t",
        last_mitigation: "t", invalidation_time: null,
        lifecycle: [{ event: "FIRST_TOUCH", time: "t" }] }],
      zone_relationships: [],
      trap_hypotheses: [] } } };
  assert.equal(validateLiquidityPayload(base), true);
  const overfilled = structuredClone(base);
  overfilled.timeframes.M5.zones[0].max_fill_ratio = 1.01;
  assert.equal(validateLiquidityPayload(overfilled), false);
  const missingLifecycle = structuredClone(base);
  delete missingLifecycle.timeframes.M5.zones[0].lifecycle;
  assert.equal(validateLiquidityPayload(missingLifecycle), false);
});

test("rejects invalid zone freshness classifications and negative age", () => {
  const base = { status: "READY", research_only: true, actionable: false,
    multi_timeframe_alignment: { status: "INSUFFICIENT", bias: "UNAVAILABLE",
      timeframe_directions: { M5: "NEUTRAL" }, timeframes_observed: 1 },
    timeframes: { M5: { status: "READY", last_closed_candle: "t",
      liquidity: { levels: [], active_count: 0, swept_count: 0, accepted_break_count: 0 },
      structure: { events: [] },
      zones: [{ kind: "BULL_FVG", low: 10, high: 12, state: "MITIGATED",
        fill_status: "PARTIALLY_FILLED", bars_since_confirmation: 2,
        touches: 1, max_fill_ratio: 0.5, first_mitigation: "t",
        last_mitigation: "t", invalidation_time: null,
        lifecycle: [{ event: "FIRST_TOUCH", time: "t" }] }],
      zone_relationships: [],
      trap_hypotheses: [] } } };
  assert.equal(validateLiquidityPayload(base), true);
  const badStatus = structuredClone(base);
  badStatus.timeframes.M5.zones[0].fill_status = "GREAT";
  assert.equal(validateLiquidityPayload(badStatus), false);
  const badAge = structuredClone(base);
  badAge.timeframes.M5.zones[0].bars_since_confirmation = -1;
  assert.equal(validateLiquidityPayload(badAge), false);
});

test("validates zone relationship references and overlap evidence", () => {
  const base = { status: "READY", research_only: true, actionable: false,
    multi_timeframe_alignment: { status: "INSUFFICIENT", bias: "UNAVAILABLE",
      timeframe_directions: { M5: "NEUTRAL" }, timeframes_observed: 1 },
    timeframes: { M5: { status: "READY", last_closed_candle: "t",
      liquidity: { levels: [], active_count: 0, swept_count: 0, accepted_break_count: 0 },
      structure: { events: [] },
      zones: [
        { kind: "DEMAND", low: 10, high: 12, state: "ACTIVE",
          fill_status: "UNTOUCHED", bars_since_confirmation: 3, touches: 0,
          max_fill_ratio: 0, first_mitigation: null, last_mitigation: null,
          invalidation_time: null, lifecycle: [] },
        { kind: "BULL_FVG", low: 11, high: 13, state: "MITIGATED",
          fill_status: "PARTIALLY_FILLED", bars_since_confirmation: 2, touches: 1,
          max_fill_ratio: 0.5, first_mitigation: "t", last_mitigation: "t",
          invalidation_time: null, lifecycle: [{ event: "FIRST_TOUCH", time: "t" }] }
      ],
      zone_relationships: [{ left_zone_index: 0, right_zone_index: 1,
        relationship: "BULLISH_CONFLUENCE", overlap_low: 11, overlap_high: 12,
        overlap_ratio: 0.5 }],
      trap_hypotheses: [] } } };
  assert.equal(validateLiquidityPayload(base), true);
  const badIndex = structuredClone(base);
  badIndex.timeframes.M5.zone_relationships[0].right_zone_index = 8;
  assert.equal(validateLiquidityPayload(badIndex), false);
  const badOverlap = structuredClone(base);
  badOverlap.timeframes.M5.zone_relationships[0].overlap_low = 13;
  assert.equal(validateLiquidityPayload(badOverlap), false);
});
