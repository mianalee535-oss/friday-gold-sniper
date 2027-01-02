"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { validateScanPayload, validateAuditPayload, validateLiquidityPayload, validateTransitionReplayPayload, validateEventLifecyclePayload, validateFrameworkIntelligencePayload, validateFrameworkSourceAuditPayload, validateRegimeConditionedFrameworkPayload, validateAdaptiveEvidenceWeightingPayload, validateAdaptiveWeightStabilityPayload, isSafeLiquidityPreviewFilename, MAX_IMPORT_BYTES } = require("../market-radar-dashboard/app.js");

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


function transitionFixture() {
  return {
    status: "REPLAYED", research_only: true, trade_metrics_available: false,
    transition_sequences: {
      status: "READY", research_only: true, actionable: false,
      sequences: [{
        level_index: 0, level_price: 2000, direction: "BEARISH",
        status: "RETEST_REJECTION_CONFIRMED", sweep_at: "2027-01-01T00:00:00Z",
        structure_reference: { price: 1995, pivot_time: "2026-12-31T23:40:00Z",
          confirmed_at: "2026-12-31T23:50:00Z" },
        displacement_at: "2027-01-01T00:05:00Z",
        structure_shift: { kind: "BEARISH_STRUCTURE_SHIFT", level: 1995,
          time: "2027-01-01T00:10:00Z", close_confirmed: true },
        retest_at: "2027-01-01T00:15:00Z",
        rejection_at: "2027-01-01T00:20:00Z"
      }]
    },
    transition_summary: { RETEST_REJECTION_CONFIRMED: 1 }
  };
}

test("accepts a causal research-only transition replay", () => {
  assert.equal(validateTransitionReplayPayload(transitionFixture()), true);
});

test("rejects actionable, malformed or summary-mismatched transition replay", () => {
  const base = transitionFixture();
  assert.equal(validateTransitionReplayPayload({ ...base, trade_metrics_available: true }), false);
  const actionable = structuredClone(base);
  actionable.transition_sequences.actionable = true;
  assert.equal(validateTransitionReplayPayload(actionable), false);
  const wrongCount = structuredClone(base);
  wrongCount.transition_summary.RETEST_REJECTION_CONFIRMED = 2;
  assert.equal(validateTransitionReplayPayload(wrongCount), false);
  const invalidStage = structuredClone(base);
  invalidStage.transition_sequences.sequences[0].status = "TRADE_WIN";
  assert.equal(validateTransitionReplayPayload(invalidStage), false);
  const invalidShift = structuredClone(base);
  invalidShift.transition_sequences.sequences[0].structure_shift.close_confirmed = false;
  assert.equal(validateTransitionReplayPayload(invalidShift), false);
});

test("rejects transition sequences with missing stages or non-causal stage chronology", () => {
  const mutations = [
    x => { delete x.transition_sequences.sequences[0].rejection_at; },
    x => { x.transition_sequences.sequences[0].rejection_at = x.transition_sequences.sequences[0].retest_at; },
    x => { x.transition_sequences.sequences[0].displacement_at = x.transition_sequences.sequences[0].sweep_at; },
    x => { x.transition_sequences.sequences[0].structure_reference.confirmed_at = "2027-01-01T00:01:00Z"; }
  ];
  for (const mutate of mutations) {
    const value = structuredClone(transitionFixture());
    mutate(value);
    assert.equal(validateTransitionReplayPayload(value), false);
  }
});

test("rejects transition records with invalid direction, index or timestamps", () => {
  for (const mutate of [
    x => { x.transition_sequences.sequences[0].direction = "SIDEWAYS"; },
    x => { x.transition_sequences.sequences[0].level_index = -1; },
    x => { x.transition_sequences.sequences[0].sweep_at = ""; },
    x => { x.transition_sequences.sequences[0].structure_reference.price = NaN; }
  ]) {
    const value = structuredClone(transitionFixture());
    mutate(value);
    assert.equal(validateTransitionReplayPayload(value), false);
  }
});


