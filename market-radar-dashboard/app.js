"use strict";
// Dashboard schema regressions are exercised by the screenshot workflow before capture.
// Local-only evidence viewer. It never creates quotes, signals or predictions.
if (typeof document !== "undefined") {
  document.documentElement.dataset.radarMode = "research-only";
}

const MAX_IMPORT_BYTES = 10 * 1024 * 1024;
const OUTCOMES = new Set(["HIT_TARGET", "HIT_STOP", "EXPIRED", "AMBIGUOUS", "INCOMPLETE"]);

function isRecord(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function validateScanPayload(payload) {
  if (!isRecord(payload) || !["SCANNED", "SCANNED_LEVELS_UNAVAILABLE"].includes(payload.status)
      || payload.research_only !== true || payload.actionable !== false
      || !Array.isArray(payload.events) || payload.events.length > 5000) return false;
  return payload.events.every(event => isRecord(event)
    && typeof event.event_id === "string" && event.event_id.length > 0
    && typeof event.event_type === "string" && event.event_type.length > 0
    && typeof event.time === "string" && event.time.length > 0
    && isRecord(event.evidence)
    && typeof event.interpretation === "string"
    && event.research_only === true && event.actionable === false);
}

function validateAuditPayload(payload) {
  if (!isRecord(payload) || payload.status !== "AUDITED"
      || payload.research_only !== true || payload.actionable !== false
      || !Array.isArray(payload.outcomes) || payload.outcomes.length > 100000
      || !isRecord(payload.summary)) return false;
  const summaryKeys = ["HIT_TARGET", "HIT_STOP", "EXPIRED", "AMBIGUOUS", "INCOMPLETE"];
  if (!summaryKeys.every(key => Number.isInteger(payload.summary[key]) && payload.summary[key] >= 0)) return false;
  const seen = new Set();
  const actual = { HIT_TARGET: 0, HIT_STOP: 0, EXPIRED: 0, AMBIGUOUS: 0, INCOMPLETE: 0 };
  for (const item of payload.outcomes) {
    if (!isRecord(item) || typeof item.prediction_id !== "string"
        || !item.prediction_id || seen.has(item.prediction_id)
        || !OUTCOMES.has(item.outcome)
        || !Number.isInteger(item.bars_observed) || item.bars_observed < 0
        || !Number.isInteger(item.horizon_bars) || item.horizon_bars < 1
        || item.bars_observed > item.horizon_bars) return false;
    seen.add(item.prediction_id);
    actual[item.outcome] += 1;
  }
  return summaryKeys.every(key => actual[key] === payload.summary[key]);
}

function element(tag, className, value) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (value !== undefined) node.textContent = String(value);
  return node;
}

function renderScan(payload, root) {
  root.replaceChildren();
  if (payload.events.length === 0) {
    root.append(element("p", "empty-hint", "Valid scan imported. No events were recorded."));
    return;
  }
  payload.events.slice(0, 100).forEach(event => {
    const row = element("article", "result-row");
    row.append(element("strong", "", event.event_type));
    row.append(element("p", "", event.interpretation));
    row.append(element("span", "result-meta", event.time + " · " + event.event_id));
    root.append(row);
  });
  if (payload.events.length > 100) {
    root.append(element("p", "empty-hint", "Showing first 100 of " + payload.events.length + " events."));
  }
}

function renderAudit(payload, root) {
  root.replaceChildren();
  const counts = element("div", "audit-counts");
  ["HIT_TARGET", "HIT_STOP", "EXPIRED", "AMBIGUOUS", "INCOMPLETE"].forEach(key => {
    const tile = element("div", "audit-count");
    tile.append(element("span", "", key.replaceAll("_", " ")));
    tile.append(element("b", "", payload.summary[key]));
    counts.append(tile);
  });
  root.append(counts);
  const resolved = payload.summary.HIT_TARGET + payload.summary.HIT_STOP;
  const rate = resolved ? (payload.summary.HIT_TARGET / resolved * 100).toFixed(1) + "%" : "Not established";
  root.append(element("p", "result-meta", "Target rate among resolved target/stop outcomes: " + rate));
  root.append(element("p", "empty-hint", "This is a historical audit summary, not a forecast."));
}

async function importJsonFile(file, statusNode, validate, render, resultNode, label) {
  if (!file) return;
  if (file.size > MAX_IMPORT_BYTES) {
    statusNode.textContent = "Rejected: file exceeds 10 MB.";
    return;
  }
  try {
    const payload = JSON.parse(await file.text());
    if (!validate(payload)) throw new Error("File does not match the required research-only schema.");
    render(payload, resultNode);
    statusNode.textContent = "Validated locally: " + file.name;
  } catch (error) {
    resultNode.replaceChildren();
    statusNode.textContent = "Import rejected: " + (error instanceof Error ? error.message : "Invalid JSON.");
  }
}

