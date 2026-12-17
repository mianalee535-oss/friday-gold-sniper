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
    url = "https://api.twelvedata.com/time_series"
    params = {
        "symbol": symbol,
        "interval": interval,
        "outputsize": outputsize,
        "timezone": "Asia/Muscat",
        "apikey": TD_KEY,
    }
    r = requests.get(url, params=params, timeout=20).json()
    if r.get("status") != "ok":
        print("Twelve Data error:", r.get("message", r))
        return []
    return r.get("values", [])


def check_usd_news(now_muscat):
    try:
        news_url = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
        r = requests.get(news_url, timeout=20).json()
        for ev in r:
            if ev.get("country") == "USD" and ev.get("impact") == "High":
                ev_dt = datetime.fromisoformat(ev["date"]).astimezone(MUSCAT_TZ)
                diff_mins = abs((now_muscat - ev_dt).total_seconds()) / 60.0
                if diff_mins <= 30:
                    return False, f"{ev.get('title')} ({format_12h(ev_dt)})"
        return True, "News Window Open"
    except Exception:
        return True, "News Check Skipped"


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
        return "Doji (Indecision)"
    if lower_wick > body * 2 and upper_wick < body * 0.5:
        return "Hammer / Bullish Pin Bar"
    if upper_wick > body * 2 and lower_wick < body * 0.5:
        return "Shooting Star / Bearish Pin Bar"
    if cl > o and body / rng >= 0.65:
        return "Strong Bullish Marubozu"
    if cl < o and body / rng >= 0.65:
        return "Strong Bearish Marubozu"
    return "Bullish Candle" if cl > o else "Bearish Candle"


def send_whatsapp(msg):
    host = "https://7107.api.greenapi.com"
    url = f"{host}/waInstance{INSTANCE_ID}/sendMessage/{GREEN_TOKEN}"
    resp = requests.post(url, json={"chatId": CHAT_ID, "message": msg}, timeout=20)
    print("WhatsApp Status:", resp.status_code, resp.text)


def analyze():
    now_muscat = datetime.now(MUSCAT_TZ)
    time_str = format_12h(now_muscat)

    # Sirf Mon-Fri, subah 8:00 se raat 10:00 Muscat
    if now_muscat.weekday() >= 5 or not (8 <= now_muscat.hour < 22):
        print(f"[{time_str}] Market window band hai, skip")
        return

    news_ok, news_status = check_usd_news(now_muscat)

    c15 = get_candles("XAU/USD", "15min", 60)
    c1h = get_candles("XAU/USD", "1h", 30)
    eur15 = get_candles("EUR/USD", "15min", 10)
    if len(c15) < 25 or len(c1h) < 10:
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

    h1_open = float(c1h[1]["open"])
    h1_close = float(c1h[1]["close"])
    htf_bullish = h1_close > h1_open
    htf_bearish = h1_close < h1_open

    eur_bull = float(eur15[1]["close"]) > float(eur15[1]["open"]) if len(eur15) > 2 else True

    score = 0
    direction = "NO TRADE"
    reason = ""

    near_demand = (l <= demand_zone + 2.5) and (cl > demand_zone + 1.5) and (cl > o)
    retest_breakout_up = (float(prev["close"]) > supply_zone - 1.5) and (l <= supply_zone) and (cl > supply_zone)
    breakout_up = (cl > supply_zone) and (cl - o) >= 1.5
    if near_demand or retest_breakout_up or breakout_up:
        score += 3
        if htf_bullish:
            score += 3
        if (cl - o) >= 1.5 or "Hammer" in pattern or "Marubozu" in pattern:
            score += 2
        if news_ok and eur_bull:
            score += 2
        if score >= 7:
            direction = "BUY"
            reason = "Demand Rejection + HTF Bullish" if near_demand else "Supply Breakout Confirmed"

    near_supply = (h >= supply_zone - 2.5) and (cl < supply_zone - 1.5) and (cl < o)
    retest_breakout_down = (float(prev["close"]) < demand_zone + 1.5) and (h >= demand_zone) and (cl < demand_zone)
    breakout_down = (cl < demand_zone) and (o - cl) >= 1.5
    if direction == "NO TRADE" and (near_supply or retest_breakout_down or breakout_down):
        score = 3
        if htf_bearish:
            score += 3
        if (o - cl) >= 1.5 or "Shooting Star" in pattern or "Marubozu" in pattern:
            score += 2
        if news_ok and not eur_bull:
            score += 2
        if score >= 7:
            direction = "SELL"
            reason = "Supply Rejection + HTF Bearish" if near_supply else "Demand Breakdown Confirmed"

    if direction == "NO TRADE":
        print(f"[{time_str}] NO TRADE (Price: {cl:.2f}, Score: {score}/10)")
        return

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
        f"🤖 *F.R.I.D.A.Y. GOLD SNIPER REPORT*\n"
        f"⏰ Time: {time_str} (Muscat) | Price: {cl:.2f}\n"
        f"📊 Decision: *{direction}* (Score: {score}/10)\n"
        f"🕯️ Closed 15m Candle: {pattern}\n"
        f"🧭 Structure & Reason: {reason}\n"
        f"📰 USD News: {news_status}\n\n"
        f"🔮 *CONDITIONAL RANGE PREDICTION:*\n"
        f"🔼 Agar 15m candle *{up_trig}* ke UPAR strong close de:\n"
        f"Entry: {up_trig} | SL: {round(up_trig - 6.0, 2)} | TP1: {round(up_trig + 7.5, 2)} | TP2: {round(up_trig + 14.0, 2)}\n"
        f"🔽 Agar 15m candle *{dn_trig}* ke NEECHY strong close de:\n"
        f"Entry: {dn_trig} | SL: {round(dn_trig + 6.0, 2)} | TP1: {round(dn_trig - 7.5, 2)} | TP2: {round(dn_trig - 14.0, 2)}\n\n"
        f"🛡️ *F.R.I.D.A.Y. Note:* 0.01 Lot only. TP1 hit hotay hi SL ko Entry (Break-Even) par shift kar dein."
    )
    send_whatsapp(report)


if __name__ == "__main__":
    analyze()
