import os
import requests
from datetime import datetime, timedelta, timezone

TD_KEY = os.environ.get("TWELVEDATA_API_KEY", "").strip()
GREEN_TOKEN = os.environ.get("GREENAPI_TOKEN", "").strip()
INSTANCE_ID = "710722829339"
CHAT_ID = "120363431600342174@g.us"
MUSCAT_TZ = timezone(timedelta(hours=4))

def format_12h(dt):
    h = dt.hour % 12
    if h == 0:
        h = 12
    return f"{h}:{dt.minute:02d}"

def get_candles(symbol, interval, outputsize=60):
    url = "https://api." + "twelvedata.com" + "/time_series"
    params = {
        "symbol": symbol,
        "interval": interval,
        "outputsize": outputsize,
        "timezone": "Asia/Muscat",
        "apikey": TD_KEY,
    }
    r = requests.get(url, params=params, timeout=20).json()
    if r.get("status") != "ok":
        print("Twelve Data error:", r.get("message"))
        return []
    return r.get("values", [])

def calc_ema(candles, period=20):
    closes = [float(x["close"]) for x in reversed(candles[1:period+15])]
    if len(closes) < period:
        return closes[-1]
    k = 2 / (period + 1)
    ema = sum(closes[:period]) / period
    for price in closes[period:]:
        ema = (price * k) + (ema * (1 - k))
    return ema

def check_usd_news(now_muscat):
    try:
        url = "https://nfs." + "faireconomy.media" + "/ff_calendar_thisweek.json"
        r = requests.get(url, timeout=20).json()
        for ev in r:
            if ev.get("country") == "USD" and ev.get("impact") == "High":
                ev_dt = datetime.fromisoformat(ev["date"]).astimezone(MUSCAT_TZ)
                diff_mins = abs((now_muscat - ev_dt).total_seconds()) / 60.0
                if diff_mins <= 30:
                    return False, f"CLOSED ({ev.get('title')} at {format_12h(ev_dt)})"
        return True, "OPEN (No High-Impact USD News within 30m)"
    except Exception:
        return True, "OPEN (News Feed Skipped)"

def detect_candle_pattern(c):
    o = float(c["open"])
    h = float(c["high"])
    l = float(c["low"])
    cl = float(c["close"])
    body = abs(cl - o)
    rng = max(h - l, 0.01)
    upper_wick = h - max(o, cl)
    lower_wick = min(o, cl) - l
    if body / rng < 0.15:
        return "Doji (Indecision / Liquidity Trap)"
    if lower_wick > body * 2 and upper_wick < body * 0.5:
        return "Hammer / Bullish Pin Bar"
    if upper_wick > body * 2 and lower_wick < body * 0.5:
        return "Shooting Star / Bearish Pin Bar"
    if cl > o and body / rng >= 0.65:
        return "Strong Bullish Marubozu"
    if cl < o and body / rng >= 0.65:
        return "Strong Bearish Marubozu"
    return "Bullish Candle" if cl > o else "Bearish Candle"

def estimate_approx_move(c15, htf_bullish, htf_bearish, supply_zone, demand_zone, cl):
    last_5 = c15[1:6]
    bull_count = sum(1 for x in last_5 if float(x["close"]) > float(x["open"]))
    bear_count = 5 - bull_count
    avg_range = sum(float(x["high"]) - float(x["low"]) for x in last_5) / 5.0
    est_pips = int(round(avg_range * 15))
    dist_up = round(supply_zone - cl, 2)
    dist_dn = round(cl - demand_zone, 2)

    if bull_count >= 4 and htf_bullish:
        return f"Bullish Momentum ({bull_count}/5 green) — Approx +{est_pips} pips up towards {supply_zone:.2f} (Space: ${dist_up})"
    elif bear_count >= 4 and htf_bearish:
        return f"Bearish Momentum ({bear_count}/5 red) — Approx -{est_pips} pips down towards {demand_zone:.2f} (Space: ${dist_dn})"
    elif bull_count > bear_count:
        return f"Counter/Mild Bounce ({bull_count}/5 green) — Approx +{max(est_pips - 15, 20)} pips test towards {supply_zone:.2f}"
    elif bear_count > bull_count:
        return f"Bearish Pressure ({bear_count}/5 red) — Approx -{max(est_pips - 15, 20)} pips dip towards {demand_zone:.2f}"
    else:
        return f"Sideways / Consolidation — Approx ±{est_pips} pips range between {demand_zone:.2f} and {supply_zone:.2f}"

def send_whatsapp(msg):
    url = "https://7107.api." + "greenapi.com" + f"/waInstance{INSTANCE_ID}/sendMessage/{GREEN_TOKEN}"
    resp = requests.post(url, json={"chatId": CHAT_ID, "message": msg}, timeout=20)
    print("WhatsApp Status:", resp.status_code, resp.text)

