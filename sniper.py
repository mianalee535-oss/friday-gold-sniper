import csv
import json
import os
import requests
from datetime import datetime, timedelta, timezone

TD_KEY = os.environ.get("TWELVEDATA_API_KEY", "").strip()
GREEN_TOKEN = os.environ.get("GREENAPI_TOKEN", "").strip()
INSTANCE_ID = "710722829339"
CHAT_ID = "120363431600342174@g.us"
MUSCAT_TZ = timezone(timedelta(hours=4))
STATE_FILE = "sniper_state.json"
JOURNAL_FILE = "sniper_journal.csv"

# Note: ye script candle numbers se SMC logic lagati hai.
# Ye kisi paid indicator ki exact copy nahi hai.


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
    try:
        r = requests.get(url, params=params, timeout=20).json()
    except Exception as e:
        print("Twelve Data request fail:", e)
        return []
    if r.get("status") != "ok":
        print("Twelve Data error:", r.get("message", r))
        return []
    return r.get("values", [])


def parse_candles(raw):
    """Twelve Data newest pehle deta hai. Band candles ko purani -> nayi
    tartib me lao. raw[0] abhi banti hui candle hai, wo chor do."""
    out = []
    for x in reversed(raw[1:]):
        out.append({
            "o": float(x["open"]), "h": float(x["high"]),
            "l": float(x["low"]), "c": float(x["close"]),
        })
    return out


def calc_ema(candles, period=20):
    closes = [float(x["close"]) for x in reversed(candles[1:period + 15])]
    if not closes:
        return 0.0
    if len(closes) < period:
        return closes[-1]
    k = 2 / (period + 1)
    ema = sum(closes[:period]) / period
    for price in closes[period:]:
        ema = (price * k) + (ema * (1 - k))
    return ema


def check_usd_news(now_muscat):
    try:
        news_url = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
        r = requests.get(news_url, timeout=20).json()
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
    o, h, l, cl = c["o"], c["h"], c["l"], c["c"]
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


# ---------- SMC logic ----------

def find_swings(cs, n=2):
    """Fractal swing high/low: dono taraf n candles se uncha/neecha."""
    highs, lows = [], []
    for i in range(n, len(cs) - n):
        if all(cs[i]["h"] > cs[j]["h"] for j in range(i - n, i + n + 1) if j != i):
            highs.append((i, cs[i]["h"]))
        if all(cs[i]["l"] < cs[j]["l"] for j in range(i - n, i + n + 1) if j != i):
            lows.append((i, cs[i]["l"]))
    return highs, lows


def structure_read(cs, swing_highs, swing_lows):
    """Structure trend, BOS aur CHoCH band candle par."""
    last, prev = cs[-1], cs[-2]
    trend = "Range"
    if len(swing_highs) >= 2 and len(swing_lows) >= 2:
        hh = swing_highs[-1][1] > swing_highs[-2][1]
        hl = swing_lows[-1][1] > swing_lows[-2][1]
        lh = swing_highs[-1][1] < swing_highs[-2][1]
        ll = swing_lows[-1][1] < swing_lows[-2][1]
        if hh and hl:
            trend = "Bullish (HH + HL)"
        elif lh and ll:
            trend = "Bearish (LH + LL)"
        elif hh or hl:
            trend = "Bullish jhukao"
        elif lh or ll:
            trend = "Bearish jhukao"

    bos_up = bos_dn = choch_up = choch_dn = False
    # Aakhri swing jo band candle se pehle confirm ho chuka ho
    sh = [p for i, p in swing_highs if i <= len(cs) - 3]
    sl_ = [p for i, p in swing_lows if i <= len(cs) - 3]
    if sh and last["c"] > sh[-1] and prev["c"] <= sh[-1]:
        if trend.startswith("Bearish"):
            choch_up = True
        else:
            bos_up = True
    if sl_ and last["c"] < sl_[-1] and prev["c"] >= sl_[-1]:
        if trend.startswith("Bullish"):
            choch_dn = True
        else:
            bos_dn = True
    return trend, bos_up, bos_dn, choch_up, choch_dn


