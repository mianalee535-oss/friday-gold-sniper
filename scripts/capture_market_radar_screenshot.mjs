import { chromium } from "playwright";

const browser = await chromium.launch({ headless: true });
try {
  const page = await browser.newPage({
    viewport: { width: 1600, height: 1200 },
    deviceScaleFactor: 1,
  });
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.goto(
    "http://127.0.0.1:8765/?liquiditySnapshot=liquidity-intelligence-report.json",
    { waitUntil: "networkidle" },
  );
  await page.locator(".liquidity-timeframe").first().waitFor({ timeout: 15000 });
  const status = await page.locator("#liquidity-status").textContent();
  if (!status || !status.startsWith("Loaded read-only historical preview:")) {
    throw new Error("Historical liquidity preview did not load.");
  }
  if (errors.length) throw new Error("Dashboard browser errors: " + errors.join("; "));
  await page.screenshot({
    path: "friday-jarvis-dashboard.png",
    fullPage: true,
    animations: "disabled",
  });
  console.log("Captured real F.R.I.D.A.Y. Jarvis dashboard with historical research snapshot.");
} finally {
  await browser.close();
}
