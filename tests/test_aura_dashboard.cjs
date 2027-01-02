"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

class Element {
  constructor(id) { this.id = id; this.children = []; this.listeners = {}; this.files = []; this.textContent = ""; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = [...nodes]; this.textContent = ""; }
  addEventListener(name, callback) { this.listeners[name] = callback; }
  async dispatch(name) { if (this.listeners[name]) await this.listeners[name](); }
  set className(value) { this._className = value; }
  get className() { return this._className; }
  get renderedText() { return this.textContent + this.children.map((child) => child.renderedText || child.textContent || "").join(" "); }
}
function harness() {
  const nodes = Object.fromEntries(["replay-file", "ledger-file", "replay-result", "ledger-result", "latest-replay-title", "latest-replay-summary", "latest-replay-details"].map((id) => [id, new Element(id)]));
  const document = { documentElement: { dataset: {} }, getElementById: (id) => nodes[id], createElement: () => new Element("created") };
  const source = fs.readFileSync("aura-dashboard/app.js", "utf8");
  vm.runInNewContext(source, { document, Number, Object, String, Error, JSON });
  return nodes;
}
const file = (value) => ({ size: Buffer.byteLength(value), text: async () => value });

test("dashboard accepts a research-only replay report", async () => {
  const n = harness();
  n["replay-file"].files = [file(JSON.stringify({state:"VERIFIED",research_only:true,actionable:false,instrument:"XAUUSD",interval:"M15",bars_supplied:100,observations:70,verdict_counts:{NO_TRADE:70}}))];
  await n["replay-file"].dispatch("change");
  assert.match(n["replay-result"].renderedText, /Replay report loaded/);
  assert.match(n["replay-result"].renderedText, /XAUUSD/);
  assert.equal(n["latest-replay-title"].textContent, "Replay imported");
  assert.match(n["latest-replay-summary"].textContent, /M15/);
});

test("dashboard rejects any replay marked actionable", async () => {
  const n = harness();
  n["replay-file"].files = [file(JSON.stringify({state:"VERIFIED",research_only:true,actionable:true}))];
  await n["replay-file"].dispatch("change");
  assert.match(n["replay-result"].textContent, /Unsafe report flags/);
});

test("dashboard parses multiple JSONL ledger records", async () => {
  const n = harness();
  const record = (sequence) => JSON.stringify({sequence,event_id:"e"+sequence,instrument:"XAUUSD",occurred_at:"2027-01-01T00:00:00Z",state:"NO_TRADE",snapshot:{},previous_hash:"0".repeat(64),record_hash:"a".repeat(64)});
  n["ledger-file"].files = [file(record(1)+"\n"+record(2)+"\n")];
  await n["ledger-file"].dispatch("change");
  assert.match(n["ledger-result"].renderedText, /2 ledger record/);
  assert.match(n["ledger-result"].renderedText, /SHA-256 chain.*NOT verified/i);
});

test("dashboard rejects malformed ledger sequence", async () => {
  const n = harness();
  const bad = JSON.stringify({sequence:2,event_id:"e",instrument:"XAUUSD",occurred_at:"2027-01-01T00:00:00Z",state:"NO_TRADE",snapshot:{},previous_hash:"0",record_hash:"a"});
  n["ledger-file"].files = [file(bad)];
  await n["ledger-file"].dispatch("change");
  assert.match(n["ledger-result"].textContent, /schema\/sequence check failed/);
});

test("dashboard rejects blank lines in ledger files", async () => {
  const n = harness();
  const record = JSON.stringify({sequence:1,event_id:"e",instrument:"XAUUSD",occurred_at:"2027-01-01T00:00:00Z",state:"NO_TRADE",snapshot:{},previous_hash:"0".repeat(64),record_hash:"a".repeat(64)});
  n["ledger-file"].files = [file(record+"\n\n")];
  await n["ledger-file"].dispatch("change");
  assert.match(n["ledger-result"].textContent, /blank line/);
});

test("dashboard rejects malformed hash fields and unknown states", async () => {
  const n = harness();
  const bad = JSON.stringify({sequence:1,event_id:"e",instrument:"XAUUSD",occurred_at:"2027-01-01T00:00:00Z",state:"ACTIONABLE",snapshot:{},previous_hash:"0",record_hash:"a"});
  n["ledger-file"].files = [file(bad)];
  await n["ledger-file"].dispatch("change");
  assert.match(n["ledger-result"].textContent, /schema\/sequence check failed/);
});