def find_order_blocks(cs):
    """Displacement candle se pehle wali mukhalif candle = Order Block.
    Sab se taza bullish aur bearish OB zone (low, high) wapas karo."""
    bodies = [abs(c["c"] - c["o"]) for c in cs[-20:]]
    avg_body = sum(bodies) / max(len(bodies), 1)
    bull_ob = bear_ob = None
    for i in range(1, len(cs)):
        body = cs[i]["c"] - cs[i]["o"]
        if body >= max(1.5, avg_body * 1.4) and cs[i - 1]["c"] < cs[i - 1]["o"]:
            bull_ob = (cs[i - 1]["l"], cs[i - 1]["h"])
        if -body >= max(1.5, avg_body * 1.4) and cs[i - 1]["c"] > cs[i - 1]["o"]:
            bear_ob = (cs[i - 1]["l"], cs[i - 1]["h"])
    return bull_ob, bear_ob


def find_fvgs(cs):
    """3-candle Fair Value Gap. Sab se taza unfilled bullish/bearish FVG."""
    bull_fvg = bear_fvg = None
    for i in range(2, len(cs)):
        if cs[i]["l"] > cs[i - 2]["h"]:
            zone = (cs[i - 2]["h"], cs[i]["l"])
            if all(cs[j]["c"] >= zone[0] for j in range(i, len(cs))):
                bull_fvg = zone
        if cs[i]["h"] < cs[i - 2]["l"]:
            zone = (cs[i]["h"], cs[i - 2]["l"])
            if all(cs[j]["c"] <= zone[1] for j in range(i, len(cs))):
                bear_fvg = zone
    return bull_fvg, bear_fvg


def zone_rejection(cs, zone, bullish):
    """Price zone me wapas aayi aur rejection close diya?"""
    if not zone:
        return False
    lo, hi = zone
    last = cs[-1]
    if bullish:
        touched = last["l"] <= hi + 0.5
        return touched and last["c"] > hi and last["c"] > last["o"]
    touched = last["h"] >= lo - 0.5
    return touched and last["c"] < lo and last["c"] < last["o"]


def equal_levels(swing_highs, swing_lows, tol=0.5):
    eqh = eql = None
    for a in range(len(swing_highs)):
        for b in range(a + 1, len(swing_highs)):
            if abs(swing_highs[a][1] - swing_highs[b][1]) <= tol:
                eqh = round((swing_highs[a][1] + swing_highs[b][1]) / 2, 2)
    for a in range(len(swing_lows)):
        for b in range(a + 1, len(swing_lows)):
            if abs(swing_lows[a][1] - swing_lows[b][1]) <= tol:
                eql = round((swing_lows[a][1] + swing_lows[b][1]) / 2, 2)
    return eqh, eql


def session_read(now_muscat):
    """Muscat time par London/New York tez waqt."""
    mins = now_muscat.hour * 60 + now_muscat.minute
    if 12 * 60 <= mins < 15 * 60:
        return "London Killzone (tez waqt)", True
    if 17 * 60 + 30 <= mins < 20 * 60 + 30:
        return "New York Killzone (tez waqt)", True
    if mins < 12 * 60:
        return "Asian Session (sust waqt, ehtiyat)", False
    return "Session darmiyan (ehtiyat)", False