function validateLiquidityPayload(payload) {
  if (!isRecord(payload) || payload.status !== "READY"
      || payload.research_only !== true || payload.actionable !== false
      || !isRecord(payload.timeframes)) return false;
  const keys = Object.keys(payload.timeframes);
  if (!keys.length || keys.length > 4 || keys.some(key => !["M5", "M15", "H1", "H4"].includes(key))) return false;
  const alignment = payload.multi_timeframe_alignment;
  if (!isRecord(alignment) || !["ALIGNED", "DISAGREEMENT", "INSUFFICIENT"].includes(alignment.status)
      || !["BULLISH", "BEARISH", "MIXED", "UNAVAILABLE"].includes(alignment.bias)
      || !isRecord(alignment.timeframe_directions)
      || !Number.isInteger(alignment.timeframes_observed)
      || alignment.timeframes_observed !== keys.length
      || Object.keys(alignment.timeframe_directions).length !== keys.length
      || keys.some(key => !["BULLISH", "BEARISH", "NEUTRAL"].includes(alignment.timeframe_directions[key]))) return false;
  return keys.every(key => {
    const item = payload.timeframes[key];
    if (!isRecord(item) || item.status !== "READY"
        || typeof item.last_closed_candle !== "string"
        || !isRecord(item.liquidity) || !Array.isArray(item.liquidity.levels)
        || item.liquidity.levels.length > 500
        || !["active_count", "swept_count", "accepted_break_count"].every(name =>
          Number.isInteger(item.liquidity[name]) && item.liquidity[name] >= 0)
        || (item.liquidity.failed_break_count !== undefined
          && (!Number.isInteger(item.liquidity.failed_break_count) || item.liquidity.failed_break_count < 0))
        || !isRecord(item.structure) || !Array.isArray(item.structure.events)
        || !Array.isArray(item.zones) || item.zones.length > 100
        || !Array.isArray(item.zone_relationships) || item.zone_relationships.length > 5000
        || !Array.isArray(item.trap_hypotheses) || item.trap_hypotheses.length > 500) return false;
    const validLevels = item.liquidity.levels.every(level => isRecord(level)
      && ["BUY_SIDE", "SELL_SIDE"].includes(level.kind)
      && typeof level.price === "number" && Number.isFinite(level.price) && level.price > 0
      && typeof level.source === "string" && typeof level.state === "string"
      && ["ACTIVE", "SWEPT_RECLAIMED", "BROKEN_ACCEPTED", "BREAK_RECLAIMED"].includes(level.state)
      && typeof level.formed_at === "string" && typeof level.confirmed_at === "string");
    const validZones = item.zones.every(zone => isRecord(zone)
      && typeof zone.kind === "string" && typeof zone.low === "number"
      && Number.isFinite(zone.low) && typeof zone.high === "number"
      && Number.isFinite(zone.high) && zone.low <= zone.high
      && ["ACTIVE", "MITIGATED", "INVALIDATED"].includes(zone.state)
      && ["UNTOUCHED", "PARTIALLY_FILLED", "FULLY_PENETRATED", "INVALIDATED"].includes(zone.fill_status)
      && Number.isInteger(zone.bars_since_confirmation) && zone.bars_since_confirmation >= 0
      && Number.isInteger(zone.touches) && zone.touches >= 0
      && typeof zone.max_fill_ratio === "number" && Number.isFinite(zone.max_fill_ratio)
      && zone.max_fill_ratio >= 0 && zone.max_fill_ratio <= 1
      && (zone.first_mitigation === null || typeof zone.first_mitigation === "string")
      && (zone.last_mitigation === null || typeof zone.last_mitigation === "string")
      && (zone.invalidation_time === null || typeof zone.invalidation_time === "string")
      && Array.isArray(zone.lifecycle)
      && zone.lifecycle.every(event => isRecord(event)
        && ["FIRST_TOUCH", "INVALIDATED"].includes(event.event)
        && typeof event.time === "string"));
    const validRelationships = item.zone_relationships.every(link => isRecord(link)
      && Number.isInteger(link.left_zone_index) && link.left_zone_index >= 0
      && link.left_zone_index < item.zones.length
      && Number.isInteger(link.right_zone_index) && link.right_zone_index > link.left_zone_index
      && link.right_zone_index < item.zones.length
      && ["BULLISH_CONFLUENCE", "BEARISH_CONFLUENCE", "DIRECTIONAL_CONFLICT"].includes(link.relationship)
      && typeof link.overlap_low === "number" && Number.isFinite(link.overlap_low)
      && typeof link.overlap_high === "number" && Number.isFinite(link.overlap_high)
      && link.overlap_low < link.overlap_high
      && typeof link.overlap_ratio === "number" && Number.isFinite(link.overlap_ratio)
      && link.overlap_ratio > 0 && link.overlap_ratio <= 1);
    const validStructure = item.structure.events.every(event => isRecord(event)
      && typeof event.kind === "string" && typeof event.time === "string"
      && typeof event.level === "number" && Number.isFinite(event.level));
    const validTraps = item.trap_hypotheses.every(event => isRecord(event)
      && typeof event.kind === "string" && typeof event.time === "string"
      && typeof event.level === "number" && Number.isFinite(event.level));
    const actualCounts = {
      active_count: item.liquidity.levels.filter(level => level.state === "ACTIVE").length,
      swept_count: item.liquidity.levels.filter(level => level.state === "SWEPT_RECLAIMED").length,
      accepted_break_count: item.liquidity.levels.filter(level => level.state === "BROKEN_ACCEPTED").length
    };
    if (item.liquidity.failed_break_count !== undefined) {
      actualCounts.failed_break_count = item.liquidity.levels.filter(level => level.state === "BREAK_RECLAIMED").length;
    }
    const countsMatch = Object.keys(actualCounts).every(name =>
      actualCounts[name] === item.liquidity[name]);
    return validLevels && validZones && validRelationships && validStructure && validTraps && countsMatch;
  });
}

function renderLiquidity(payload, root) {
  root.replaceChildren();
  const alignment = payload.multi_timeframe_alignment;
  const alignmentCard = element("article", "liquidity-timeframe");
  alignmentCard.append(element("strong", "", "MULTI-TIMEFRAME STRUCTURE · " + alignment.status));
  alignmentCard.append(element("p", "result-meta",
    "Bias: " + alignment.bias + " · " + alignment.timeframes_observed + " timeframes observed"));
  root.append(alignmentCard);
  Object.keys(payload.timeframes).sort().forEach(timeframe => {
    const item = payload.timeframes[timeframe];
    const card = element("article", "liquidity-timeframe");
    const head = element("div", "liquidity-timeframe-head");
    head.append(element("strong", "", timeframe));
    head.append(element("span", "result-meta", item.last_closed_candle));
    card.append(head);
    const metrics = element("div", "liquidity-metrics");
    [
      ["Active levels", item.liquidity.active_count],
      ["Swept", item.liquidity.swept_count],
      ["Accepted breaks", item.liquidity.accepted_break_count],
      ...(item.liquidity.failed_break_count === undefined ? [] : [["Failed breaks", item.liquidity.failed_break_count]]),
      ["Zones", item.zones.length],
      ["Structure shifts", item.structure.events.length],
      ["Trap hypotheses", item.trap_hypotheses.length]
    ].forEach(([label, value]) => {
      const tile = element("div", "liquidity-metric");
      tile.append(element("span", "", label), element("b", "", value));
      metrics.append(tile);
    });
    card.append(metrics);
    const events = element("div", "liquidity-events");
    item.liquidity.levels.slice(-8).reverse().forEach(level => {
      const row = element("div", "liquidity-row");
      row.append(element("strong", "", level.source + " · " + level.kind));
      row.append(element("span", "", level.price.toFixed(2) + " · " + level.state));
      events.append(row);
    });
    const protectedSwings = item.structure.protected_swings;
    if (isRecord(protectedSwings)) {
      ["protected_high", "protected_low"].forEach(key => {
        const level = protectedSwings[key];
        if (isRecord(level) && typeof level.price === "number" && Number.isFinite(level.price)) {
          const row = element("div", "liquidity-row");
          row.append(element("strong", "", key.replaceAll("_", " ").toUpperCase()));
          row.append(element("span", "", level.price.toFixed(2) + " · confirmed " + level.confirmed_at));
          events.append(row);
        }
      });
    }
    item.structure.events.forEach(event => {
      const row = element("div", "liquidity-row");
      row.append(element("strong", "", event.kind));
      row.append(element("span", "", event.level.toFixed(2) + " · " + event.time));
      events.append(row);
    });
    item.zones.slice(-12).reverse().forEach(zone => {
      const row = element("div", "liquidity-row");
      row.append(element("strong", "", zone.kind + " · " + zone.state));
      row.append(element("span", "", zone.low.toFixed(2) + "–" + zone.high.toFixed(2)
        + " · " + zone.fill_status + " · " + (zone.max_fill_ratio * 100).toFixed(0)
        + "% fill · " + zone.touches + " touches · " + zone.bars_since_confirmation + " bars old"));
      events.append(row);
    });
    item.zone_relationships.slice(0, 12).forEach(link => {
      const left = item.zones[link.left_zone_index];
      const right = item.zones[link.right_zone_index];
      const row = element("div", "liquidity-row");
      row.append(element("strong", "", link.relationship));
      row.append(element("span", "", left.kind + " + " + right.kind + " · "
        + link.overlap_low.toFixed(2) + "–" + link.overlap_high.toFixed(2)));
      events.append(row);
    });
    item.trap_hypotheses.forEach(event => {
      const row = element("div", "liquidity-row");
      row.append(element("strong", "", event.kind));
      row.append(element("span", "", event.level.toFixed(2) + " · " + event.time));
      events.append(row);
    });
    if (!events.childNodes.length) events.append(element("p", "empty-hint", "No additional confirmed events in this snapshot."));
    card.append(events);
    card.append(element("p", "liquidity-footnote", "OHLC-derived research hypotheses · not actionable"));
    root.append(card);
  });
}