function lifecycleFixture() {
  return { status: "READY", research_only: true, actionable: false, lifecycle_count: 2,
    as_of: "2027-01-01T00:30:00Z",
    limitations: ["Repeated evidence is not statistical confirmation.", "Staleness is not invalidation."],
    lifecycles: [
      { level_price: 2000, level_kind: "BUY_SIDE", level_source: "EQH_CLUSTER",
        level_provenance: "M15_SWING", first_seen: "2027-01-01T00:00:00Z",
        last_seen: "2027-01-01T00:10:00Z", event_types: ["BUY_SIDE_SWEEP_REJECTION"],
        observation_count: 2, directional_observations: ["DOWN", "DOWN"],
        event_indices: [0, 1], state: "REPEATED_EVIDENCE", underlying_state: "REPEATED_EVIDENCE",
        age_seconds: 1200, stale_after_seconds: 1800, outcome: "NOT_EVALUATED", probability: null },
      { level_price: 1990, level_kind: "SELL_SIDE", level_source: "SWING_LOW",
        level_provenance: "H1_SWING", first_seen: "2026-12-31T20:00:00Z",
        last_seen: "2026-12-31T20:00:00Z", event_types: ["SELL_SIDE_SWEEP_REJECTION"],
        observation_count: 1, directional_observations: ["UP"], event_indices: [2],
        state: "STALE", underlying_state: "DEVELOPING", age_seconds: 16200,
        stale_after_seconds: 1800, outcome: "NOT_EVALUATED", probability: null }
    ] };
}
test("accepts valid lifecycle evidence with repeated and stale states", () => {
  assert.equal(validateEventLifecyclePayload(lifecycleFixture()), true);
  assert.equal(validateEventLifecyclePayload({ event_lifecycle: lifecycleFixture(),
    status: "REPLAYED", research_only: true, trade_metrics_available: false }), true);
});
test("rejects actionable, inconsistent or unsafe lifecycle evidence", () => {
  const base = lifecycleFixture();
  assert.equal(validateEventLifecyclePayload({ ...base, actionable: true }), false);
  const count = structuredClone(base); count.lifecycle_count = 3;
  assert.equal(validateEventLifecyclePayload(count), false);
  const outcome = structuredClone(base); outcome.lifecycles[0].outcome = "WIN";
  assert.equal(validateEventLifecyclePayload(outcome), false);
  const probability = structuredClone(base); probability.lifecycles[0].probability = 0.8;
  assert.equal(validateEventLifecyclePayload(probability), false);
  const stale = structuredClone(base); stale.lifecycles[1].state = "DEVELOPING";
  assert.equal(validateEventLifecyclePayload(stale), false);
  const conflict = structuredClone(base); conflict.lifecycles[0].directional_observations = ["UP", "DOWN"];
  assert.equal(validateEventLifecyclePayload(conflict), false);
  const unavailable = { status: "UNAVAILABLE", reason: "bad source", lifecycles: [],
    research_only: true, actionable: false };
  assert.equal(validateEventLifecyclePayload(unavailable), true);
});

test("rejects lifecycle timestamps, age and duplicate event-index inconsistencies", () => {
  const future = structuredClone(lifecycleFixture());
  future.lifecycles[0].last_seen = "2027-01-01T00:31:00Z";
  assert.equal(validateEventLifecyclePayload(future), false);
  const wrongAge = structuredClone(lifecycleFixture());
  wrongAge.lifecycles[0].age_seconds = 2;
  assert.equal(validateEventLifecyclePayload(wrongAge), false);
  const duplicateIndex = structuredClone(lifecycleFixture());
  duplicateIndex.lifecycles[0].event_indices = [0, 0];
  assert.equal(validateEventLifecyclePayload(duplicateIndex), false);
  const missingAsOf = structuredClone(lifecycleFixture());
  delete missingAsOf.as_of;
  assert.equal(validateEventLifecyclePayload(missingAsOf), false);
});


