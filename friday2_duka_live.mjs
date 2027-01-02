import { getHistoricalRates } from "dukascopy-node";

// Fetch one-minute BID candles once, then aggregate locally. The provider's
// H1 aggregation path has returned an internal undefined-bucket TypeError.
// A single source timeframe avoids four separate aggregation paths.
const to = new Date();
const from = new Date(to.getTime() - 14 * 24 * 60 * 60 * 1000);
let rows;
try {
  rows = await getHistoricalRates({
    instrument: "xauusd",
    timeframe: "m1",
    dates: { from, to },
    priceType: "bid",
    format: "json",
    ignoreFlats: false,
    retryCount: 3,
    pauseBetweenRetriesMs: 1000,
    // A multi-day window legitimately contains empty weekend/holiday periods.
    retryOnEmpty: false,
    failAfterRetryCount: true,
  });
} catch (error) {
  const detail = error instanceof Error ? error.message : String(error);
  throw new Error(`Dukascopy M1 historical request failed: ${detail}`);
}
if (!Array.isArray(rows) || rows.length === 0) {
  throw new Error("Dukascopy M1 returned no candles in the 14-day window");
}
process.stdout.write(JSON.stringify({ M1: rows }));