function validateTransitionReplayPayload(payload) {
  if (!isRecord(payload) || payload.status !== "REPLAYED"
      || payload.research_only !== true || payload.trade_metrics_available !== false
      || !isRecord(payload.transition_sequences)
      || payload.transition_sequences.status !== "READY"
      || payload.transition_sequences.research_only !== true
      || payload.transition_sequences.actionable !== false
      || !Array.isArray(payload.transition_sequences.sequences)
      || payload.transition_sequences.sequences.length > 5000
      || !isRecord(payload.transition_summary)) return false;
  const allowed = new Set(["SWEEP_ONLY", "DISPLACEMENT_ONLY",
    "STRUCTURE_SHIFT_CONFIRMED", "RETEST_PENDING",
    "RETEST_REJECTION_CONFIRMED", "RETEST_FAILED"]);
  const time = value => typeof value === "string" && value.length > 0
    && Number.isFinite(Date.parse(value)) ? Date.parse(value) : null;
  const counts = {};
  for (const sequence of payload.transition_sequences.sequences) {
    if (!isRecord(sequence) || !allowed.has(sequence.status)
        || !["BULLISH", "BEARISH"].includes(sequence.direction)
        || !Number.isInteger(sequence.level_index) || sequence.level_index < 0
        || typeof sequence.level_price !== "number" || !Number.isFinite(sequence.level_price)
        || time(sequence.sweep_at) === null) return false;
    const sweep = time(sequence.sweep_at);
    let confirmed = null;
    if (sequence.structure_reference !== undefined) {
      const ref = sequence.structure_reference;
      const pivot = isRecord(ref) ? time(ref.pivot_time) : null;
      confirmed = isRecord(ref) ? time(ref.confirmed_at) : null;
      if (!isRecord(ref) || typeof ref.price !== "number" || !Number.isFinite(ref.price)
          || pivot === null || confirmed === null || pivot > confirmed || confirmed >= sweep) return false;
    }
    let displacement = null;
    if (sequence.displacement_at !== undefined) {
      displacement = time(sequence.displacement_at);
      if (displacement === null || displacement <= sweep || confirmed === null) return false;
    }
    let shift = null;
    if (sequence.structure_shift !== undefined) {
      const item = sequence.structure_shift;
      shift = isRecord(item) ? time(item.time) : null;
      if (!isRecord(item) || typeof item.level !== "number" || !Number.isFinite(item.level)
          || shift === null || item.close_confirmed !== true || displacement === null
          || shift < displacement) return false;
    }
    let retest = null;
    if (sequence.retest_at !== undefined) {
      retest = time(sequence.retest_at);
      if (retest === null || shift === null || retest <= shift) return false;
    }
    const rejection = sequence.rejection_at === undefined ? null : time(sequence.rejection_at);
    const failure = sequence.failure_at === undefined ? null : time(sequence.failure_at);
    if ((sequence.rejection_at !== undefined && rejection === null)
        || (sequence.failure_at !== undefined && failure === null)
        || (rejection !== null && failure !== null)
        || (rejection !== null && (retest === null || rejection <= retest))
        || (failure !== null && (retest === null || failure <= retest))) return false;
    if (sequence.status === "SWEEP_ONLY"
        && (shift !== null || retest !== null || rejection !== null || failure !== null)) return false;
    if (sequence.status === "DISPLACEMENT_ONLY"
        && (displacement === null || shift !== null || retest !== null)) return false;
    if (sequence.status === "STRUCTURE_SHIFT_CONFIRMED"
        && (shift === null || retest !== null)) return false;
    if (sequence.status === "RETEST_PENDING"
        && (retest === null || rejection !== null || failure !== null)) return false;
    if (sequence.status === "RETEST_REJECTION_CONFIRMED"
        && (retest === null || rejection === null || failure !== null)) return false;
    if (sequence.status === "RETEST_FAILED"
        && (retest === null || failure === null || rejection !== null)) return false;
    counts[sequence.status] = (counts[sequence.status] || 0) + 1;
  }
  const keys = Object.keys(payload.transition_summary);
  if (keys.some(key => !allowed.has(key) || !Number.isInteger(payload.transition_summary[key])
      || payload.transition_summary[key] < 0)) return false;
  return keys.every(key => counts[key] === payload.transition_summary[key])
    && Object.keys(counts).every(key => payload.transition_summary[key] === counts[key]);
}

function renderTransitionReplay(payload, root) {
  root.replaceChildren();
  const data = payload.transition_sequences;
  const summary = element("div", "audit-counts");
  ["SWEEP_ONLY", "DISPLACEMENT_ONLY", "STRUCTURE_SHIFT_CONFIRMED",
    "RETEST_PENDING", "RETEST_REJECTION_CONFIRMED", "RETEST_FAILED"].forEach(key => {
    const tile = element("div", "audit-count");
    tile.append(element("span", "", key.replaceAll("_", " ")));
    tile.append(element("b", "", payload.transition_summary[key] || 0));
    summary.append(tile);
  });
  root.append(summary);
  if (!data.sequences.length) {
    root.append(element("p", "empty-hint", "No complete or partial transition sequences were recorded."));
  }
  data.sequences.slice(0, 100).forEach(sequence => {
    const card = element("article", "liquidity-timeframe");
    card.append(element("strong", "", sequence.direction + " · " + sequence.status.replaceAll("_", " ")));
    const stages = [
      ["LIQUIDITY SWEEP", sequence.sweep_at],
      ["DIRECTIONAL DISPLACEMENT", sequence.displacement_at],
      ["CLOSE-CONFIRMED STRUCTURE SHIFT", sequence.structure_shift && sequence.structure_shift.time],
      ["RETEST", sequence.retest_at],
      ["REJECTION", sequence.rejection_at],
      ["FAILED RETEST", sequence.failure_at]
    ];
    const flow = element("div", "transition-stage-flow");
    stages.forEach(([label, time]) => {
      const stage = element("div", "transition-stage" + (time ? " is-observed" : ""));
      stage.append(element("b", "", label));
      stage.append(element("span", "", time || "NOT OBSERVED"));
      flow.append(stage);
    });
    card.append(flow);
    if (sequence.missing_stage) card.append(element("p", "result-meta", "Next evidence required: " + sequence.missing_stage.replaceAll("_", " ")));
    if (sequence.structure_reference) card.append(element("p", "result-meta",
      "Pre-sweep structure reference: " + sequence.structure_reference.price.toFixed(2)
      + " · confirmed " + sequence.structure_reference.confirmed_at));
    root.append(card);
  });
  root.append(element("p", "liquidity-footnote",
    "Causal OHLC research sequence · excursion labels are not trade outcomes · no actionable signals."));
}