def estimate_approx_move(cs, htf_bullish, htf_bearish, supply_zone, demand_zone, cl):
    last_5 = cs[-5:]
    bull_count = sum(1 for x in last_5 if x["c"] > x["o"])
    bear_count = 5 - bull_count
    avg_range = sum(x["h"] - x["l"] for x in last_5) / 5.0
    est_pips = int(round(avg_range * 15))
    dist_up = round(supply_zone - cl, 2)
    dist_dn = round(cl - demand_zone, 2)
    if bull_count >= 4 and htf_bullish:
        return f"Bullish Momentum ({bull_count}/5 green) — Approx +{est_pips} pips up towards {supply_zone:.2f} (Space: ${dist_up})"
    if bear_count >= 4 and htf_bearish:
        return f"Bearish Momentum ({bear_count}/5 red) — Approx -{est_pips} pips down towards {demand_zone:.2f} (Space: ${dist_dn})"
    if bull_count > bear_count:
        return f"Counter/Mild Bounce ({bull_count}/5 green) — Approx +{max(est_pips - 15, 20)} pips test towards {supply_zone:.2f}"
    if bear_count > bull_count:
        return f"Bearish Pressure ({bear_count}/5 red) — Approx -{max(est_pips - 15, 20)} pips dip towards {demand_zone:.2f}"
    return f"Sideways / Consolidation — Approx ±{est_pips} pips range between {demand_zone:.2f} and {supply_zone:.2f}"


# ---------- State / journal (GitHub par persist nahi hota) ----------

def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(state):
    try:
        with open(STATE_FILE, "w") as f:
            json.dump(state, f)
    except Exception as e:
        print("State save fail:", e)


