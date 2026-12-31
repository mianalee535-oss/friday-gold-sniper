import { getRealTimeRates } from "dukascopy-node";

const requests = {
  M5: { timeframe: "m5", last: 180 },
  M15: { timeframe: "m15", last: 180 },
  H1: { timeframe: "h1", last: 120 },
  H4: { timeframe: "h4", last: 120 },
};

const result = {};
for (const [label, spec] of Object.entries(requests)) {
  const rows = await getRealTimeRates({
    instrument: "xauusd",
    timeframe: spec.timeframe,
    last: spec.last,
    priceType: "bid",
    format: "json",
  });
  if (!Array.isArray(rows) || rows.length === 0) {
    throw new Error(`Dukascopy ${label} returned no latest candles`);
  }
  result[label] = rows;
}
process.stdout.write(JSON.stringify(result));