function validateEventLifecyclePayload(payload) {
  if (!isRecord(payload)) return false;
  const data = isRecord(payload.event_lifecycle) ? payload.event_lifecycle : payload;
  if (data.research_only !== true || data.actionable !== false
      || !["READY", "UNAVAILABLE"].includes(data.status)) return false;
  if (data.status === "UNAVAILABLE") {
    return typeof data.reason === "string" && data.reason.length > 0
      && Array.isArray(data.lifecycles) && data.lifecycles.length === 0;
  }
  if (!Array.isArray(data.lifecycles) || data.lifecycles.length > 5000
      || !Number.isInteger(data.lifecycle_count)
      || data.lifecycle_count !== data.lifecycles.length
      || !Array.isArray(data.limitations) || data.limitations.length < 1
      || data.limitations.some(item => typeof item !== "string" || !item.length)) return false;
  const parse = value => typeof value === "string" && Number.isFinite(Date.parse(value))
    ? Date.parse(value) : null;
  const asOf = parse(data.as_of);
  if (asOf === null) return false;
  const seen = new Set();
  for (const item of data.lifecycles) {
    if (!isRecord(item) || !["DETECTED", "DEVELOPING", "REPEATED_EVIDENCE", "CONFLICTED", "STALE"].includes(item.state)
        || !["DETECTED", "DEVELOPING", "REPEATED_EVIDENCE", "CONFLICTED"].includes(item.underlying_state)
        || typeof item.level_price !== "number" || !Number.isFinite(item.level_price) || item.level_price <= 0
        || !["BUY_SIDE", "SELL_SIDE"].includes(item.level_kind)
        || typeof item.level_source !== "string" || !item.level_source.trim()
        || typeof item.level_provenance !== "string" || !item.level_provenance.trim()
        || !Array.isArray(item.event_types) || !item.event_types.length
        || item.event_types.some(value => typeof value !== "string" || !value.trim())
        || !Number.isInteger(item.observation_count) || item.observation_count < 1
        || !Array.isArray(item.event_indices) || item.event_indices.length !== item.observation_count
        || item.event_indices.some(value => !Number.isInteger(value) || value < 0)
        || !Array.isArray(item.directional_observations)
        || item.directional_observations.some(value => !["UP", "DOWN"].includes(value))
        || item.directional_observations.length > item.observation_count
        || typeof item.age_seconds !== "number" || !Number.isFinite(item.age_seconds) || item.age_seconds < 0
        || typeof item.stale_after_seconds !== "number" || !Number.isFinite(item.stale_after_seconds) || item.stale_after_seconds <= 0
        || item.outcome !== "NOT_EVALUATED" || item.probability !== null) return false;
    const first = parse(item.first_seen), last = parse(item.last_seen);
    if (first === null || last === null || first > last || last > asOf
        || Math.abs(item.age_seconds - (asOf - last) / 1000) > 0.002
        || new Set(item.event_indices).size !== item.event_indices.length) return false;
    const identity = [item.level_price, item.level_kind, item.level_source, item.level_provenance].join("|");
    if (seen.has(identity)) return false;
    seen.add(identity);
    const dirs = new Set(item.directional_observations);
    const expected = dirs.size > 1 ? "CONFLICTED"
      : dirs.size === 0 ? "DETECTED"
      : item.directional_observations.length === 1 ? "DEVELOPING" : "REPEATED_EVIDENCE";
    if (item.underlying_state !== expected) return false;
    if ((item.state === "STALE") !== (item.age_seconds > item.stale_after_seconds)) return false;
    if (item.state !== "STALE" && item.state !== item.underlying_state) return false;
  }
  return true;
}

function renderEventLifecycle(payload, root) {
  root.replaceChildren();
  const data = isRecord(payload.event_lifecycle) ? payload.event_lifecycle : payload;
  if (data.status === "UNAVAILABLE") {
    root.append(element("p", "empty-hint", "Lifecycle unavailable: " + data.reason));
    return;
  }
  const summary = element("div", "audit-counts");
  const counts = ["DETECTED", "DEVELOPING", "REPEATED_EVIDENCE", "CONFLICTED", "STALE"];
  counts.forEach(state => {
    const tile = element("div", "audit-count");
    tile.append(element("span", "", state.replaceAll("_", " ")));
    tile.append(element("b", "", data.lifecycles.filter(item => item.state === state).length));
    summary.append(tile);
  });
  root.append(summary);
  if (!data.lifecycles.length) {
    root.append(element("p", "empty-hint", "Valid lifecycle report. No mapped-level events were recorded."));
  }
  data.lifecycles.slice(0, 100).forEach(item => {
    const card = element("article", "liquidity-timeframe");
    card.append(element("strong", "", item.level_source + " · " + item.level_kind
      + " · " + item.state.replaceAll("_", " ")));
    card.append(element("p", "result-meta", item.level_price.toFixed(2) + " · "
      + item.level_provenance));
    card.append(element("p", "result-meta", "Observed " + item.observation_count
      + " times · " + item.directional_observations.length + " directional observations"));
    card.append(element("p", "result-meta", "First: " + item.first_seen + " · Last: "
      + item.last_seen + " · Age: " + item.age_seconds + "s"));
    if (item.state === "STALE") {
      card.append(element("p", "liquidity-footnote", "Stale label only · underlying state: "
        + item.underlying_state.replaceAll("_", " ") + " · not invalidated"));
    } else if (item.state === "REPEATED_EVIDENCE") {
      card.append(element("p", "liquidity-footnote", "Repeated observation is not statistical confirmation."));
    } else if (item.state === "CONFLICTED") {
      card.append(element("p", "liquidity-footnote", "Conflicting directional observations remain unresolved."));
    }
    root.append(card);
  });
  data.limitations.forEach(note => root.append(element("p", "liquidity-footnote", note)));
}