def analyze():
    now_muscat = datetime.now(MUSCAT_TZ)
    time_str = format_12h(now_muscat)

    if now_muscat.weekday() >= 5 or not (8 <= now_muscat.hour <= 22):
        print(f"[{time_str}] Market window band")
        return

    news_ok, news_status = check_usd_news(now_muscat)

    c15 = get_candles("XAU/USD", "15min", 60)
    c1h = get_candles("XAU/USD", "1h", 40)
    c4h = get_candles("XAU/USD", "4h", 40)
    if len(c15) < 25 or len(c1h) < 25 or len(c4h) < 25:
        print("Candle data incomplete")
        return

    closed = c15[1]
    prev = c15[2]
    o = float(closed["open"])
    h = float(closed["high"])
    l = float(closed["low"])
    cl = float(closed["close"])
    pattern = detect_candle_pattern(closed)

    recent_highs = [float(x["high"]) for x in c15[2:22]]
    recent_lows = [float(x["low"]) for x in c15[2:22]]
    supply_zone = max(recent_highs)
    demand_zone = min(recent_lows)

    ema20_1h = calc_ema(c1h, 20)
    ema20_4h = calc_ema(c4h, 20)
    h1_bull = float(c1h[1]["close"]) > ema20_1h and float(c1h[1]["close"]) >= float(c1h[1]["open"])
    h1_bear = float(c1h[1]["close"]) < ema20_1h and float(c1h[1]["close"]) <= float(c1h[1]["open"])
    h4_bull = float(c4h[1]["close"]) > ema20_4h
    h4_bear = float(c4h[1]["close"]) < ema20_4h

    htf_bullish = h1_bull and h4_bull
    htf_bearish = h1_bear and h4_bear

    if htf_bullish:
        htf_text = "Strong Bullish (1H + 4H Above EMA20)"
    elif htf_bearish:
        htf_text = "Strong Bearish (1H + 4H Below EMA20)"
    else:
        htf_text = "Mixed / Transition (1H & 4H Not Aligned)"

    approx_move = estimate_approx_move(c15, htf_bullish, htf_bearish, supply_zone, demand_zone, cl)

    score = 0
    direction = "NO TRADE"
    reason = "Waiting for 1H + 4H alignment & clean SMC confirmation"

    near_demand = (l <= demand_zone + 2.5) and (cl > demand_zone + 1.5) and (cl > o)
    retest_breakout_up = (float(prev["close"]) > supply_zone - 1.5) and (l <= supply_zone) and (cl > supply_zone)
    if htf_bullish and (near_demand or retest_breakout_up):
        score = 6
        if (cl - o) >= 1.5 or "Hammer" in pattern or "Marubozu" in pattern:
            score += 2
        if news_ok:
            score += 2
        if score >= 8:
            direction = "BUY"
            reason = "1H+4H Bullish Trend + Demand Rejection" if near_demand else "1H+4H Bullish Trend + Supply Breakout Retest"

    near_supply = (h >= supply_zone - 2.5) and (cl < supply_zone - 1.5) and (cl < o)
    retest_breakout_down = (float(prev["close"]) < demand_zone + 1.5) and (h >= demand_zone) and (cl < demand_zone)
    if direction == "NO TRADE" and htf_bearish and (near_supply or retest_breakout_down):
        score = 6
        if (o - cl) >= 1.5 or "Shooting Star" in pattern or "Marubozu" in pattern:
            score += 2
        if news_ok:
            score += 2
        if score >= 8:
            direction = "SELL"
            reason = "1H+4H Bearish Trend + Supply Rejection" if near_supply else "1H+4H Bearish Trend + Demand Breakdown Retest"

    if direction in ("BUY", "SELL"):
        if direction == "BUY":
            entry = cl
            sl = max(round(l - 1.5, 2), round(entry - 7.5, 2))
            sl = min(sl, round(entry - 5.0, 2))
            risk = round(entry - sl, 2)
            tp1 = round(entry + max(risk * 1.2, 6.0), 2)
            tp2 = round(entry + (risk * 2.2), 2)
        else:
            entry = cl
            sl = min(round(h + 1.5, 2), round(entry + 7.5, 2))
            sl = max(sl, round(entry + 5.0, 2))
            risk = round(sl - entry, 2)
            tp1 = round(entry - max(risk * 1.2, 6.0), 2)
            tp2 = round(entry - (risk * 2.2), 2)

        small_sig = (
            f"⚠️ GOLD {direction} SIGNAL ⚠️\n"
            f"Time: {time_str} (GMT+4) | Price: {cl:.2f}\n"
            f"Entry: {entry:.2f} | SL: {sl:.2f} | TP1: {tp1:.2f} | TP2: {tp2:.2f} | 0.01 Lot"
        )
        send_whatsapp(small_sig)

    up_trig = round(supply_zone, 2)
    dn_trig = round(demand_zone, 2)
    report = (
        f"🤖 *F.R.I.D.A.Y. 15M GOLD SNIPER*\n"
        f"⏰ Time: {time_str} (Muscat) | Price: {cl:.2f}\n"
        f"📊 Decision: *{direction}* (Score: {score}/10)\n"
        f"🕯️ Closed 15m Candle: {pattern} (O:{o:.2f} H:{h:.2f} L:{l:.2f} C:{cl:.2f})\n"
        f"📈 HTF Bias: {htf_text}\n"
        f"🧭 Reason: {reason}\n"
        f"🔮 *Approx Candle Move:* {approx_move}\n"
        f"📰 USD News: {news_status}\n\n"
        f"🎯 *CONDITIONAL RANGE SETUPS (0.01 Lot):*\n"
        f"🔼 Upar Close > *{up_trig}* (BUY): Entry {up_trig} | SL {round(up_trig - 6.0, 2)} | TP1 {round(up_trig + 7.5, 2)} | TP2 {round(up_trig + 14.0, 2)}\n"
        f"🔽 Neechy Close < *{dn_trig}* (SELL): Entry {dn_trig} | SL {round(dn_trig + 6.0, 2)} | TP1 {round(dn_trig - 7.5, 2)} | TP2 {round(dn_trig - 14.0, 2)}\n\n"
        f"🛡️ *Note:* 0.01 Lot only. TP1 hit hotay hi SL ko Break-Even par shift karein."
    )
    send_whatsapp(report)

if __name__ == "__main__":
    analyze()
