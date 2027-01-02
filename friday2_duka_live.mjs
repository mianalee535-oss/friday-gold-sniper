import { getHistoricalRates } from "dukascopy-node";

// Use the stable historical endpoint with explicit UTC windows. The real-time
// endpoint is experimental and its "last" aggregation path produced an empty
// internal bucket for XAUUSD on the scheduled runner.
const requests = {
  M5: { timeframe: "m5", lookbackHours: 36 },
  M15: { timeframe: "m15", lookbackHours: 72 },
  H1: { timeframe: "h1", lookbackHours: 24 * 14 },
  H4: { timeframe: "h4", lookbackHours: 24 * 60 },
};

const result = {};
const to = new Date();
for (const [label, spec] of Object.entries(requests)) {
  const from = new Date(to.getTime() - spec.lookbackHours * 60 * 60 * 1000);
  let rows;
  try {
    rows = await getHistoricalRates({
      instrument: "xauusd",
      timeframe: spec.timeframe,
      dates: { from, to },
      priceType: "bid",
      format: "json",
      retryCount: 3,
      pauseBetweenRetriesMs: 1000,
      // Empty daily buckets are normal on weekends and market holidays.
      // The adapter rejects an entirely empty timeframe after the request.
      retryOnEmpty: false,
      failAfterRetryCount: true,
    });
  } catch (error) {
    const detail = error instanceof Error ? error.message : String(error);
    throw new Error(`Dukascopy ${label} historical request failed: ${detail}`);
  }
  if (!Array.isArray(rows) || rows.length === 0) {
    throw new Error(`Dukascopy ${label} returned no candles in the requested window`);
  }
  result[label] = rows;
}
process.stdout.write(JSON.stringify(result));