function validateFrameworkIntelligencePayload(payload) {
  if (!isRecord(payload)) return false;
  const data = isRecord(payload.framework_intelligence) ? payload.framework_intelligence : payload;
  if (data.research_only !== true || data.actionable !== false
      || !["READY", "UNAVAILABLE"].includes(data.status)) return false;
  if (data.status === "UNAVAILABLE") {
    return typeof data.reason === "string" && data.reason.length > 0;
  }
  const frameworksAllowed = ["AUCTION", "WYCKOFF", "STRUCTURE", "VOLATILITY", "LIQUIDITY"];
  const statesAllowed = ["DIRECTIONAL", "CONFLICTED", "NEUTRAL", "UNRESOLVED", "STALE"];
  const directionsAllowed = ["BULLISH", "BEARISH", "NEUTRAL", "UNRESOLVED"];
  const alignmentsAllowed = ["ALIGNED_BULLISH", "ALIGNED_BEARISH", "SINGLE_FRAMEWORK",
    "CROSS_FRAMEWORK_DISAGREEMENT", "FRAMEWORK_CONFLICT", "NEUTRAL", "INSUFFICIENT"];
  const parse = value => typeof value === "string" && Number.isFinite(Date.parse(value))
    ? Date.parse(value) : null;
  const asOf = parse(data.as_of);
  if (asOf === null || !alignmentsAllowed.includes(data.alignment)
      || !directionsAllowed.includes(data.direction)
      || !Number.isInteger(data.framework_count) || data.framework_count < 0
      || !Number.isInteger(data.directional_framework_count) || data.directional_framework_count < 0
      || data.directional_framework_count > data.framework_count
      || !Array.isArray(data.frameworks) || data.frameworks.length !== data.framework_count
      || data.frameworks.length > 5 || !Array.isArray(data.observations)
      || data.observations.length > 5000 || !Array.isArray(data.limitations)
      || data.limitations.length < 1
      || data.limitations.some(note => typeof note !== "string" || !note.length)) return false;
  const seenIds = new Set();
  const groups = new Map();
  for (const item of data.observations) {
    if (!isRecord(item) || !frameworksAllowed.includes(item.framework)
        || !directionsAllowed.includes(item.direction)
        || typeof item.observation_id !== "string" || !item.observation_id
        || seenIds.has(item.observation_id)
        || typeof item.classification !== "string" || !item.classification
        || typeof item.source_id !== "string" || !item.source_id
        || typeof item.provenance !== "string" || !item.provenance
        || typeof item.timeframe !== "string" || !item.timeframe
        || typeof item.age_seconds !== "number" || !Number.isFinite(item.age_seconds) || item.age_seconds < 0
        || typeof item.stale_after_seconds !== "number" || !Number.isFinite(item.stale_after_seconds) || item.stale_after_seconds <= 0
        || !["ACTIVE", "STALE"].includes(item.state)) return false;
    const stamp = parse(item.observed_at);
    if (stamp === null || stamp > asOf
        || Math.abs(item.age_seconds - (asOf - stamp) / 1000) > 0.002
        || (item.state === "STALE") !== (item.age_seconds > item.stale_after_seconds)) return false;
    seenIds.add(item.observation_id);
    if (!groups.has(item.framework)) groups.set(item.framework, []);
    groups.get(item.framework).push(item);
  }
  if (groups.size !== data.framework_count) return false;
  const frameworkSeen = new Set();
  let directionalCount = 0;
  const directions = new Set();
  let hasConflict = false;
  let hasNeutral = false;
  for (const item of data.frameworks) {
    if (!isRecord(item) || !frameworksAllowed.includes(item.framework)
        || frameworkSeen.has(item.framework) || !statesAllowed.includes(item.state)
        || !directionsAllowed.includes(item.direction)
        || !Number.isInteger(item.observation_count) || item.observation_count < 1
        || !Number.isInteger(item.active_count) || item.active_count < 0
        || !Number.isInteger(item.stale_count) || item.stale_count < 0
        || item.active_count + item.stale_count !== item.observation_count
        || !Array.isArray(item.directions) || !Array.isArray(item.observation_ids)) return false;
    frameworkSeen.add(item.framework);
    const records = groups.get(item.framework) || [];
    const active = records.filter(record => record.state === "ACTIVE");
    const expectedDirections = [...new Set(active.map(record => record.direction)
      .filter(value => value === "BULLISH" || value === "BEARISH"))].sort();
    const state = active.length === 0 ? "STALE"
      : expectedDirections.length > 1 ? "CONFLICTED"
      : expectedDirections.length === 1 ? "DIRECTIONAL"
      : active.some(record => record.direction === "NEUTRAL") ? "NEUTRAL" : "UNRESOLVED";
    const direction = state === "DIRECTIONAL" ? expectedDirections[0]
      : state === "NEUTRAL" ? "NEUTRAL" : "UNRESOLVED";
    if (item.observation_count !== records.length || item.active_count !== active.length
        || item.stale_count !== records.length - active.length
        || item.state !== state || item.direction !== direction
        || JSON.stringify(item.directions) !== JSON.stringify(expectedDirections)
        || item.observation_ids.length !== records.length
        || new Set(item.observation_ids).size !== records.length
        || records.some(record => !item.observation_ids.includes(record.observation_id))) return false;
    if (state === "DIRECTIONAL") { directionalCount += 1; directions.add(direction); }
    if (state === "CONFLICTED") hasConflict = true;
    if (state === "NEUTRAL") hasNeutral = true;
  }
  if (directionalCount !== data.directional_framework_count) return false;
  let expectedAlignment, expectedDirection;
  if (directions.size > 1) { expectedAlignment = "CROSS_FRAMEWORK_DISAGREEMENT"; expectedDirection = "UNRESOLVED"; }
  else if (hasConflict) { expectedAlignment = "FRAMEWORK_CONFLICT"; expectedDirection = "UNRESOLVED"; }
  else if (directionalCount >= 2) {
    expectedDirection = [...directions][0]; expectedAlignment = "ALIGNED_" + expectedDirection;
  } else if (directionalCount === 1) {
    expectedAlignment = "SINGLE_FRAMEWORK"; expectedDirection = [...directions][0];
  } else if (hasNeutral) { expectedAlignment = "NEUTRAL"; expectedDirection = "NEUTRAL"; }
  else { expectedAlignment = "INSUFFICIENT"; expectedDirection = "UNRESOLVED"; }
  return data.alignment === expectedAlignment && data.direction === expectedDirection;
}

function validateRegimeConditionedFrameworkPayload(payload) {
  if (!isRecord(payload)) return false;
  const data = isRecord(payload.regime_conditioned_framework_validation)
    ? payload.regime_conditioned_framework_validation : payload;
  if (data.research_only !== true || data.probabilities_available !== false
      || data.trade_metrics_available !== false
      || !["READY", "UNAVAILABLE", "INSUFFICIENT_HISTORY"].includes(data.status)) return false;
  if (data.status !== "READY") {
    return typeof data.reason === "string" && data.reason.length > 0
      && Array.isArray(data.groups) && data.groups.length === 0;
  }
  if (typeof data.timeframe !== "string" || !Number.isInteger(data.horizon_bars)
      || data.horizon_bars < 1 || !Array.isArray(data.groups) || !data.groups.length
      || !isRecord(data.summary) || !Array.isArray(data.methodology)
      || data.groups.length > 5) return false;
  const seen = new Set();
  for (const group of data.groups) {
    if (!isRecord(group) || !["TRENDING_UP", "TRENDING_DOWN", "RANGING", "MIXED", "TRANSITION", "COMPRESSION"].includes(group.regime)
        || seen.has(group.regime)
        || !["sample_count", "completed_sample_count", "aligned_prediction_count",
          "direction_match_count", "direction_mismatch_count", "no_follow_through_count",
          "missed_directional_move_count", "conflicted_count"].every(key =>
            Number.isInteger(group[key]) && group[key] >= 0)
        || group.completed_sample_count > group.sample_count
        || group.aligned_prediction_count > group.completed_sample_count
        || group.direction_match_count + group.direction_mismatch_count > group.aligned_prediction_count
        || (group.directional_accuracy !== null
            && (typeof group.directional_accuracy !== "number"
              || group.directional_accuracy < 0 || group.directional_accuracy > 1))
        || (group.false_directional_rate !== null
            && (typeof group.false_directional_rate !== "number"
              || group.false_directional_rate < 0 || group.false_directional_rate > 1))
        || (group.alignment_coverage !== null
            && (typeof group.alignment_coverage !== "number"
              || group.alignment_coverage < 0 || group.alignment_coverage > 1))) return false;
    seen.add(group.regime);
  }
  return ["base_sample_count", "regime_conditioned_sample_count", "skipped_regime_warmup_count",
    "regime_count", "directional_predictions", "missed_directional_moves"].every(key =>
      Number.isInteger(data.summary[key]) && data.summary[key] >= 0)
    && data.summary.regime_count === data.groups.length
    && data.summary.regime_conditioned_sample_count === data.groups.reduce((n, g) => n + g.sample_count, 0)
    && data.methodology.every(note => typeof note === "string" && note.length > 0);
}

