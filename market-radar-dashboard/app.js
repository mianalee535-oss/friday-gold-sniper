"use strict";
// Honest static product shell: never fabricates quotes, events, predictions or accuracy.
document.documentElement.dataset.radarMode = "research-only";
const requiredIds = ["api-status", "market-feed", "event-stream"];
function assertNoDemoData() {
  const forbidden = document.querySelectorAll("[data-demo-price], [data-demo-signal], [data-demo-accuracy]");
  if (forbidden.length) throw new Error("Demo market data is forbidden in the Radar workspace.");
}
assertNoDemoData();
