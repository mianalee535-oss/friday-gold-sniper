"use strict";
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

if (typeof document !== "undefined") {
  const scanInput = document.getElementById("scan-file");
  const auditInput = document.getElementById("audit-file");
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
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { validateScanPayload, validateAuditPayload, MAX_IMPORT_BYTES };
}