function renderRegimeConditionedFramework(payload, root) {
  root.replaceChildren();
  const data = isRecord(payload.regime_conditioned_framework_validation)
    ? payload.regime_conditioned_framework_validation : payload;
  if (data.status !== "READY") {
    root.append(element("p", "empty-hint", "Regime-conditioned validation unavailable: " + data.reason));
    return;
  }
  const summary = element("article", "liquidity-timeframe");
  summary.append(element("strong", "", "REGIME STRATIFICATION · " + data.summary.regime_conditioned_sample_count + " scored snapshots"));
  summary.append(element("p", "result-meta", data.timeframe + " · Forward horizon " + data.horizon_bars + " bars · " + data.groups.length + " regime groups"));
  root.append(summary);
  data.groups.forEach(group => {
    const card = element("article", "liquidity-timeframe");
    card.append(element("strong", "", group.regime.replaceAll("_", " ")));
    card.append(element("p", "result-meta", group.sample_count + " samples · " + group.aligned_prediction_count + " aligned framework predictions"));
    card.append(element("p", "result-meta", "Directional accuracy: " +
      (group.directional_accuracy === null ? "N/A" : (group.directional_accuracy * 100).toFixed(1) + "%") +
      " · False directional rate: " +
      (group.false_directional_rate === null ? "N/A" : (group.false_directional_rate * 100).toFixed(1) + "%")));
    card.append(element("p", "result-meta", "Missed directional moves: " + group.missed_directional_move_count +
      " · Conflicted snapshots: " + group.conflicted_count));
    root.append(card);
  });
  data.methodology.forEach(note => root.append(element("p", "liquidity-footnote", note)));
}

function validateAdaptiveEvidenceWeightingPayload(payload) {
  if (!isRecord(payload)) return false;
  const data = isRecord(payload.adaptive_evidence_weights)
    ? payload.adaptive_evidence_weights : payload;
  if (data.research_only !== true || data.actionable !== false
      || data.probabilities_available !== false
      || !["READY", "UNAVAILABLE", "INSUFFICIENT_HISTORY"].includes(data.status)
      || !Array.isArray(data.weights)) return false;
  if (data.status !== "READY") {
    return typeof data.reason === "string" && data.reason.length > 0
      && data.weights.length === 0 && data.sample_count === 0;
  }
  if (typeof data.as_of !== "string"
      || !["TRENDING_UP", "TRENDING_DOWN", "RANGING", "MIXED", "TRANSITION", "COMPRESSION"].includes(data.regime)
      || !Number.isInteger(data.sample_count) || data.sample_count < 1
      || !Number.isInteger(data.eligible_source_group_count)
      || data.eligible_source_group_count !== data.weights.length
      || !Number.isInteger(data.excluded_source_group_count)
      || !Array.isArray(data.methodology) || !data.weights.length) return false;
  const seen = new Set();
  let total = 0;
  for (const item of data.weights) {
    if (!isRecord(item) || !Number.isInteger(item.source_group_id)
        || seen.has(item.source_group_id) || !Array.isArray(item.frameworks)
        || !item.frameworks.length || item.frameworks.some(x => typeof x !== "string" || !x)
        || typeof item.weight !== "number" || !Number.isFinite(item.weight)
        || item.weight <= 0 || item.weight > 1
        || !Number.isInteger(item.completed_independent_blocks)
        || item.completed_independent_blocks < 1
        || !Number.isInteger(item.direction_match_count)
        || item.direction_match_count < 0
        || !Number.isInteger(item.unsuccessful_count)
        || item.unsuccessful_count < 0
        || item.direction_match_count + item.unsuccessful_count !== item.completed_independent_blocks
        || typeof item.smoothed_reliability !== "number"
        || item.smoothed_reliability < 0 || item.smoothed_reliability > 1) return false;
    seen.add(item.source_group_id);
    total += item.weight;
  }
  return Math.abs(total - 1) < 0.00001
    && data.sample_count === data.weights.reduce((n, x) => n + x.completed_independent_blocks, 0)
    && data.methodology.every(note => typeof note === "string" && note.length > 0);
}

function renderAdaptiveEvidenceWeighting(payload, root) {
  root.replaceChildren();
  const data = isRecord(payload.adaptive_evidence_weights)
    ? payload.adaptive_evidence_weights : payload;
  if (data.status !== "READY") {
    root.append(element("p", "empty-hint", "Adaptive evidence weights unavailable: " + data.reason));
    return;
  }
  const hero = element("article", "liquidity-timeframe");
  hero.append(element("strong", "", "EVIDENCE WEIGHTS · " + data.regime.replaceAll("_", " ")));
  hero.append(element("p", "result-meta", data.sample_count + " independent completed blocks · as of " + data.as_of));
  root.append(hero);
  data.weights.forEach(item => {
    const card = element("article", "liquidity-timeframe");
    card.append(element("strong", "", "SOURCE GROUP " + item.source_group_id + " · " + (item.weight * 100).toFixed(1) + "%"));
    card.append(element("p", "result-meta", "Frameworks: " + item.frameworks.join(", ")));
    card.append(element("p", "result-meta", item.completed_independent_blocks + " blocks · " +
      item.direction_match_count + " matches · " + item.unsuccessful_count + " unsuccessful"));
    root.append(card);
  });
  data.methodology.forEach(note => root.append(element("p", "liquidity-footnote", note)));
}

function validateAdaptiveWeightStabilityPayload(payload) {
  if (!isRecord(payload)) return false;
  const data = isRecord(payload.adaptive_weight_stability)
    ? payload.adaptive_weight_stability : payload;
  if (data.research_only !== true || data.actionable !== false
      || data.probabilities_available !== false
      || !["MEASURED", "UNAVAILABLE", "INSUFFICIENT_HISTORY"].includes(data.status)
      || !Array.isArray(data.comparisons)) return false;
  if (data.status !== "MEASURED") {
    return typeof data.reason === "string" && data.reason.length > 0
      && data.comparisons.length === 0;
  }
  if (!["TRENDING_UP", "TRENDING_DOWN", "RANGING", "MIXED", "TRANSITION", "COMPRESSION"].includes(data.regime)
      || !Number.isInteger(data.snapshot_count) || data.snapshot_count < 3
      || !Number.isInteger(data.comparison_count) || data.comparison_count !== data.snapshot_count - 1
      || data.comparisons.length !== data.comparison_count
      || typeof data.max_abs_weight_drift !== "number" || data.max_abs_weight_drift < 0 || data.max_abs_weight_drift > 1
      || typeof data.mean_pairwise_max_abs_weight_drift !== "number"
      || data.mean_pairwise_max_abs_weight_drift < 0 || data.mean_pairwise_max_abs_weight_drift > 1
      || !["NOT_ASSESSED", "WITHIN_CALLER_TOLERANCE", "EXCEEDS_CALLER_TOLERANCE"].includes(data.tolerance_assessment)
      || !Array.isArray(data.methodology)) return false;
  if (data.caller_tolerance !== null
      && (typeof data.caller_tolerance !== "number" || data.caller_tolerance < 0 || data.caller_tolerance > 1)) return false;
  if ((data.caller_tolerance === null) !== (data.tolerance_assessment === "NOT_ASSESSED")) return false;
  return data.comparisons.every(item => isRecord(item)
    && typeof item.from_as_of === "string" && typeof item.to_as_of === "string"
    && Number.isInteger(item.from_sample_count) && item.from_sample_count > 0
    && Number.isInteger(item.to_sample_count) && item.to_sample_count > 0
    && typeof item.max_abs_weight_drift === "number" && item.max_abs_weight_drift >= 0 && item.max_abs_weight_drift <= 1
    && typeof item.mean_abs_weight_drift === "number" && item.mean_abs_weight_drift >= 0 && item.mean_abs_weight_drift <= 1
    && typeof item.top_source_group_changed === "boolean"
    && isRecord(item.group_weight_deltas)
    && Object.values(item.group_weight_deltas).every(x => typeof x === "number" && x >= -1 && x <= 1));
}

