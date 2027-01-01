"use strict";

// Static, offline-only viewer. It never connects to a market feed or broker.
document.documentElement.dataset.auraMode = "research-only";

const byId = (id) => document.getElementById(id);
const renderText = (node, value) => { node.textContent = String(value); };
const isObject = (value) => value !== null && typeof value === "object" && !Array.isArray(value);

function renderReplay(report) {
  const target = byId("replay-result");
  const latestTitle = byId("latest-replay-title");
  const latestSummary = byId("latest-replay-summary");
  const latestDetails = byId("latest-replay-details");
  if (!isObject(report) || typeof report.state !== "string"
      || typeof report.research_only !== "boolean" || typeof report.actionable !== "boolean") {
    throw new Error("Unsupported replay report: required status fields are missing.");
  }
  if (report.actionable !== false || report.research_only !== true) {
    throw new Error("Unsafe report flags: only research_only=true and actionable=false are accepted.");
  }
  const counts = isObject(report.verdict_counts) ? report.verdict_counts : {};
  const rows = Object.entries(counts).filter(([key, value]) =>
    typeof key === "string" && Number.isFinite(value) && value >= 0);
  target.replaceChildren();
  const heading = document.createElement("strong");
  heading.textContent = report.state === "VERIFIED" ? "Replay report loaded" : "Replay report is not verified";
  target.append(heading);
  const summary = document.createElement("p");
  summary.textContent = [report.instrument || "Instrument unavailable", report.interval || "Interval unavailable",
    "Bars: " + (Number.isInteger(report.bars_supplied) ? report.bars_supplied : "n/a"),
    "Observations: " + (Number.isInteger(report.observations) ? report.observations : "n/a"),
    "Ledger write: " + (report.ledger_state || "not reported")].join(" · ");
  target.append(summary);
  if (rows.length) {
    const list = document.createElement("ul");
    for (const [state, count] of rows) {
      const item = document.createElement("li"); item.textContent = state + ": " + count; list.append(item);
    }
    target.append(list);
  }
  const caution = document.createElement("p");
  caution.className = "caution";
  caution.textContent = "Imported report only. No live signal or trading instruction is produced.";
  target.append(caution);
  if (latestTitle && latestSummary && latestDetails) {
    latestTitle.textContent = report.state === "VERIFIED" ? "Replay imported" : "Replay unavailable";
    latestSummary.textContent = [report.instrument || "Instrument unavailable",
      report.interval || "Interval unavailable",
      "Bars: " + (Number.isInteger(report.bars_supplied) ? report.bars_supplied : "n/a"),
      "Observations: " + (Number.isInteger(report.observations) ? report.observations : "n/a")].join(" · ");
    latestDetails.replaceChildren();
    const details = document.createElement("p");
    details.textContent = rows.length ? rows.map(([state, count]) => state + ": " + count).join(" · ") : "No verdict counts supplied.";
    latestDetails.append(details);
  }
}

function renderLedger(raw) {
  const target = byId("ledger-result");
  const lines = raw.split(/\r?\n/);
  if (lines[lines.length - 1] === "") lines.pop();
  if (!lines.length) throw new Error("Ledger file is empty.");
  if (lines.some((line) => !line.trim())) throw new Error("Ledger contains a blank line; import refused.");
  if (lines.length > 10000) throw new Error("Ledger exceeds the 10,000-record browser display limit.");
  const entries = lines.map((line, index) => {
    let item;
    try { item = JSON.parse(line); } catch (_) { throw new Error("Invalid JSON on ledger line " + (index + 1) + "."); }
    if (!isObject(item) || !Number.isInteger(item.sequence) || item.sequence !== index + 1
        || typeof item.event_id !== "string" || typeof item.instrument !== "string"
        || typeof item.occurred_at !== "string" || typeof item.state !== "string"
        || !isObject(item.snapshot) || typeof item.previous_hash !== "string"
        || typeof item.record_hash !== "string"
        || !/^[0-9a-f]{64}$/.test(item.previous_hash)
        || !/^[0-9a-f]{64}$/.test(item.record_hash)
        || !["UNAVAILABLE", "NO_TRADE", "CONFLICT", "RESEARCH_CANDIDATE"].includes(item.state)
        || !item.event_id.trim() || !item.instrument.trim()) {
      throw new Error("Ledger schema/sequence check failed at line " + (index + 1) + ".");
    }
    return item;
  });
  target.replaceChildren();
  const heading = document.createElement("strong");
  heading.textContent = entries.length + " ledger record(s) loaded"; target.append(heading);
  const list = document.createElement("ul");
  for (const item of entries.slice(-12).reverse()) {
    const row = document.createElement("li");
    row.textContent = item.sequence + ". " + item.instrument + " · " + item.state + " · " + item.occurred_at;
    list.append(row);
  }
  target.append(list);
  const caution = document.createElement("p");
  caution.className = "caution";
  caution.textContent = "Schema/sequence checked only. SHA-256 chain and record hashes are NOT verified in this browser view.";
  target.append(caution);
}

async function readFile(input, handler, target) {
  const file = input.files && input.files[0];
  if (!file) return;
  if (file.size > 10 * 1024 * 1024) { renderText(target, "File too large (10 MB maximum)."); return; }
  try {
    const contents = await file.text();
    if (input.id === "replay-file") handler(JSON.parse(contents));
    else handler(contents);
  } catch (error) {
    renderText(target, "Could not load file: " + (error && error.message ? error.message : "invalid input"));
  }
}

const replayInput = byId("replay-file");
const ledgerInput = byId("ledger-file");
if (replayInput && ledgerInput) {
  replayInput.addEventListener("change", () => readFile(replayInput, renderReplay, byId("replay-result")));
  ledgerInput.addEventListener("change", () => readFile(ledgerInput, renderLedger, byId("ledger-result")));
}

function validateApiStatus(payload) {
  const gates=["market_data","session","news","execution"], caps=["live_market_data","continuous_scanning","broker_connection","notifications"];
  if (!isObject(payload)||payload.api_version!=="1"||payload.system!=="A.U.R.A."||payload.mode!=="RESEARCH_ONLY"
      ||payload.research_only!==true||payload.actionable!==false||!isObject(payload.gates)||!isObject(payload.capabilities)
      ||!gates.every(k=>payload.gates[k]==="UNAVAILABLE")||!caps.every(k=>payload.capabilities[k]===false))
    throw new Error("Unsafe or unsupported API status.");
}
async function loadApiStatus() {
  const target=byId("api-status"); if(!target)return;
  try {
    const request=globalThis["fetch"];
    if(typeof request!=="function")throw new Error("Fetch unavailable");
    const response=await request("./api/v1/status",{method:"GET",cache:"no-store",credentials:"same-origin"});
    if(!response||!response.ok)throw new Error("API unavailable");
    validateApiStatus(await response.json());
    target.textContent="Local API connected · RESEARCH_ONLY · all four critical gates UNAVAILABLE · actionable disabled.";
    target.dataset.connection="connected"; byId("api-mode").textContent="RESEARCH_ONLY";
  } catch (_) {
    target.textContent="Local API not connected · offline preview · all critical gates remain UNAVAILABLE.";
    target.dataset.connection="offline"; byId("api-mode").textContent="OFFLINE";
  }
}
loadApiStatus();