def journal_signal(row):
    try:
        new = not os.path.exists(JOURNAL_FILE)
        with open(JOURNAL_FILE, "a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["time_muscat", "direction", "entry", "sl", "tp1", "tp2", "score", "reason"])
            w.writerow(row)
    except Exception as e:
        print("Journal fail:", e)


def duplicate_block(state, direction, price, now_muscat):
    """Same direction ka khula signal ho to naya roko, jab tak TP1/SL na ho.
    GitHub runner har dafa naya hota hai, is liye state aksar khali milega —
    ye guard sirf tab kaam karega jab state file maujood ho."""
    last = state.get("last_signal")
    if not last or last.get("direction") != direction:
        return False
    try:
        sent = datetime.fromisoformat(last["time"])
    except Exception:
        return False
    if now_muscat - sent > timedelta(hours=4):
        return False
    if direction == "BUY" and (price >= last["tp1"] or price <= last["sl"]):
        return False
    if direction == "SELL" and (price <= last["tp1"] or price >= last["sl"]):
        return False
    return True


# ---------- WhatsApp ----------

def send_whatsapp(msg):
    host = "https://7107.api.greenapi.com"
    url = f"{host}/waInstance{INSTANCE_ID}/sendMessage/{GREEN_TOKEN}"
    resp = requests.post(url, json={"chatId": CHAT_ID, "message": msg}, timeout=20)
    print("WhatsApp Status:", resp.status_code, resp.text)


def make_chart(cs, supply, demand, bull_ob, bear_ob, bull_fvg, bear_fvg, title):
    """PIL se saada candle chart + zones. Fail ho to None."""
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None
    try:
        data = cs[-40:]
        W, H = 900, 620
        top, bot = 60, H - 40
        hi = max(c["h"] for c in data)
        lo = min(c["l"] for c in data)
        pad = (hi - lo) * 0.08 + 0.5
        hi += pad
        lo -= pad

        def y(p):
            return top + (hi - p) / (hi - lo) * (bot - top)

        img = Image.new("RGB", (W, H), (10, 16, 32))
        d = ImageDraw.Draw(img, "RGBA")
        d.text((20, 18), title, fill=(245, 214, 120))
        step = (W - 140) / len(data)
        for zone, col, label in [
            (bull_ob, (60, 200, 140, 70), "Bullish OB"),
            (bear_ob, (235, 90, 90, 70), "Bearish OB"),
            (bull_fvg, (60, 160, 255, 55), "Bullish FVG"),
            (bear_fvg, (255, 160, 60, 55), "Bearish FVG"),
        ]:
            if zone and lo <= zone[0] <= hi:
                d.rectangle([10, y(zone[1]), W - 130, y(zone[0])], fill=col)
                d.text((W - 125, y(zone[1])), label, fill=(230, 230, 230))
        for price, col, label in [(supply, (235, 90, 90), "Supply"),
                                  (demand, (60, 200, 140), "Demand")]:
            if lo <= price <= hi:
                d.line([(10, y(price)), (W - 130, y(price))], fill=col, width=2)
                d.text((W - 125, y(price) - 6), f"{label} {price:.2f}", fill=col)
        for i, c in enumerate(data):
            x = 20 + i * step + step / 2
            col = (60, 200, 140) if c["c"] >= c["o"] else (235, 90, 90)
            d.line([(x, y(c["h"])), (x, y(c["l"]))], fill=col, width=2)
            d.rectangle([x - step * 0.32, y(max(c["o"], c["c"])),
                         x + step * 0.32, y(min(c["o"], c["c"]))], fill=col)
        path = "/tmp/friday_chart.png"
        img.save(path)
        return path
    except Exception as e:
        print("Chart fail:", e)
        return None


def send_chart(path, caption):
    host = "https://7107.api.greenapi.com"
    url = f"{host}/waInstance{INSTANCE_ID}/sendFileByUpload/{GREEN_TOKEN}"
    try:
        with open(path, "rb") as f:
            resp = requests.post(
                url,
                data={"chatId": CHAT_ID, "caption": caption},
                files={"file": ("friday_chart.png", f, "image/png")},
                timeout=30,
            )
        print("Chart Status:", resp.status_code, resp.text)
    except Exception as e:
        print("Chart send fail:", e)


# ---------- Main ----------

def detect_multi_pattern(cs):
    if len(cs) < 3:
        return "Single candle reading"
    a, b, c = cs[-3], cs[-2], cs[-1]
    if b["c"] < b["o"] and c["c"] > c["o"] and c["c"] >= b["o"] and c["o"] <= b["c"]:
        return "Bullish Engulfing"
    if b["c"] > b["o"] and c["c"] < c["o"] and c["c"] <= b["o"] and c["o"] >= b["c"]:
        return "Bearish Engulfing"
    if a["c"] < a["o"] and abs(b["c"] - b["o"]) < abs(a["c"] - a["o"]) * 0.4 and c["c"] > c["o"] and c["c"] > (a["o"] + a["c"]) / 2:
        return "Morning Star (reversal up)"
    if a["c"] > a["o"] and abs(b["c"] - b["o"]) < abs(a["c"] - a["o"]) * 0.4 and c["c"] < c["o"] and c["c"] < (a["o"] + a["c"]) / 2:
        return "Evening Star (reversal down)"
    if c["c"] > b["h"] and c["c"] > c["o"]:
        return "Bullish breakout candle"
    if c["c"] < b["l"] and c["c"] < c["o"]:
        return "Bearish breakout candle"
    return "No multi-candle pattern"

def atr(cs, period=14):
    if len(cs) < period + 1:
        return 0
    vals = []
    for i in range(-period, 0):
        vals.append(max(cs[i]["h"] - cs[i]["l"], abs(cs[i]["h"] - cs[i-1]["c"]), abs(cs[i]["l"] - cs[i-1]["c"])))
    return sum(vals) / len(vals)

def analyze():
    now_muscat = datetime.now(MUSCAT_TZ)
    time_str = format_12h(now_muscat)

    # Sirf Mon-Fri, subah 8:00 se raat 10:00 Muscat
    if now_muscat.weekday() >= 5 or not (8 <= now_muscat.hour < 22):
        print(f"[{time_str}] Market window band hai, skip")
        return

    news_ok, news_status = check_usd_news(now_muscat)

    c15 = get_candles("XAU/USD", "15min", 200)
    c1h = get_candles("XAU/USD", "1h", 120)
    c4h = get_candles("XAU/USD", "4h", 120)
    c1d = get_candles("XAU/USD", "1day", 60)
    eur15 = get_candles("EUR/USD", "15min", 30)
    if len(c15) < 30 or len(c1h) < 25 or len(c4h) < 25:
        print("Candle data incomplete")
        return

    cs = parse_candles(c15)
    closed, prev = cs[-1], cs[-2]
    o, h, l, cl = closed["o"], closed["h"], closed["l"], closed["c"]
    volatility = atr(cs)
    pattern = detect_candle_pattern(closed) + " | " + detect_multi_pattern(cs)

    recent = cs[-21:-1]
    supply_zone = max(c["h"] for c in recent)
    demand_zone = min(c["l"] for c in recent)

    # SMC structure
    swing_highs, swing_lows = find_swings(cs)
    trend, bos_up, bos_dn, choch_up, choch_dn = structure_read(cs, swing_highs, swing_lows)
    bull_ob, bear_ob = find_order_blocks(cs)
    bull_fvg, bear_fvg = find_fvgs(cs)
    eqh, eql = equal_levels(swing_highs, swing_lows)
    ob_bull_rej = zone_rejection(cs, bull_ob, True)
    ob_bear_rej = zone_rejection(cs, bear_ob, False)
    fvg_bull_rej = zone_rejection(cs, bull_fvg, True)
    fvg_bear_rej = zone_rejection(cs, bear_fvg, False)

    # Premium / Discount (range ka darmiyan = equilibrium)
    equilibrium = (supply_zone + demand_zone) / 2
    in_discount = cl < equilibrium
    in_premium = cl > equilibrium
    pd_text = "Discount (sasta hissa)" if in_discount else "Premium (mehnga hissa)"

    session_text, killzone = session_read(now_muscat)

    # HTF bias: 1H + 4H EMA20
    ema20_1h = calc_ema(c1h, 20)
    ema20_4h = calc_ema(c4h, 20)
    h1_bull = float(c1h[1]["close"]) > ema20_1h and float(c1h[1]["close"]) >= float(c1h[1]["open"])
    h1_bear = float(c1h[1]["close"]) < ema20_1h and float(c1h[1]["close"]) <= float(c1h[1]["open"])
    h4_bull = float(c4h[1]["close"]) > ema20_4h
    h4_bear = float(c4h[1]["close"]) < ema20_4h
    d1_bull = d1_bear = False
    month_high = month_low = None
    if len(c1d) > 22:
        ema20_1d = calc_ema(c1d, 20)
        d1_bull = float(c1d[1]["close"]) > ema20_1d
        d1_bear = float(c1d[1]["close"]) < ema20_1d
        month = parse_candles(c1d[:31])
        month_high = max(c["h"] for c in month)
        month_low = min(c["l"] for c in month)
    bull_htf_count = int(h1_bull) + int(h4_bull) + int(d1_bull)
    bear_htf_count = int(h1_bear) + int(h4_bear) + int(d1_bear)

    if bull_htf_count >= 2:
        htf_text = "Strong Bullish (1H + 4H Above EMA20)"
    elif bear_htf_count >= 2:
        htf_text = "Strong Bearish (1H + 4H Below EMA20)"
    elif bull_htf_count == 1:
        htf_text = "Bullish (ek HTF EMA20 ke upar)"
    elif bear_htf_count == 1:
        htf_text = "Bearish (ek HTF EMA20 ke neeche)"
    else:
        htf_text = "Mixed / Transition (1H & 4H Not Aligned)"

    approx_move = estimate_approx_move(
        cs, bull_htf_count >= 2, bear_htf_count >= 2,
        supply_zone, demand_zone, cl,
    )

    # EUR/USD inverse filter: EUR upar = dollar neeche = Gold ke liye acha.
    # Data fail ho to neutral, signal block nahi hoga.
    eur_bull = eur_bear = False
    eur_text = "Data nahi mila (neutral)"
    if len(eur15) > 22:
        eur_ema = calc_ema(eur15, 20)
        eur_close = float(eur15[1]["close"])
        eur_bull = eur_close > eur_ema
        eur_bear = eur_close < eur_ema
        eur_text = "EUR/USD upar (dollar kamzor)" if eur_bull else "EUR/USD neeche (dollar mazboot)"

    score = 0
    direction = "NO TRADE"
    reason = "Saaf SMC confirmation ka wait hai"

    # Score: trigger/zone 3 + HTF 2 + confirmation 2 + confluence 2 + news 1 = 10
    # ---- BUY ----
    near_demand = (l <= demand_zone + 2.5) and (cl > demand_zone + 1.5) and (cl > o)
    sweep_demand = (l < demand_zone) and (cl > demand_zone + 1.0) and (cl > o)
    sweep_demand_break = sweep_demand and cl > prev["h"]
    retest_breakout_up = (prev["c"] > supply_zone - 1.5) and (l <= supply_zone) and (cl > supply_zone)
    breakout_up = (cl > supply_zone) and (cl - o) >= 1.5
    buy_trigger = (near_demand or sweep_demand or retest_breakout_up or breakout_up
                   or ob_bull_rej or fvg_bull_rej or choch_up or bos_up)
    if buy_trigger:
        score = 3
        score += bull_htf_count  # dono HTF = 2, ek = 1
        if (cl - o) >= 1.5 or "Hammer" in pattern or "Marubozu" in pattern or bos_up or choch_up:
            score += 2
        confluence = 0
        if in_discount:
            confluence += 1
        if killzone:
            confluence += 1
        if eur_bull:
            confluence += 1
        if sweep_demand_break or ob_bull_rej or fvg_bull_rej:
            confluence += 1
        score += min(confluence, 2)
        if news_ok:
            score += 1
        score = min(score, 10)
        if score >= 7 and news_ok:
            direction = "BUY"
            if sweep_demand_break:
                reason = "Weak Low Sweep Rejection + Upar Break"
            elif ob_bull_rej:
                reason = "Bullish Order Block Rejection"
            elif fvg_bull_rej:
                reason = "Bullish FVG Rejection"
            elif choch_up:
                reason = "Bullish CHoCH Confirm"
            elif bos_up or breakout_up:
                reason = "Bullish BOS / Supply Breakout"
            elif near_demand:
                reason = "Demand Rejection + HTF Bullish"
            else:
                reason = "Supply Breakout Retest Hold"

    # ---- SELL ----
    near_supply = (h >= supply_zone - 2.5) and (cl < supply_zone - 1.5) and (cl < o)
    sweep_supply = (h > supply_zone) and (cl < supply_zone - 1.0) and (cl < o)
    sweep_supply_break = sweep_supply and cl < prev["l"]
    retest_breakout_down = (prev["c"] < demand_zone + 1.5) and (h >= demand_zone) and (cl < demand_zone)
    breakout_down = (cl < demand_zone) and (o - cl) >= 1.5
    sell_trigger = (near_supply or sweep_supply or retest_breakout_down or breakout_down
                    or ob_bear_rej or fvg_bear_rej or choch_dn or bos_dn)
    if direction == "NO TRADE" and sell_trigger:
        sell_score = 3
        sell_score += bear_htf_count
        if (o - cl) >= 1.5 or "Shooting Star" in pattern or "Marubozu" in pattern or bos_dn or choch_dn:
            sell_score += 2
        confluence = 0
        if in_premium:
            confluence += 1
        if killzone:
            confluence += 1
        if eur_bear:
            confluence += 1
        if sweep_supply_break or ob_bear_rej or fvg_bear_rej:
            confluence += 1
        sell_score += min(confluence, 2)
        if news_ok:
            sell_score += 1
        sell_score = min(sell_score, 10)
        if sell_score >= score or direction == "NO TRADE":
            score = sell_score
        if score >= 7 and news_ok:
            direction = "SELL"
            if sweep_supply_break:
                reason = "Strong High Sweep Rejection + Neeche Break"
            elif ob_bear_rej:
                reason = "Bearish Order Block Rejection"
            elif fvg_bear_rej:
                reason = "Bearish FVG Rejection"
            elif choch_dn:
                reason = "Bearish CHoCH Confirm"
            elif bos_dn or breakout_down:
                reason = "Bearish BOS / Demand Breakdown"
            elif near_supply:
                reason = "Supply Rejection + HTF Bearish"
            else:
                reason = "Demand Breakdown Retest Reject"

    if not news_ok and direction == "NO TRADE" and score >= 7:
        reason = "Setup bana tha lekin high-impact USD news window CLOSED hai, signal roka gaya"

    # VETO: countertrend premium BUY / discount SELL bina CHoCH/BOS ke nahi
    if direction == "BUY" and in_premium and bull_htf_count == 0 and not (choch_up or bos_up):
        direction = "NO TRADE"; score = min(score, 6); reason = "VETO: Premium me countertrend BUY, HTF khilaf, CHoCH/BOS nahi"
    if direction == "SELL" and in_discount and bear_htf_count == 0 and not (choch_dn or bos_dn):
        direction = "NO TRADE"; score = min(score, 6); reason = "VETO: Discount me countertrend SELL, HTF khilaf, CHoCH/BOS nahi"
    if direction == "BUY" and in_premium and not (choch_up or bos_up or sweep_demand_break):
        direction = "NO TRADE"; score = min(score, 6); reason = "VETO: Premium BUY bina structure break ke nahi"
    if direction == "SELL" and in_discount and not (choch_dn or bos_dn or sweep_supply_break):
        direction = "NO TRADE"; score = min(score, 6); reason = "VETO: Discount SELL bina structure break ke nahi"

    # Duplicate guard (state maujood ho tab hi kaam karega)
    state = load_state()
    if direction in ("BUY", "SELL") and duplicate_block(state, direction, cl, now_muscat):
        reason = f"Duplicate roka gaya: pehle wala {direction} signal abhi khula hai (TP1/SL nahi hua)"
        direction = "NO TRADE"

    entry = sl = tp1 = tp2 = None
    if direction in ("BUY", "SELL"):
        entry = cl
        if direction == "BUY":
            struct_sl = l - 1.0
            if bull_ob:
                struct_sl = min(struct_sl, bull_ob[0] - 0.5)
            dist = min(max(entry - struct_sl, 5.0), 9.0)  # 50-90 pips
            sl = round(entry - dist, 2)
            risk = entry - sl
            tp1 = entry + max(risk * 1.2, 6.0)
            # TP1 samne wale zone se pehle, agar munasib jagah ho
            blockers = [supply_zone]
            if bear_ob:
                blockers.append(bear_ob[0])
            if bear_fvg:
                blockers.append(bear_fvg[0])
            if eqh:
                blockers.append(eqh)
            ahead = [b for b in blockers if b - entry >= 4.0]
            if ahead:
                tp1 = min(tp1, min(ahead) - 0.3)
            tp1 = round(tp1, 2)
            tp2 = round(entry + max(risk * 2.0, (tp1 - entry) + risk), 2)
        else:
            struct_sl = h + 1.0
            if bear_ob:
                struct_sl = max(struct_sl, bear_ob[1] + 0.5)
            dist = min(max(struct_sl - entry, 5.0), 9.0)
            sl = round(entry + dist, 2)
            risk = sl - entry
            tp1 = entry - max(risk * 1.2, 6.0)
            blockers = [demand_zone]
            if bull_ob:
                blockers.append(bull_ob[1])
            if bull_fvg:
                blockers.append(bull_fvg[1])
            if eql:
                blockers.append(eql)
            ahead = [b for b in blockers if entry - b >= 4.0]
            if ahead:
                tp1 = max(tp1, max(ahead) + 0.3)
            tp1 = round(tp1, 2)
            tp2 = round(entry - max(risk * 2.0, (entry - tp1) + risk), 2)

        small_sig = (
            f"⚠️ GOLD {direction} SIGNAL ⚠️\n"
            f"Time: {time_str} (GMT+4) | Price: {cl:.2f}\n"
            f"Entry: {entry:.2f} | SL: {sl:.2f} | TP1: {tp1:.2f} | TP2: {tp2:.2f} | 0.01 Lot"
        )
        send_whatsapp(small_sig)

        # Chart image (optional, fail ho to signal/report phir bhi jayegi)
        chart = make_chart(cs, supply_zone, demand_zone, bull_ob, bear_ob,
                           bull_fvg, bear_fvg,
                           f"XAUUSD 15m | {direction} | {cl:.2f} | {time_str} Muscat")
        if chart:
            send_chart(chart, f"GOLD {direction} chart — Entry {entry:.2f} | SL {sl:.2f} | TP1 {tp1:.2f} | TP2 {tp2:.2f}")

        state["last_signal"] = {
            "direction": direction, "entry": entry, "sl": sl,
            "tp1": tp1, "tp2": tp2, "time": now_muscat.isoformat(),
        }
        save_state(state)
        journal_signal([now_muscat.strftime("%Y-%m-%d %H:%M"), direction,
                        entry, sl, tp1, tp2, score, reason])

    # SMC summary lines
    bos_text = ("Bullish BOS" if bos_up else "Bearish BOS" if bos_dn else
                "Bullish CHoCH" if choch_up else "Bearish CHoCH" if choch_dn else
                "BOS/CHoCH nahi mila")
    ob_text = ""
    if bull_ob:
        ob_text += f"Bullish OB {bull_ob[0]:.2f}-{bull_ob[1]:.2f} "
    if bear_ob:
        ob_text += f"Bearish OB {bear_ob[0]:.2f}-{bear_ob[1]:.2f}"
    fvg_text = ""
    if bull_fvg:
        fvg_text += f"Bullish FVG {bull_fvg[0]:.2f}-{bull_fvg[1]:.2f} "
    if bear_fvg:
        fvg_text += f"Bearish FVG {bear_fvg[0]:.2f}-{bear_fvg[1]:.2f}"
    eq_text = ""
    if eqh:
        eq_text += f"EQH {eqh:.2f} "
    if eql:
        eq_text += f"EQL {eql:.2f}"
    smc_lines = f"🏗️ Structure: {trend} | {bos_text}\n"
    if ob_text:
        smc_lines += f"🧱 Order Block: {ob_text.strip()}\n"
    if fvg_text:
        smc_lines += f"🕳️ FVG: {fvg_text.strip()}\n"
    if eq_text:
        smc_lines += f"💧 Liquidity: {eq_text.strip()}\n"
    smc_lines += f"⚖️ Zone: {pd_text} (Eq {equilibrium:.2f}) | 🕐 {session_text}\n"
    smc_lines += f"💵 Dollar Filter: {eur_text}\n"

    # Report har run jayegi, NO TRADE par bhi
    up_trig = round(supply_zone, 2)
    dn_trig = round(demand_zone, 2)
    report = (
        f"🤖 *F.R.I.D.A.Y. 15M GOLD SNIPER*\n"
        f"⏰ Time: {time_str} (Muscat) | Price: {cl:.2f}\n"
        f"📊 Decision: *{direction}* (Score: {score}/10)\n"
        f"🕯️ Closed 15m Candle: {pattern} (O:{o:.2f} H:{h:.2f} L:{l:.2f} C:{cl:.2f})\n"
        f"📈 HTF Bias: {htf_text}\n"
        f"{smc_lines}"
        f"🧭 Reason: {reason}\n"
        f"🔮 *Approx Candle Move:* {approx_move}\n"
        f"📰 USD News: {news_status}\n\n"
        f"🎯 *CONDITIONAL RANGE SETUPS (0.01 Lot):*\n"
        f"🔼 Upar Close > *{up_trig}* (BUY): Entry {up_trig} | SL {round(up_trig - 6.0, 2)} | TP1 {round(up_trig + 7.5, 2)} | TP2 {round(up_trig + 14.0, 2)}\n"
        f"🔽 Neechy Close < *{dn_trig}* (SELL): Entry {dn_trig} | SL {round(dn_trig + 6.0, 2)} | TP1 {round(dn_trig - 7.5, 2)} | TP2 {round(dn_trig - 14.0, 2)}\n\n"
        f"🛡️ *Note:* 0.01 Lot only. TP1 hit hotay hi SL ko Break-Even par shift karein.\n"
        f"ℹ️ Duplicate guard aur journal GitHub par hamesha yaad nahi rehte, "
        f"har run naya hota hai — apna record khud bhi rakhein."
    )
    send_whatsapp(report)


if __name__ == "__main__":
    analyze()