function renderAdaptiveWeightStability(payload, root) {
  root.replaceChildren();
  const data = isRecord(payload.adaptive_weight_stability)
    ? payload.adaptive_weight_stability : payload;
  if (data.status !== "MEASURED") {
    root.append(element("p", "empty-hint", "Weight stability unavailable: " + data.reason));
    return;
  }
  const hero = element("article", "liquidity-timeframe");
  hero.append(element("strong", "", "WEIGHT DRIFT · " + data.regime.replaceAll("_", " ")));
  hero.append(element("p", "result-meta", data.snapshot_count + " chronological snapshots · max drift " +
    (data.max_abs_weight_drift * 100).toFixed(1) + "% · " + data.tolerance_assessment.replaceAll("_", " ")));
  root.append(hero);
  data.comparisons.forEach(item => {
    const card = element("article", "liquidity-timeframe");
    card.append(element("strong", "", item.from_as_of + " → " + item.to_as_of));
    card.append(element("p", "result-meta", "Maximum group drift " +
      (item.max_abs_weight_drift * 100).toFixed(1) + "% · top group changed: " +
      (item.top_source_group_changed ? "yes" : "no")));
    root.append(card);
  });
  data.methodology.forEach(note => root.append(element("p", "liquidity-footnote", note)));
}

function validateFrameworkSourceAuditPayload(payload) {
  if (!isRecord(payload)) return false;
  const data = isRecord(payload.framework_source_audit) ? payload.framework_source_audit : payload;
  if (data.research_only !== true || data.actionable !== false
      || !["READY", "UNAVAILABLE"].includes(data.status)) return false;
  if (data.status === "UNAVAILABLE") {
    return typeof data.reason === "string" && data.reason.length > 0
      && data.independent_source_groups === null;
  }
  if (!Array.isArray(data.groups) || !Array.isArray(data.frameworks)
      || !Array.isArray(data.unknown_frameworks)
      || !Array.isArray(data.shared_source_families)
      || !Array.isArray(data.overlap_pairs) || !Array.isArray(data.limitations)
      || !Number.isInteger(data.independent_source_groups)
      || data.independent_source_groups !== data.groups.length
      || data.groups.length > 5 || data.frameworks.length > 5) return false;
  const allowed = ["AUCTION", "WYCKOFF", "STRUCTURE", "VOLATILITY", "LIQUIDITY"];
  const familyIds = new Set();
  for (const group of data.groups) {
    if (!isRecord(group) || !Number.isInteger(group.group_id)
        || !Array.isArray(group.source_families) || !group.source_families.length
        || !Array.isArray(group.frameworks) || !Array.isArray(group.shared_input_ids)
        || group.source_families.some(x => typeof x !== "string" || !x)
        || group.frameworks.some(x => !allowed.includes(x))
        || group.shared_input_ids.some(x => typeof x !== "string" || !x)) return false;
    for (const family of group.source_families) {
      if (familyIds.has(family)) return false;
      familyIds.add(family);
    }
  }
  const seenFrameworks = new Set();
  for (const item of data.frameworks) {
    if (!isRecord(item) || !allowed.includes(item.framework)
        || seenFrameworks.has(item.framework)
        || !["UNKNOWN", "SHARED_INPUTS", "NO_SHARED_INPUTS_DETECTED"].includes(item.independence_state)
        || !Array.isArray(item.source_families)
        || item.source_families.some(x => typeof x !== "string" || !x)) return false;
    seenFrameworks.add(item.framework);
  }
  if (data.unknown_frameworks.some(x => !allowed.includes(x))
      || data.shared_source_families.some(x => typeof x !== "string" || !x)) return false;
  for (const pair of data.overlap_pairs) {
    if (!isRecord(pair) || !Array.isArray(pair.source_families)
        || pair.source_families.length !== 2
        || pair.source_families.some(x => !familyIds.has(x))
        || !Array.isArray(pair.shared_input_ids) || !pair.shared_input_ids.length
        || pair.shared_input_ids.some(x => typeof x !== "string" || !x)) return false;
  }
  return data.limitations.length >= 1
    && data.limitations.every(note => typeof note === "string" && note.length > 0);
}

function renderFrameworkSourceAudit(payload, root) {
  root.replaceChildren();
  const data = isRecord(payload.framework_source_audit) ? payload.framework_source_audit : payload;
  if (data.status === "UNAVAILABLE") {
    root.append(element("p", "empty-hint", "Source independence audit unavailable: " + data.reason));
    return;
  }
  const hero = element("article", "liquidity-timeframe");
  hero.append(element("strong", "", "SOURCE DEPENDENCE · " + data.independent_source_groups + " connected source groups"));
  hero.append(element("p", "result-meta", data.unknown_frameworks.length
    ? "Unknown source relationships: " + data.unknown_frameworks.join(", ")
    : "All supplied framework sources have attested registry entries."));
  root.append(hero);
  data.groups.forEach(group => {
    const card = element("article", "liquidity-timeframe");
    card.append(element("strong", "", "GROUP " + group.group_id + " · " + group.source_families.join(" / ")));
    card.append(element("p", "result-meta", "Frameworks: " + group.frameworks.join(", ")));
    card.append(element("p", "result-meta", "Input IDs in dependency component: " + group.shared_input_ids.join(", ")));
    root.append(card);
  });
  data.frameworks.forEach(item => {
    const card = element("article", "liquidity-timeframe");
    card.append(element("strong", "", item.framework + " · " + item.independence_state.replaceAll("_", " ")));
    card.append(element("p", "result-meta", "Attested source families: "
      + (item.source_families.length ? item.source_families.join(", ") : "none")));
    root.append(card);
  });
  data.limitations.forEach(note => root.append(element("p", "liquidity-footnote", note)));
}