function frameworkFixture() {
  const asOf = "2027-01-01T00:22:00Z";
  return { status: "READY", as_of: asOf, alignment: "ALIGNED_BULLISH",
    direction: "BULLISH", framework_count: 2, directional_framework_count: 2,
    research_only: true, actionable: false,
    limitations: ["Agreement is not statistical independence."],
    frameworks: [
      { framework: "AUCTION", state: "DIRECTIONAL", direction: "BULLISH",
        observation_count: 1, active_count: 1, stale_count: 0,
        directions: ["BULLISH"], observation_ids: ["a1"] },
      { framework: "STRUCTURE", state: "DIRECTIONAL", direction: "BULLISH",
        observation_count: 1, active_count: 1, stale_count: 0,
        directions: ["BULLISH"], observation_ids: ["s1"] }
    ],
    observations: [
      { framework: "AUCTION", direction: "BULLISH", observation_id: "a1",
        observed_at: "2027-01-01T00:20:00Z", classification: "ABOVE_VALUE",
        source_id: "profile-1", provenance: "PROFILE_V1", timeframe: "M15",
        age_seconds: 120, stale_after_seconds: 1800, state: "ACTIVE" },
      { framework: "STRUCTURE", direction: "BULLISH", observation_id: "s1",
        observed_at: "2027-01-01T00:21:00Z", classification: "BULLISH_BOS",
        source_id: "ohlc-1", provenance: "OHLC_V1", timeframe: "M5",
        age_seconds: 60, stale_after_seconds: 1800, state: "ACTIVE" }
    ] };
}
test("accepts valid multi-framework agreement and replay envelope", () => {
  const value = frameworkFixture();
  assert.equal(validateFrameworkIntelligencePayload(value), true);
  assert.equal(validateFrameworkIntelligencePayload({ framework_intelligence: value,
    status: "REPLAYED", research_only: true }), true);
});
test("rejects cross-framework count, direction, provenance and actionable mismatches", () => {
  const base = frameworkFixture();
  assert.equal(validateFrameworkIntelligencePayload({ ...base, actionable: true }), false);
  const wrongCount = structuredClone(base); wrongCount.framework_count = 3;
  assert.equal(validateFrameworkIntelligencePayload(wrongCount), false);
  const badSource = structuredClone(base); badSource.observations[0].provenance = "";
  assert.equal(validateFrameworkIntelligencePayload(badSource), false);
  const badDirection = structuredClone(base); badDirection.alignment = "ALIGNED_BEARISH";
  assert.equal(validateFrameworkIntelligencePayload(badDirection), false);
  const duplicate = structuredClone(base); duplicate.observations[1].observation_id = "a1";
  assert.equal(validateFrameworkIntelligencePayload(duplicate), false);
});
test("rejects stale and future-dated framework observations when their state is inconsistent", () => {
  const future = structuredClone(frameworkFixture());
  future.observations[0].observed_at = "2027-01-01T00:23:00Z";
  assert.equal(validateFrameworkIntelligencePayload(future), false);
  const stale = structuredClone(frameworkFixture());
  stale.observations[0].state = "STALE";
  assert.equal(validateFrameworkIntelligencePayload(stale), false);
});

test("rejects duplicate framework observation references and malformed limitations", () => {
  const duplicate = structuredClone(frameworkFixture());
  duplicate.frameworks[0].observation_ids = ["a1", "a1"];
  assert.equal(validateFrameworkIntelligencePayload(duplicate), false);
  const badNote = structuredClone(frameworkFixture());
  badNote.limitations = [null];
  assert.equal(validateFrameworkIntelligencePayload(badNote), false);
});