function renderFrameworkIntelligence(payload, root) {
  root.replaceChildren();
  const data = isRecord(payload.framework_intelligence) ? payload.framework_intelligence : payload;
  if (data.status === "UNAVAILABLE") {
    root.append(element("p", "empty-hint", "Framework evidence unavailable: " + data.reason));
    return;
  }
  const hero = element("article", "liquidity-timeframe");
  hero.append(element("strong", "", "CROSS-FRAMEWORK STATE · " + data.alignment.replaceAll("_", " ")));
  hero.append(element("p", "result-meta", "Direction: " + data.direction
    + " · " + data.directional_framework_count + " directional frameworks across "
    + data.framework_count + " observed frameworks"));
  root.append(hero);
  if (!data.frameworks.length) {
    root.append(element("p", "empty-hint", "No framework observations supplied. Agreement is not established."));
  }
  data.frameworks.forEach(item => {
    const card = element("article", "liquidity-timeframe");
    card.append(element("strong", "", item.framework + " · " + item.state));
    card.append(element("p", "result-meta", "Direction: " + item.direction
      + " · Active: " + item.active_count + " · Stale: " + item.stale_count));
    card.append(element("p", "result-meta", "Evidence directions: "
      + (item.directions.length ? item.directions.join(", ") : "none")));
    root.append(card);
  });
  data.limitations.forEach(note => root.append(element("p", "liquidity-footnote", note)));
}

function isSafeLiquidityPreviewFilename(value) {
  return typeof value === "string" && /^[a-z0-9-]{1,80}\.json$/.test(value);
}

async function loadLiquidityPreview() {
  const statusNode = document.getElementById("liquidity-status");
  const resultNode = document.getElementById("liquidity-summary");
  const filename = new URLSearchParams(window.location.search).get("liquiditySnapshot");
  if (!filename) return;
  if (!isSafeLiquidityPreviewFilename(filename)) {
    statusNode.textContent = "Preview rejected: invalid snapshot filename.";
    return;
  }
  try {
    const response = await fetch("./" + filename, { cache: "no-store" });
    if (!response.ok) throw new Error("Snapshot file is unavailable.");
    const text = await response.text();
    if (new Blob([text]).size > MAX_IMPORT_BYTES) throw new Error("Snapshot exceeds 10 MB.");
    const payload = JSON.parse(text);
    if (!validateLiquidityPayload(payload)) throw new Error("Snapshot does not match the research-only schema.");
    renderLiquidity(payload, resultNode);
    statusNode.textContent = "Loaded read-only historical preview: " + filename;
  } catch (error) {
    resultNode.replaceChildren();
    statusNode.textContent = "Preview unavailable: " + (error instanceof Error ? error.message : "Invalid snapshot.");
  }
}

if (typeof document !== "undefined") {
  const scanInput = document.getElementById("scan-file");
  const auditInput = document.getElementById("audit-file");
  const liquidityInput = document.getElementById("liquidity-file");
  const transitionInput = document.getElementById("transition-file");
  const lifecycleInput = document.getElementById("lifecycle-file");
  const frameworkInput = document.getElementById("framework-file");
  const sourceAuditInput = document.getElementById("source-audit-file");
  const regimeFrameworkInput = document.getElementById("regime-framework-file");
  const adaptiveEvidenceInput = document.getElementById("adaptive-evidence-file");
  const adaptiveStabilityInput = document.getElementById("adaptive-stability-file");
  if (scanInput && auditInput) {
    scanInput.addEventListener("change", () => importJsonFile(
      scanInput.files && scanInput.files[0],
      document.getElementById("scan-status"), validateScanPayload,
      renderScan, document.getElementById("event-list"), "scan"));
    auditInput.addEventListener("change", () => importJsonFile(
      auditInput.files && auditInput.files[0],
      document.getElementById("audit-status"), validateAuditPayload,
      renderAudit, document.getElementById("audit-summary"), "audit"));
  }
  if (liquidityInput) {
    liquidityInput.addEventListener("change", () => importJsonFile(
      liquidityInput.files && liquidityInput.files[0],
      document.getElementById("liquidity-status"), validateLiquidityPayload,
      renderLiquidity, document.getElementById("liquidity-summary"), "liquidity"));
  }
  if (frameworkInput) {
    frameworkInput.addEventListener("change", () => importJsonFile(
      frameworkInput.files && frameworkInput.files[0],
      document.getElementById("framework-status"), validateFrameworkIntelligencePayload,
      renderFrameworkIntelligence, document.getElementById("framework-summary"), "framework intelligence"));
  }
  if (sourceAuditInput) {
    sourceAuditInput.addEventListener("change", () => importJsonFile(
      sourceAuditInput.files && sourceAuditInput.files[0],
      document.getElementById("source-audit-status"), validateFrameworkSourceAuditPayload,
      renderFrameworkSourceAudit, document.getElementById("source-audit-summary"), "framework source audit"));
  }
  if (regimeFrameworkInput) {
    regimeFrameworkInput.addEventListener("change", () => importJsonFile(
      regimeFrameworkInput.files && regimeFrameworkInput.files[0],
      document.getElementById("regime-framework-status"), validateRegimeConditionedFrameworkPayload,
      renderRegimeConditionedFramework, document.getElementById("regime-framework-summary"), "regime-conditioned framework validation"));
  }
  if (adaptiveEvidenceInput) {
    adaptiveEvidenceInput.addEventListener("change", () => importJsonFile(
      adaptiveEvidenceInput.files && adaptiveEvidenceInput.files[0],
      document.getElementById("adaptive-evidence-status"), validateAdaptiveEvidenceWeightingPayload,
      renderAdaptiveEvidenceWeighting, document.getElementById("adaptive-evidence-summary"), "adaptive evidence weights"));
  }
  if (adaptiveStabilityInput) {
    adaptiveStabilityInput.addEventListener("change", () => importJsonFile(
      adaptiveStabilityInput.files && adaptiveStabilityInput.files[0],
      document.getElementById("adaptive-stability-status"), validateAdaptiveWeightStabilityPayload,
      renderAdaptiveWeightStability, document.getElementById("adaptive-stability-summary"), "adaptive weight stability"));
  }
  if (lifecycleInput) {
    lifecycleInput.addEventListener("change", () => importJsonFile(
      lifecycleInput.files && lifecycleInput.files[0],
      document.getElementById("lifecycle-status"), validateEventLifecyclePayload,
      renderEventLifecycle, document.getElementById("lifecycle-summary"), "event lifecycle"));
  }
  if (transitionInput) {
    transitionInput.addEventListener("change", () => importJsonFile(
      transitionInput.files && transitionInput.files[0],
      document.getElementById("transition-status"), validateTransitionReplayPayload,
      renderTransitionReplay, document.getElementById("transition-summary"), "transition replay"));
  }
  if (window.location.search.includes("liquiditySnapshot=")) {
    loadLiquidityPreview();
  }
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { validateScanPayload, validateAuditPayload, validateLiquidityPayload, validateTransitionReplayPayload, renderTransitionReplay, validateEventLifecyclePayload, renderEventLifecycle, validateFrameworkIntelligencePayload, renderFrameworkIntelligence, validateFrameworkSourceAuditPayload, renderFrameworkSourceAudit, validateRegimeConditionedFrameworkPayload, renderRegimeConditionedFramework, validateAdaptiveEvidenceWeightingPayload, renderAdaptiveEvidenceWeighting, validateAdaptiveWeightStabilityPayload, renderAdaptiveWeightStability, isSafeLiquidityPreviewFilename, MAX_IMPORT_BYTES };
}