function sourceAuditFixture() {
  return { status: "READY", research_only: true, actionable: false,
    independent_source_groups: 1,
    groups: [{ group_id: 1, source_families: ["chart", "ohlc"],
      frameworks: ["AUCTION", "STRUCTURE"], shared_input_ids: ["gold-m5-1"] }],
    frameworks: [
      { framework: "AUCTION", source_families: ["chart"], independence_state: "SHARED_INPUTS" },
      { framework: "STRUCTURE", source_families: ["ohlc"], independence_state: "SHARED_INPUTS" }
    ], unknown_frameworks: [], shared_source_families: [],
    overlap_pairs: [{ source_families: ["chart", "ohlc"], shared_input_ids: ["gold-m5-1"] }],
    limitations: ["Attested source links do not prove statistical independence."]
  };
}
test("accepts valid framework source dependence audit and replay envelope", () => {
  const fixture = sourceAuditFixture();
  assert.equal(validateFrameworkSourceAuditPayload(fixture), true);
  assert.equal(validateFrameworkSourceAuditPayload({ framework_source_audit: fixture }), true);
});
test("rejects source audit with inconsistent groups, missing input IDs or invented independence", () => {
  const badGroup = structuredClone(sourceAuditFixture());
  badGroup.independent_source_groups = 2;
  assert.equal(validateFrameworkSourceAuditPayload(badGroup), false);
  const badOverlap = structuredClone(sourceAuditFixture());
  badOverlap.overlap_pairs[0].shared_input_ids = [];
  assert.equal(validateFrameworkSourceAuditPayload(badOverlap), false);
  const badState = structuredClone(sourceAuditFixture());
  badState.frameworks[0].independence_state = "INDEPENDENT";
  assert.equal(validateFrameworkSourceAuditPayload(badState), false);
});
test("keeps unavailable source independence explicitly unknown", () => {
  assert.equal(validateFrameworkSourceAuditPayload({ status: "UNAVAILABLE",
    reason: "Registry missing.", independent_source_groups: null,
    research_only: true, actionable: false }), true);
});

function adaptiveWeightStabilityFixture() {
  return { status: "MEASURED", regime: "TRENDING_UP", snapshot_count: 3,
    comparison_count: 2, max_abs_weight_drift: 0.15,
    mean_pairwise_max_abs_weight_drift: 0.1, caller_tolerance: 0.2,
    tolerance_assessment: "WITHIN_CALLER_TOLERANCE",
    research_only: true, actionable: false, probabilities_available: false,
    comparisons: [{ from_as_of: "2027-01-01T00:00:00Z", to_as_of: "2027-01-02T00:00:00Z",
      from_sample_count: 20, to_sample_count: 22, max_abs_weight_drift: 0.05,
      mean_abs_weight_drift: 0.05, top_source_group_changed: false,
      group_weight_deltas: { "1": -0.05, "2": 0.05 } },
    { from_as_of: "2027-01-02T00:00:00Z", to_as_of: "2027-01-03T00:00:00Z",
      from_sample_count: 22, to_sample_count: 25, max_abs_weight_drift: 0.15,
      mean_abs_weight_drift: 0.15, top_source_group_changed: true,
      group_weight_deltas: { "1": 0.15, "2": -0.15 } }],
    methodology: ["Only chronological snapshots are compared."] };
}
test("accepts measured adaptive weight stability drift", () => {
  const fixture = adaptiveWeightStabilityFixture();
  assert.equal(validateAdaptiveWeightStabilityPayload(fixture), true);
  assert.equal(validateAdaptiveWeightStabilityPayload({ adaptive_weight_stability: fixture }), true);
});
test("rejects inconsistent adaptive stability count, tolerance and flags", () => {
  const badCount = structuredClone(adaptiveWeightStabilityFixture());
  badCount.comparison_count = 3;
  assert.equal(validateAdaptiveWeightStabilityPayload(badCount), false);
  const badTolerance = structuredClone(adaptiveWeightStabilityFixture());
  badTolerance.caller_tolerance = null;
  assert.equal(validateAdaptiveWeightStabilityPayload(badTolerance), false);
  const actionable = structuredClone(adaptiveWeightStabilityFixture());
  actionable.actionable = true;
  assert.equal(validateAdaptiveWeightStabilityPayload(actionable), false);
});
test("accepts unavailable adaptive stability without a verdict", () => {
  assert.equal(validateAdaptiveWeightStabilityPayload({ status: "INSUFFICIENT_HISTORY",
    reason: "Need three snapshots.", comparisons: [], research_only: true,
    actionable: false, probabilities_available: false }), true);
});

function adaptiveEvidenceFixture() {
  return { status: "READY", as_of: "2027-01-02T00:00:00+00:00",
    regime: "TRENDING_UP", sample_count: 20, eligible_source_group_count: 1,
    excluded_source_group_count: 1, research_only: true, actionable: false,
    probabilities_available: false,
    weights: [{ source_group_id: 1, frameworks: ["AUCTION", "STRUCTURE"],
      weight: 1, completed_independent_blocks: 20, direction_match_count: 15,
      unsuccessful_count: 5, smoothed_reliability: 0.75 }],
    methodology: ["Only completed labels at or before as_of are used."] };
}
test("accepts normalized adaptive source-group evidence weights", () => {
  const fixture = adaptiveEvidenceFixture();
  assert.equal(validateAdaptiveEvidenceWeightingPayload(fixture), true);
  assert.equal(validateAdaptiveEvidenceWeightingPayload({ adaptive_evidence_weights: fixture }), true);
});
test("accepts low but valid smoothed reliability without clamping it", () => {
  const fixture = structuredClone(adaptiveEvidenceFixture());
  fixture.weights[0].smoothed_reliability = 0.02;
  assert.equal(validateAdaptiveEvidenceWeightingPayload(fixture), true);
});
test("rejects unnormalized, duplicate or actionable adaptive weights", () => {
  const badTotal = structuredClone(adaptiveEvidenceFixture());
  badTotal.weights[0].weight = 0.8;
  assert.equal(validateAdaptiveEvidenceWeightingPayload(badTotal), false);
  const badFlag = structuredClone(adaptiveEvidenceFixture());
  badFlag.actionable = true;
  assert.equal(validateAdaptiveEvidenceWeightingPayload(badFlag), false);
  const badCount = structuredClone(adaptiveEvidenceFixture());
  badCount.weights[0].unsuccessful_count = 9;
  assert.equal(validateAdaptiveEvidenceWeightingPayload(badCount), false);
});
test("accepts unavailable adaptive weights without inventing fallbacks", () => {
  assert.equal(validateAdaptiveEvidenceWeightingPayload({ status: "INSUFFICIENT_HISTORY",
    reason: "No group meets minimum sample count.", weights: [], sample_count: 0,
    research_only: true, actionable: false, probabilities_available: false }), true);
});

function regimeConditionedFixture() {
  return { status: "READY", timeframe: "M5", horizon_bars: 12,
    research_only: true, probabilities_available: false, trade_metrics_available: false,
    summary: { base_sample_count: 20, regime_conditioned_sample_count: 20,
      skipped_regime_warmup_count: 0, regime_count: 1, directional_predictions: 12,
      missed_directional_moves: 2 },
    groups: [{ regime: "TRENDING_UP", sample_count: 20, completed_sample_count: 20,
      aligned_prediction_count: 12, direction_match_count: 8, direction_mismatch_count: 2,
      no_follow_through_count: 2, missed_directional_move_count: 2,
      directional_accuracy: 0.8, false_directional_rate: 0.166667,
      alignment_coverage: 0.6, conflicted_count: 1 }],
    methodology: ["Decision-time regime uses closed candles only."] };
}
test("accepts regime-conditioned framework validation and replay envelope", () => {
  const fixture = regimeConditionedFixture();
  assert.equal(validateRegimeConditionedFrameworkPayload(fixture), true);
  assert.equal(validateRegimeConditionedFrameworkPayload({
    regime_conditioned_framework_validation: fixture }), true);
});
test("rejects regime metrics with impossible counts or actionable flags", () => {
  const badCount = structuredClone(regimeConditionedFixture());
  badCount.groups[0].direction_match_count = 13;
  assert.equal(validateRegimeConditionedFrameworkPayload(badCount), false);
  const actionable = structuredClone(regimeConditionedFixture());
  actionable.trade_metrics_available = true;
  assert.equal(validateRegimeConditionedFrameworkPayload(actionable), false);
});
test("accepts explicit insufficient-history state without inventing metrics", () => {
  assert.equal(validateRegimeConditionedFrameworkPayload({
    status: "INSUFFICIENT_HISTORY", reason: "No valid decision-time regimes.",
    groups: [], research_only: true, probabilities_available: false,
    trade_metrics_available: false }), true);
});
