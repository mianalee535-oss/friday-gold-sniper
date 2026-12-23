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
    if not isinstance(r, dict) or r.get("status") != "ok":
        print("Twelve Data error:", r.get("message", r))
        return []
    return r.get("values", [])


def parse_candles(raw):
    """Twelve Data newest pehle deta hai. Band candles ko purani -> nayi
    tartib me lao. raw[0] abhi banti hui candle hai, wo chor do."""
    out = []
    for x in reversed(raw[1:]):
        try:
            out.append({
                "o": float(x["open"]), "h": float(x["high"]),
                "l": float(x["low"]), "c": float(x["close"]),
                "t": x.get("datetime"),
            })
        except Exception as e:
            print("Candle parse skip:", e)
    return out


def stale_entry_reason(direction, entry_close, latest_price=None,
                       closed_candle_age_minutes=None):
    """STALE-ENTRY GUARD (2026-12-23 live fail): band candle ke close par
    bana signal tab hi jayega jab latest price (forming candle close / live
    tick) entry se 20 pips (2.0) ke andar ho. Price trade ki direction me
    pehle hi 20+ pips chal chuka ho to entry purani hai, chase hoga.
    Band candle ka start 31 minute se purana ho (ek poori candle miss)
    to bhi signal stale hai. Wapas: wajah ya None."""
    if closed_candle_age_minutes is not None and closed_candle_age_minutes > 31:
        return (f"VETO STALE: Band candle {closed_candle_age_minutes:.0f} minute "
                f"purani hai, taza candle ka data nahi mila - purani entry "
                f"par signal nahi")
    if latest_price is None or direction not in ("BUY", "SELL"):
        return None
    travelled = (latest_price - entry_close) if direction == "BUY" \
        else (entry_close - latest_price)
    if travelled > 2.0:
        return (f"VETO STALE: Entry {entry_close:.2f} purani ho gayi hai, "
                f"latest price {latest_price:.2f} trade ki direction me "
                f"pehle hi {travelled * 10:.0f} pips chal chuka hai - "
                f"chase entry nahi")
    if travelled < -2.0:
        return (f"VETO STALE: Entry {entry_close:.2f} se latest price "
                f"{latest_price:.2f} {abs(travelled) * 10:.0f} pips ulta "
                f"ja chuka hai, setup ka close ab valid nahi - signal nahi")
    return None


def htf_wording(align_bull, align_bear, htf_strong_bull=False,
                htf_strong_bear=False):
    """HTF Bias aur Alignment ek hi counts se bante hain, kabhi aapas me
    takrayenge nahi. Barabar hon to Mixed/Neutral, majority ho to wahi
    direction dono jagah. Wapas: (bias_text, alignment_text)."""
    if align_bull > align_bear:
        bias = "Strong Bullish (1H + 4H EMA20 ke upar)" if htf_strong_bull \
            else "Bullish jhukao"
        return bias, f"{align_bull}/4 bullish"
    if align_bear > align_bull:
        bias = "Strong Bearish (1H + 4H EMA20 ke neeche)" if htf_strong_bear \
            else "Bearish jhukao"
        return bias, f"{align_bear}/4 bearish"
    return ("Mixed / Neutral",
            f"{align_bull}/4 mixed (bullish {align_bull}, bearish {align_bear})")


def calc_ema(candles, period=20):
    closes = []
    for x in reversed(candles[1:period + 15]):
        try:
            closes.append(float(x["close"]))
        except Exception as e:
            print("EMA candle skip:", e)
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
        win = [j for j in range(i - n, i + n + 1) if j != i]
        if all(cs[i]["h"] >= cs[j]["h"] for j in win) and any(cs[i]["h"] > cs[j]["h"] for j in win):
            highs.append((i, cs[i]["h"]))
        if all(cs[i]["l"] <= cs[j]["l"] for j in win) and any(cs[i]["l"] < cs[j]["l"] for j in win):
            lows.append((i, cs[i]["l"]))

    def dedupe(swings, want_max):
        out = []
        for idx, price in swings:
            if out and idx - out[-1][0] <= 2 and abs(price - out[-1][1]) <= 0.5:
                if (want_max and price > out[-1][1]) or (not want_max and price < out[-1][1]):
                    out[-1] = (idx, price)
                continue
            out.append((idx, price))
        return out

    return dedupe(highs, True), dedupe(lows, False)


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
            zone = (cs[i - 1]["l"], cs[i - 1]["h"])
            # Mitigated OB (price zone ke paar close ho gayi) ab blocker nahi
            if all(cs[j]["c"] >= zone[0] for j in range(i, len(cs))):
                bull_ob = zone
        if -body >= max(1.5, avg_body * 1.4) and cs[i - 1]["c"] > cs[i - 1]["o"]:
            zone = (cs[i - 1]["l"], cs[i - 1]["h"])
            if all(cs[j]["c"] <= zone[1] for j in range(i, len(cs))):
                bear_ob = zone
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



# ---------- State / journal (GitHub par persist nahi hota) ----------

def load_state():
    try:
        with open(STATE_FILE) as f:
            state = json.load(f)
        return state if isinstance(state, dict) else {}
    except Exception as e:
        print("State load fail (khali state se aage):", e)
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
    if not isinstance(state, dict):
        return False
    last = state.get("last_signal")
    if not isinstance(last, dict) or last.get("direction") != direction:
        return False
    try:
        sent = datetime.fromisoformat(last["time"])
        if sent.tzinfo is None:
            sent = sent.replace(tzinfo=MUSCAT_TZ)
        tp1, sl = float(last["tp1"]), float(last["sl"])
    except Exception as e:
        print("Duplicate state parh nahi saka (guard skip):", e)
        return False
    if now_muscat - sent > timedelta(hours=4):
        return False
    if direction == "BUY" and (price >= tp1 or price <= sl):
        return False
    if direction == "SELL" and (price <= tp1 or price >= sl):
        return False
    return True


# ---------- WhatsApp ----------

def send_whatsapp(msg):
    """Non-fatal: GreenAPI timeout delivery ke baad bhi aa sakta hai.
    Error print hoga, lekin poora workflow fail nahi hoga."""
    host = "https://7107.api.greenapi.com"
    url = f"{host}/waInstance{INSTANCE_ID}/sendMessage/{GREEN_TOKEN}"
    try:
        resp = requests.post(url, json={"chatId": CHAT_ID, "message": msg}, timeout=20)
        print("WhatsApp Status:", resp.status_code, resp.text)
        return resp.status_code < 400
    except Exception as e:
        print("WhatsApp send fail (non-fatal):", e)
        return False


def make_chart(cs, supply, demand, bull_ob, bear_ob, bull_fvg, bear_fvg, title):
    """PIL se saada candle chart + zones. Fail ho to None."""
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None
    try:
        data = cs[-40:]
        if not data:
            print("Chart skip: candle data khali")
            return None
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
            if price is not None and lo <= price <= hi:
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
    if not path or not os.path.exists(path):
        print("Chart send skip: file nahi mili", path)
        return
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

def detect_momentum(cs, volatility=0, bos_up=False, choch_up=False,
                    bos_dn=False, choch_dn=False):
    """MOMENTUM LAW (2026-12-23): aakhri 4 band 15m candles ke andar
    2 lagatar big-body candles ek hi direction me hon. Gold threshold:
    body kam az kam max(2.5, 0.8*ATR) yani aam halat me 25+ pips, aur
    body/range >= 0.55. Saath BOS/CHoCH usi direction me ho, ya dusri
    candle pehli ke high/low ke paar close kare.

    Big-body pair ke baad zyada se zyada 2 candles tak momentum zinda
    reh sakta hai (maslan chhota pullback, phir aligned rejection
    close), lekin sirf tab jab:
    - beech ki kisi candle ka strong opposite body/rejection close na
      aaya ho aur koi close structure invalidation ke paar na gaya ho
      (Bullish: pair ki pehli candle ke open aur dusri candle ke low,
      dono me se jo upar ho, us ke barabar/neeche close = cancel;
      Bearish is ka mirror hai), aur
    - aakhri candle aligned strong-body ya aligned rejection close de
      (direction me close, mukhalif wick body se kam na ho aur close
      candle ke direction wale teesre hisse me ho), YA structure hold
      kare (aakhri close invalidation ke direction wali taraf rahe aur
      pair ki kul move ke darmiyan se peeche na hate).
    In sharton ke baghair purana momentum istemal nahi hoga.
    Wapas: (momentum_up, momentum_down, text)."""
    if len(cs) < 2:
        return False, False, "None"
    need = max(2.5, (volatility or 0) * 0.8)

    def big(c, up):
        body = c["c"] - c["o"] if up else c["o"] - c["c"]
        rng = max(c["h"] - c["l"], 0.01)
        return body >= need and body / rng >= 0.55

    def aligned_rejection(c, up):
        body = abs(c["c"] - c["o"])
        rng = max(c["h"] - c["l"], 0.01)
        if up:
            wick = min(c["o"], c["c"]) - c["l"]
            return (c["c"] > c["o"] and wick >= max(1.2, body)
                    and c["c"] >= c["l"] + rng * 2 / 3)
        wick = c["h"] - max(c["o"], c["c"])
        return (c["c"] < c["o"] and wick >= max(1.2, body)
                and c["c"] <= c["h"] - rng * 2 / 3)

    def opposite_rejection(c, up):
        # Momentum ke khilaf lambi wick ke saath ulta close: rejection.
        body = abs(c["c"] - c["o"])
        rng = max(c["h"] - c["l"], 0.01)
        if up:
            wick = c["h"] - max(c["o"], c["c"])
            return (c["c"] < c["o"] and wick >= max(1.2, body)
                    and c["c"] <= c["h"] - rng * 2 / 3)
        wick = min(c["o"], c["c"]) - c["l"]
        return (c["c"] > c["o"] and wick >= max(1.2, body)
                and c["c"] >= c["l"] + rng * 2 / 3)

    def alive(a, b, following, up):
        if not following:
            return True
        if up:
            invalidation = max(a["o"], b["l"])
            midpoint = (a["o"] + b["c"]) / 2
            for c in following:
                if (strong_body(c, "SELL", volatility)
                        or opposite_rejection(c, True)
                        or c["c"] <= invalidation):
                    return False
            latest = following[-1]
            return bool(strong_body(latest, "BUY", volatility)
                        or aligned_rejection(latest, True)
                        or (latest["c"] > invalidation
                            and latest["c"] >= midpoint))
        invalidation = min(a["o"], b["h"])
        midpoint = (a["o"] + b["c"]) / 2
        for c in following:
            if (strong_body(c, "BUY", volatility)
                    or opposite_rejection(c, False)
                    or c["c"] >= invalidation):
                return False
        latest = following[-1]
        return bool(strong_body(latest, "SELL", volatility)
                    or aligned_rejection(latest, False)
                    or (latest["c"] < invalidation
                        and latest["c"] <= midpoint))

    window = cs[-4:]
    # Sab se naya pair pehle: purana momentum naye structure ko na dhake.
    for i in range(len(window) - 2, -1, -1):
        a, b = window[i], window[i + 1]
        following = window[i + 2:]
        if (big(a, True) and big(b, True)
                and (bos_up or choch_up or b["c"] > a["h"])
                and alive(a, b, following, True)):
            return True, False, "Bullish"
        if (big(a, False) and big(b, False)
                and (bos_dn or choch_dn or b["c"] < a["l"])
                and alive(a, b, following, False)):
            return False, True, "Bearish"
    return False, False, "None"


def hard_veto(direction, bull_htf_count, bear_htf_count,
              htf_strong_bull, htf_strong_bear,
              choch_up, bos_up, choch_dn, bos_dn, price,
              bear_fvg=None, bear_ob=None, supply_zone=None,
              bull_fvg=None, bull_ob=None, demand_zone=None,
              momentum_up=False, momentum_down=False,
              momentum_aligned_entry=False,
              eqh=None, eql=None, trend=None):
    """F.R.I.D.A.Y. HARD VETO (2026-12-22 fix).
    Countertrend signal score kitna bhi ho, nahi jayega:
    - HTF Strong Bearish (1H+4H EMA20 neeche) + bullish CHoCH/BOS nahi => BUY band.
    - HTF Strong Bullish (1H+4H EMA20 upar) + bearish CHoCH/BOS nahi => SELL band.
    - BUY ke samne 40 pips (4.0) ke andar Bearish FVG/OB/Supply ho to BUY band
      (TP1 se pehle mukhalif zone = chase). SELL ka mirror neeche Demand par.
    With-trend setup aur confirmed CHoCH reversal is veto se nahi rukte.
    MOMENTUM LAW (2026-12-23): momentum ke khilaf countertrend signal band.
    Momentum-aligned pullback/breakout entry par saamne wali zone TP1 hai,
    automatic veto nahi: blocker rok 40 se 25 pips ho jati hai, yani
    zone 25 pips se qareeb ho tab hi veto lagega. Non-momentum par 40 hi hai.
    BLOCKER GEOMETRY (2026-12-23 live fail): mukhalif OB/FVG zone entry
    price ko contain/overlap kare to distance 0 hai aur veto lagega, jab
    tak price zone ke far edge ke paar confirm close na de de (SELL ke liye
    bullish zone ke low ke neeche, BUY ke liye bearish zone ke high ke
    upar - tab zone peechy reh jata hai, blocker nahi). SELL entry ke
    neeche 40 pips (momentum-aligned 25) ke andar Demand/EQL aur BUY ke
    upar EQH/Supply bhi veto hai, chahe range-low demand_zone door ho.
    COUNTER-STRUCTURE: Bullish (HH+HL) structure me bina bearish
    CHoCH/BOS ke SELL band, Bearish (LH+LL) me bina bullish CHoCH/BOS ke
    BUY band - zone rejection akeli kaafi nahi.
    Wapas: veto ki wajah (str) ya None."""
    blocker_limit = 2.5 if momentum_aligned_entry else 4.0
    if direction == "SELL" and momentum_up:
        return ("VETO MOMENTUM: Bullish momentum chal raha hai (2 big-body "
                "candles + structure break), countertrend SELL band")
    if direction == "BUY" and momentum_down:
        return ("VETO MOMENTUM: Bearish momentum chal raha hai (2 big-body "
                "candles + structure break), countertrend BUY band")
    if direction == "SELL" and trend == "Bullish (HH + HL)" \
            and not (choch_dn or bos_dn):
        return ("VETO STRUCTURE: Structure Bullish (HH + HL) hai aur "
                "bearish CHoCH/BOS nahi mila - zone rejection akeli "
                "counter-structure SELL ke liye kaafi nahi")
    if direction == "BUY" and trend == "Bearish (LH + LL)" \
            and not (choch_up or bos_up):
        return ("VETO STRUCTURE: Structure Bearish (LH + LL) hai aur "
                "bullish CHoCH/BOS nahi mila - zone rejection akeli "
                "counter-structure BUY ke liye kaafi nahi")

    def zone_blocker(name, zone, for_buy):
        """Mukhalif zone ka blocker distance. Zone price ko contain kare
        to 0, saamne ho to qareebi edge tak distance, peechy (far edge ke
        paar close ho chuka) ho to None."""
        if not zone:
            return None
        lo, hi = zone
        if lo <= price <= hi:
            return (f"VETO HARD: {'BUY' if for_buy else 'SELL'} entry "
                    f"{price:.2f} mukhalif {name} {lo:.2f}-{hi:.2f} ke "
                    f"andar hai, zone ke paar confirmation close nahi "
                    f"aaya - trade nahi")
        if for_buy and lo > price and lo - price <= blocker_limit:
            return (f"VETO HARD: BUY ke samne {name} {lo:.2f} sirf "
                    f"{(lo - price) * 10:.0f} pips upar hai, TP1 se pehle "
                    f"mukhalif zone - chase nahi")
        if not for_buy and hi < price and price - hi <= blocker_limit:
            return (f"VETO HARD: SELL ke samne {name} {hi:.2f} sirf "
                    f"{(price - hi) * 10:.0f} pips neeche hai, TP1 se pehle "
                    f"mukhalif zone - chase nahi")
        return None
    if direction == "BUY":
        if (htf_strong_bear or (bear_htf_count >= 2 and bull_htf_count == 0)) \
                and not (choch_up or bos_up):
            return ("VETO HARD: HTF Strong Bearish hai aur bullish CHoCH/BOS "
                    "nahi mila - countertrend BUY band, score jo bhi ho")
        for name, zone in (("Bearish FVG", bear_fvg),
                           ("Bearish OB", bear_ob)):
            blocked = zone_blocker(name, zone, True)
            if blocked:
                return blocked
        for name, lvl in (("Supply", supply_zone), ("EQH", eqh)):
            if lvl and 0 <= lvl - price <= blocker_limit:
                return (f"VETO HARD: BUY ke samne {name} {lvl:.2f} sirf "
                        f"{(lvl - price) * 10:.0f} pips upar hai, TP1 se pehle "
                        f"mukhalif zone - chase nahi")
    if direction == "SELL":
        if (htf_strong_bull or (bull_htf_count >= 2 and bear_htf_count == 0)) \
                and not (choch_dn or bos_dn):
            return ("VETO HARD: HTF Strong Bullish hai aur bearish CHoCH/BOS "
                    "nahi mila - countertrend SELL band, score jo bhi ho")
        for name, zone in (("Bullish FVG", bull_fvg),
                           ("Bullish OB", bull_ob)):
            blocked = zone_blocker(name, zone, False)
            if blocked:
                return blocked
        for name, lvl in (("Demand", demand_zone), ("EQL", eql)):
            if lvl and 0 <= price - lvl <= blocker_limit:
                return (f"VETO HARD: SELL ke samne {name} {lvl:.2f} sirf "
                        f"{(price - lvl) * 10:.0f} pips neeche hai, TP1 se pehle "
                        f"mukhalif zone - chase nahi")
    return None


# ---------- F.R.I.D.A.Y. second version: confirmation law ----------
# Qanoon: shakal milna signal nahi. Signal sirf tab jab band candle
# trigger / neckline / zone ke paar STRONG BODY close de.
# Us se pehle FORMING (NO TRADE, trigger level bataya jayega).
# Price ulta invalidation ke paar close ho jaye to FAILED, wajah ke saath.

def strong_body(c, direction, volatility=0):
    body = c["c"] - c["o"]
    rng = max(c["h"] - c["l"], 0.01)
    need = max(1.2, volatility * 0.45)
    if direction == "BUY":
        return body >= need and body / rng >= 0.55
    return -body >= need and (-body) / rng >= 0.55


def ema_from_closes(closes, period=20):
    if not closes:
        return 0.0
    if len(closes) < period:
        return closes[-1]
    k = 2 / (period + 1)
    ema = sum(closes[:period]) / period
    for p in closes[period:]:
        ema = p * k + ema * (1 - k)
    return ema


def aggregate(cs, n):
    """15m candles se 1h (n=4) / 4h (n=16) banao. Aakhir se group karo
    taake aakhri band HTF candle hamesha mukammal ho. Is se Twelve Data
    ke 2 fetch bach jate hain, reading wahi rehti hai."""
    groups = []
    end = len(cs)
    while end - n >= 0:
        chunk = cs[end - n:end]
        groups.append({
            "o": chunk[0]["o"], "h": max(c["h"] for c in chunk),
            "l": min(c["l"] for c in chunk), "c": chunk[-1]["c"],
        })
        end -= n
    return list(reversed(groups))


def candle_pattern_read(cs, volatility=0):
    """Single + multi candle patterns, confirmation ke saath.
    Wapas: (naam, direction ya None, confirmed bool, trigger level)."""
    if len(cs) < 3:
        return "Single candle reading", None, False, None
    a, b, c = cs[-3], cs[-2], cs[-1]
    name, direction, trigger = None, None, None
    if b["c"] < b["o"] and c["c"] > c["o"] and c["c"] >= b["o"] and c["o"] <= b["c"]:
        name, direction, trigger = "Bullish Engulfing", "BUY", b["h"]
    elif b["c"] > b["o"] and c["c"] < c["o"] and c["c"] <= b["o"] and c["o"] >= b["c"]:
        name, direction, trigger = "Bearish Engulfing", "SELL", b["l"]
    elif a["c"] < a["o"] and abs(b["c"] - b["o"]) < abs(a["c"] - a["o"]) * 0.4 \
            and c["c"] > c["o"] and c["c"] > (a["o"] + a["c"]) / 2:
        name, direction, trigger = "Morning Star", "BUY", max(a["h"], b["h"])
    elif a["c"] > a["o"] and abs(b["c"] - b["o"]) < abs(a["c"] - a["o"]) * 0.4 \
            and c["c"] < c["o"] and c["c"] < (a["o"] + a["c"]) / 2:
        name, direction, trigger = "Evening Star", "SELL", min(a["l"], b["l"])
    elif all(x["c"] > x["o"] for x in (a, b, c)) and c["c"] > b["c"] > a["c"]:
        name, direction, trigger = "Three White Soldiers", "BUY", b["h"]
    elif all(x["c"] < x["o"] for x in (a, b, c)) and c["c"] < b["c"] < a["c"]:
        name, direction, trigger = "Three Black Crows", "SELL", b["l"]
    elif b["c"] < b["o"] and c["c"] > c["o"] and c["c"] > (b["o"] + b["c"]) / 2 and c["o"] < b["l"]:
        name, direction, trigger = "Piercing Line", "BUY", b["h"]
    elif b["c"] > b["o"] and c["c"] < c["o"] and c["c"] < (b["o"] + b["c"]) / 2 and c["o"] > b["h"]:
        name, direction, trigger = "Dark Cloud Cover", "SELL", b["l"]
    else:
        single = detect_candle_pattern(c)
        if "Hammer" in single:
            name, direction, trigger = single, "BUY", b["h"]
        elif "Shooting Star" in single:
            name, direction, trigger = single, "SELL", b["l"]
        elif "Strong Bullish" in single:
            name, direction, trigger = single, "BUY", b["h"]
        elif "Strong Bearish" in single:
            name, direction, trigger = single, "SELL", b["l"]
        else:
            return single, None, False, None
    confirmed = False
    if direction == "BUY":
        confirmed = c["c"] > trigger and strong_body(c, "BUY", volatility)
    elif direction == "SELL":
        confirmed = c["c"] < trigger and strong_body(c, "SELL", volatility)
    return name, direction, confirmed, trigger


def chart_pattern_read(cs, swing_highs, swing_lows, volatility=0):
    """Swing-based chart patterns neckline confirmation ke saath.
    Har pattern: naam, direction, status confirmed/forming/failed,
    neckline, exact wajah. Shakal akeli signal nahi deti."""
    out = []
    last = cs[-1]
    closes_after = lambda i: [c["c"] for c in cs[i + 1:]]

    # Double Bottom (pichli swing jodiyan, taake failed pattern bhi pakra jaye)
    for a_idx in range(max(0, len(swing_lows) - 4), len(swing_lows) - 1):
        (i1, l1), (i2, l2) = swing_lows[a_idx], swing_lows[a_idx + 1]
        if abs(l1 - l2) <= 1.2 and i2 - i1 >= 3:
            neck = max(c["h"] for c in cs[i1:i2 + 1])
            base = min(l1, l2)
            after = closes_after(i2)
            if any(x < base - 0.3 for x in after):
                out.append(("Double Bottom", "BUY", "failed", neck,
                            f"neckline {neck:.2f} break nahi hua, price base "
                            f"{base:.2f} ke neeche close ho gayi - pattern fail"))
            elif last["c"] > neck and strong_body(last, "BUY", volatility):
                out.append(("Double Bottom", "BUY", "confirmed", neck,
                            f"neckline {neck:.2f} ke upar strong body close "
                            f"{last['c']:.2f} - confirmation mil gayi"))
            elif after and max(after) > neck:
                out.append(("Double Bottom", "BUY", "confirmed", neck,
                            f"neckline {neck:.2f} pehle hi break ho chuka hai"))
            else:
                out.append(("Double Bottom", "BUY", "forming", neck,
                            f"shakal bani hai lekin neckline {neck:.2f} ke upar "
                            f"strong close nahi aaya, abi confirm nahi"))
            break
    # Double Top
    for a_idx in range(max(0, len(swing_highs) - 4), len(swing_highs) - 1):
        (i1, h1), (i2, h2) = swing_highs[a_idx], swing_highs[a_idx + 1]
        if abs(h1 - h2) <= 1.2 and i2 - i1 >= 3:
            neck = min(c["l"] for c in cs[i1:i2 + 1])
            top = max(h1, h2)
            after = closes_after(i2)
            if any(x > top + 0.3 for x in after):
                out.append(("Double Top", "SELL", "failed", neck,
                            f"neckline {neck:.2f} break nahi hua, price top "
                            f"{top:.2f} ke upar close ho gayi - pattern fail"))
            elif last["c"] < neck and strong_body(last, "SELL", volatility):
                out.append(("Double Top", "SELL", "confirmed", neck,
                            f"neckline {neck:.2f} ke neeche strong body close "
                            f"{last['c']:.2f} - confirmation mil gayi"))
            elif after and min(after) < neck:
                out.append(("Double Top", "SELL", "confirmed", neck,
                            f"neckline {neck:.2f} pehle hi break ho chuka hai"))
            else:
                out.append(("Double Top", "SELL", "forming", neck,
                            f"shakal bani hai lekin neckline {neck:.2f} ke neeche "
                            f"strong close nahi aaya, abi confirm nahi"))
            break
    # Head and Shoulders / Inverse
    if len(swing_highs) >= 3:
        (ia, ha), (ib, hb), (ic, hc) = swing_highs[-3], swing_highs[-2], swing_highs[-1]
        if hb > ha + 1.0 and hb > hc + 1.0 and abs(ha - hc) <= 3.0:
            neck = min(min(c["l"] for c in cs[ia:ib + 1]),
                       min(c["l"] for c in cs[ib:ic + 1]))
            after = closes_after(ic)
            if any(x > hc + 0.3 for x in after):
                out.append(("Head and Shoulders", "SELL", "failed", neck,
                            f"right shoulder {hc:.2f} ke upar close - pattern fail"))
            elif last["c"] < neck and strong_body(last, "SELL", volatility):
                out.append(("Head and Shoulders", "SELL", "confirmed", neck,
                            f"neckline {neck:.2f} ke neeche strong body close - confirm"))
            else:
                out.append(("Head and Shoulders", "SELL", "forming", neck,
                            f"neckline {neck:.2f} ke neeche strong close ka wait hai"))
    if len(swing_lows) >= 3:
        (ia, la), (ib, lb), (ic, lc) = swing_lows[-3], swing_lows[-2], swing_lows[-1]
        if lb < la - 1.0 and lb < lc - 1.0 and abs(la - lc) <= 3.0:
            neck = max(max(c["h"] for c in cs[ia:ib + 1]),
                       max(c["h"] for c in cs[ib:ic + 1]))
            after = closes_after(ic)
            if any(x < lc - 0.3 for x in after):
                out.append(("Inverse Head and Shoulders", "BUY", "failed", neck,
                            f"right shoulder {lc:.2f} ke neeche close - pattern fail"))
            elif last["c"] > neck and strong_body(last, "BUY", volatility):
                out.append(("Inverse Head and Shoulders", "BUY", "confirmed", neck,
                            f"neckline {neck:.2f} ke upar strong body close - confirm"))
            else:
                out.append(("Inverse Head and Shoulders", "BUY", "forming", neck,
                            f"neckline {neck:.2f} ke upar strong close ka wait hai"))
    # Ascending / Descending Triangle (aakhri swings)
    if len(swing_highs) >= 2 and len(swing_lows) >= 2:
        hh = [p for _, p in swing_highs[-2:]]
        ll = [p for _, p in swing_lows[-2:]]
        if abs(hh[0] - hh[1]) <= 1.0 and ll[1] > ll[0] + 1.0:
            neck = max(hh)
            status = "confirmed" if last["c"] > neck and strong_body(last, "BUY", volatility) else "forming"
            out.append(("Ascending Triangle", "BUY", status, neck,
                        f"resistance {neck:.2f} ke upar strong close "
                        f"{'mil gaya - confirm' if status == 'confirmed' else 'ka wait hai'}"))
        if abs(ll[0] - ll[1]) <= 1.0 and hh[1] < hh[0] - 1.0:
            neck = min(ll)
            status = "confirmed" if last["c"] < neck and strong_body(last, "SELL", volatility) else "forming"
            out.append(("Descending Triangle", "SELL", status, neck,
                        f"support {neck:.2f} ke neeche strong close "
                        f"{'mil gaya - confirm' if status == 'confirmed' else 'ka wait hai'}"))
    return out


def expected_move(direction, cl, tp1, up_trig, dn_trig):
    """Approx move hamesha faisle se milta julta hoga, khilaf kabhi nahi."""
    if direction == "BUY" and tp1:
        return f"BUY confirm hai, pehla hadaf TP1 {tp1:.2f} ({(tp1 - cl) * 10:.0f} pips upar)"
    if direction == "SELL" and tp1:
        return f"SELL confirm hai, pehla hadaf TP1 {tp1:.2f} ({(cl - tp1) * 10:.0f} pips neeche)"
    if up_trig is None or dn_trig is None:
        return "Strong body close jis taraf aayega move usi taraf confirm hoga"
    return (f"Range hai {dn_trig:.2f} se {up_trig:.2f} tak, strong body close "
            f"jis taraf aayega move usi taraf confirm hoga")


def evaluate_setup(cs, bull_htf_count, bear_htf_count,
                   htf_strong_bull, htf_strong_bear,
                   news_ok=True, killzone=False,
                   eur_bull=False, eur_bear=False,
                   latest_price=None, closed_candle_age_minutes=None):
    """F.R.I.D.A.Y. ki tarah poora faisla. Signal sirf confirmed trigger par."""
    closed, prev = cs[-1], cs[-2]
    o, h, l, cl = closed["o"], closed["h"], closed["l"], closed["c"]
    volatility = atr(cs)
    recent = cs[-21:-1]
    supply_zone = max(c["h"] for c in recent)
    demand_zone = min(c["l"] for c in recent)
    equilibrium = (supply_zone + demand_zone) / 2
    in_discount, in_premium = cl < equilibrium, cl > equilibrium

    swing_highs, swing_lows = find_swings(cs)
    trend, bos_up, bos_dn, choch_up, choch_dn = structure_read(cs, swing_highs, swing_lows)
    bull_ob, bear_ob = find_order_blocks(cs)
    bull_fvg, bear_fvg = find_fvgs(cs)
    eqh, eql = equal_levels(swing_highs, swing_lows)
    try:
        patterns = chart_pattern_read(cs, swing_highs, swing_lows, volatility)
    except Exception as e:
        print("Chart pattern read fail (skip):", e)
        patterns = []
    try:
        cp_name, cp_dir, cp_confirmed, cp_trigger = candle_pattern_read(cs, volatility)
    except Exception as e:
        print("Candle pattern read fail (skip):", e)
        cp_name, cp_dir, cp_confirmed, cp_trigger = "Candle reading", None, False, None
    pat_conf_buy = any(p[1] == "BUY" and p[2] == "confirmed" for p in patterns)
    pat_conf_sell = any(p[1] == "SELL" and p[2] == "confirmed" for p in patterns)

    strong_up = strong_body(closed, "BUY", volatility)
    strong_dn = strong_body(closed, "SELL", volatility)
    momentum_up, momentum_down, momentum_text = detect_momentum(
        cs, volatility, bos_up, choch_up, bos_dn, choch_dn)

    # Liquidity sweep + rejection, phir break lazmi
    sweep_low = l < demand_zone and cl > demand_zone + 1.0 and cl > o
    sweep_low_break = sweep_low and cl > prev["h"] and strong_up
    sweep_high = h > supply_zone and cl < supply_zone - 1.0 and cl < o
    sweep_high_break = sweep_high and cl < prev["l"] and strong_dn

    ob_bull_rej = zone_rejection(cs, bull_ob, True) and strong_up
    ob_bear_rej = zone_rejection(cs, bear_ob, False) and strong_dn
    fvg_bull_rej = zone_rejection(cs, bull_fvg, True) and strong_up
    fvg_bear_rej = zone_rejection(cs, bear_fvg, False) and strong_dn
    demand_rej = (l <= demand_zone + 2.5 and cl > demand_zone + 1.5
                  and cl > prev["h"] and strong_up)
    supply_rej = (h >= supply_zone - 2.5 and cl < supply_zone - 1.5
                  and cl < prev["l"] and strong_dn)
    breakout_up = cl > supply_zone and strong_up
    breakout_dn = cl < demand_zone and strong_dn

    buy_reasons, sell_reasons = [], []
    if sweep_low_break:
        buy_reasons.append("Weak Low liquidity sweep rejection + upar break confirm")
    if ob_bull_rej:
        buy_reasons.append("Bullish Order Block rejection, strong body close confirm")
    if fvg_bull_rej:
        buy_reasons.append("Bullish FVG rejection, strong body close confirm")
    if choch_up and strong_up:
        buy_reasons.append("Bullish CHoCH, strong body close confirm")
    if bos_up and strong_up:
        buy_reasons.append("Bullish BOS, strong body close confirm")
    if breakout_up and not bos_up:
        buy_reasons.append("Supply breakout, strong body close confirm")
    if demand_rej:
        buy_reasons.append("Demand rejection, pichli candle ke high ke upar strong close")
    if pat_conf_buy:
        buy_reasons.append("Chart pattern neckline break confirm")
    if cp_confirmed and cp_dir == "BUY":
        buy_reasons.append(f"{cp_name} confirmation close ke saath")

    if sweep_high_break:
        sell_reasons.append("Strong High liquidity sweep rejection + neeche break confirm")
    if ob_bear_rej:
        sell_reasons.append("Bearish Order Block rejection, strong body close confirm")
    if fvg_bear_rej:
        sell_reasons.append("Bearish FVG rejection, strong body close confirm")
    if choch_dn and strong_dn:
        sell_reasons.append("Bearish CHoCH, strong body close confirm")
    if bos_dn and strong_dn:
        sell_reasons.append("Bearish BOS, strong body close confirm")
    if breakout_dn and not bos_dn:
        sell_reasons.append("Demand breakdown, strong body close confirm")
    if supply_rej:
        sell_reasons.append("Supply rejection, pichli candle ke low ke neeche strong close")
    if pat_conf_sell:
        sell_reasons.append("Chart pattern neckline break confirm")
    if cp_confirmed and cp_dir == "SELL":
        sell_reasons.append(f"{cp_name} confirmation close ke saath")

    # Momentum-aligned entry: pullback rejection (OB/FVG/Demand/Supply/sweep)
    # ya breakout/BOS/CHoCH. Sirf tab saamne wali zone TP1 banti hai, veto nahi.
    buy_pullback = sweep_low_break or ob_bull_rej or fvg_bull_rej or demand_rej
    sell_pullback = sweep_high_break or ob_bear_rej or fvg_bear_rej or supply_rej
    buy_breakout = breakout_up or ((bos_up or choch_up) and strong_up)
    sell_breakout = breakout_dn or ((bos_dn or choch_dn) and strong_dn)
    momentum_aligned_buy = momentum_up and (buy_pullback or buy_breakout)
    momentum_aligned_sell = momentum_down and (sell_pullback or sell_breakout)

    def score_for(direction, reasons):
        zone = 3 if reasons else 0
        # HTF honesty: full marks sirf jab alignment saaf ek taraf ho.
        # Split/opposing counts par component ghatega (2-1=1, 1-1=0),
        # taake split HTF par 10/10 kabhi na bane.
        aligned = bull_htf_count if direction == "BUY" else bear_htf_count
        opposing = bear_htf_count if direction == "BUY" else bull_htf_count
        htf = max(0, min(aligned - opposing, 2))
        conf = 2 if (strong_up if direction == "BUY" else strong_dn) and reasons else 0
        confluence = 0
        if direction == "BUY" and in_discount:
            confluence += 1
        if direction == "SELL" and in_premium:
            confluence += 1
        if killzone:
            confluence += 1
        if direction == "BUY" and eur_bull:
            confluence += 1
        if direction == "SELL" and eur_bear:
            confluence += 1
        if direction == "BUY" and (sweep_low_break or ob_bull_rej or fvg_bull_rej):
            confluence += 1
        if direction == "SELL" and (sweep_high_break or ob_bear_rej or fvg_bear_rej):
            confluence += 1
        confluence = min(confluence, 2)
        news = 1 if news_ok else 0
        total = min(zone + htf + conf + confluence + news, 10)
        if not reasons:
            total = min(total, 6)
        return total, {"zone": zone, "htf": htf, "confirmation": conf,
                       "confluence": confluence, "news": news}

    buy_score, buy_bd = score_for("BUY", buy_reasons)
    sell_score, sell_bd = score_for("SELL", sell_reasons)
    if buy_reasons and buy_score >= sell_score:
        direction, score, breakdown, reasons = "BUY", buy_score, buy_bd, buy_reasons
    elif sell_reasons:
        direction, score, breakdown, reasons = "SELL", sell_score, sell_bd, sell_reasons
    else:
        direction = "NO TRADE"
        score, breakdown = max(buy_score, sell_score), (buy_bd if buy_score >= sell_score else sell_bd)
        reasons = []

    # Raw score = breakdown ka asal jod. Veto final score 6 par cap kare
    # to report dono saaf dikhayegi, 10 vs 6 wali uljhan nahi hogi.
    raw_score = sum(breakdown.values())
    momentum_aligned_entry = bool(
        (direction == "BUY" and momentum_aligned_buy)
        or (direction == "SELL" and momentum_aligned_sell))
    reason = "; ".join(reasons[:2]) if reasons else "Confirmed trigger nahi mila"
    forming = [p for p in patterns if p[2] == "forming"]
    failed = [p for p in patterns if p[2] == "failed"]
    if direction == "NO TRADE" and forming:
        p = forming[0]
        reason = f"{p[0]} forming hai - {p[4]}. Trigger {p[3]:.2f} ke paar strong body close aaye tab hi {p[1]} bane ga"
    elif direction == "NO TRADE" and failed:
        p = failed[0]
        reason = f"{p[0]} fail ho gaya - {p[4]}. Is par trade nahi"
    elif direction == "NO TRADE" and cp_dir and not cp_confirmed and cp_trigger:
        side = "upar" if cp_dir == "BUY" else "neeche"
        reason = (f"{cp_name} shakal bani lekin trigger {cp_trigger:.2f} ke {side} "
                  f"strong body close nahi aaya - forming, confirm nahi")

    if direction != "NO TRADE" and (score < 7 or not news_ok):
        reason = (f"Setup {direction} ka bana lekin score {score}/10 hai"
                  + ("" if news_ok else " aur high-impact news window CLOSED hai")
                  + " - signal roka gaya")
        direction = "NO TRADE"

    veto = hard_veto(direction, bull_htf_count, bear_htf_count,
                     htf_strong_bull, htf_strong_bear,
                     choch_up, bos_up, choch_dn, bos_dn, cl,
                     bear_fvg=bear_fvg, bear_ob=bear_ob, supply_zone=supply_zone,
                     bull_fvg=bull_fvg, bull_ob=bull_ob, demand_zone=demand_zone,
                     momentum_up=momentum_up, momentum_down=momentum_down,
                     momentum_aligned_entry=momentum_aligned_entry,
                     eqh=eqh, eql=eql, trend=trend)
    if veto:
        direction, score, reason = "NO TRADE", min(score, 6), veto
    if direction == "BUY" and in_premium and not momentum_aligned_entry and not (choch_up or bos_up or sweep_low_break or breakout_up):
        direction, score = "NO TRADE", min(score, 6)
        reason = "VETO: Premium me BUY bina structure break ke nahi"
    if direction == "SELL" and in_discount and not momentum_aligned_entry and not (choch_dn or bos_dn or sweep_high_break or breakout_dn):
        direction, score = "NO TRADE", min(score, 6)
        reason = "VETO: Discount me SELL bina structure break ke nahi"
    if direction != "NO TRADE" and volatility < 0.7:
        direction, score = "NO TRADE", min(score, 6)
        reason = f"VETO: Volatility bohat kam hai (ATR {volatility:.2f}), range me signal nahi"
    if direction != "NO TRADE" and volatility > 7.0:
        direction, score = "NO TRADE", min(score, 6)
        reason = f"VETO: Volatility bohat zyada hai (ATR {volatility:.2f}), SL hadd se bahar jayega"

    # Stale-entry guard sab se aakhir me: setup kitna bhi saaf ho, latest
    # price entry se 20+ pips door ja chuka ho to small signal nahi jayega.
    stale = stale_entry_reason(direction, cl, latest_price,
                               closed_candle_age_minutes)
    if stale and direction in ("BUY", "SELL"):
        direction, score, reason = "NO TRADE", min(score, 6), stale

    entry = sl = tp1 = tp2 = None
    if direction in ("BUY", "SELL"):
        entry = cl
        if direction == "BUY":
            struct_sl = l - 1.0
            if bull_ob:
                struct_sl = min(struct_sl, bull_ob[0] - 0.5)
            dist = min(max(entry - struct_sl, 5.0), 9.0)
            sl = round(entry - dist, 2)
            risk = entry - sl
            tp1 = entry + max(risk * 1.2, 6.0)
            blockers = [supply_zone] + ([bear_ob[0]] if bear_ob else []) \
                + ([bear_fvg[0]] if bear_fvg else []) + ([eqh] if eqh else [])
            min_space = 2.5 if momentum_aligned_entry else 4.0
            ahead = [b for b in blockers if b and b - entry >= min_space]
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
            blockers = [demand_zone] + ([bull_ob[1]] if bull_ob else []) \
                + ([bull_fvg[1]] if bull_fvg else []) + ([eql] if eql else [])
            min_space = 2.5 if momentum_aligned_entry else 4.0
            ahead = [b for b in blockers if b and entry - b >= min_space]
            if ahead:
                tp1 = max(tp1, max(ahead) + 0.3)
            tp1 = round(tp1, 2)
            tp2 = round(entry - max(risk * 2.0, (entry - tp1) + risk), 2)
        # Chase guard: TP1 tak 40 pips se kam jagah ho to entry nahi.
        # Momentum-aligned entry par hadd 25 pips hai (zone TP1 hai, veto nahi),
        # us se kam jagah par phir bhi chase veto lagega.
        min_space = 2.5 if momentum_aligned_entry else 4.0
        if abs(tp1 - entry) < min_space:
            reason = (f"VETO CHASE: TP1 {tp1:.2f} tak sirf "
                      f"{abs(tp1 - entry) * 10:.0f} pips jagah hai, mukhalif zone "
                      f"samne hai - late entry nahi")
            direction, score = "NO TRADE", min(score, 6)
            entry = sl = tp1 = tp2 = None

    return {
        "direction": direction, "score": score, "raw_score": raw_score,
        "breakdown": breakdown,
        "momentum_up": momentum_up, "momentum_down": momentum_down,
        "momentum": momentum_text,
        "momentum_aligned_entry": momentum_aligned_entry,
        "reason": reason, "entry": entry, "sl": sl, "tp1": tp1, "tp2": tp2,
        "trend": trend, "bos_up": bos_up, "bos_dn": bos_dn,
        "choch_up": choch_up, "choch_dn": choch_dn,
        "bull_ob": bull_ob, "bear_ob": bear_ob,
        "bull_fvg": bull_fvg, "bear_fvg": bear_fvg,
        "eqh": eqh, "eql": eql, "supply": supply_zone, "demand": demand_zone,
        "equilibrium": equilibrium, "in_discount": in_discount,
        "in_premium": in_premium, "patterns": patterns,
        "candle_pattern": cp_name, "volatility": volatility,
        "latest_price": latest_price, "stale_reason": stale,
        "swing_highs": swing_highs, "swing_lows": swing_lows,
    }


def analyze():
    now_muscat = datetime.now(MUSCAT_TZ)
    time_str = format_12h(now_muscat)
    if now_muscat.weekday() >= 5 or not (8 <= now_muscat.hour < 22):
        print(f"[{time_str}] Market window band hai, skip")
        return

    news_ok, news_status = check_usd_news(now_muscat)

    # Data bachat: pehle 5 fetch/run thy (15m,1h,4h,1D,EUR). Ab 3 fetch/run:
    # 15m ki 800 candles se 1h aur 4h khud bante hain, 1D aur EUR alag.
    c15 = get_candles("XAU/USD", "15min", 800)
    c1d = get_candles("XAU/USD", "1day", 60)
    eur15 = get_candles("EUR/USD", "15min", 30)
    if len(c15) < 120:
        print("Candle data incomplete")
        return

    cs = parse_candles(c15)
    closed = cs[-1]
    o, h, l, cl = closed["o"], closed["h"], closed["l"], closed["c"]
    # Latest price = forming candle (raw[0]) ka close, stale-entry guard
    # ke liye. Band candle raw[1] hai, us ke timestamp se age nikalo.
    latest_price = None
    closed_age_minutes = None
    try:
        latest_price = float(c15[0]["close"])
    except Exception as e:
        print("Latest price parse fail (stale guard price skip):", e)
    try:
        closed_start = datetime.fromisoformat(str(c15[1]["datetime"]))
        if closed_start.tzinfo is None:
            closed_start = closed_start.replace(tzinfo=MUSCAT_TZ)
        closed_age_minutes = (now_muscat - closed_start).total_seconds() / 60.0
    except Exception as e:
        print("Closed candle timestamp parse fail (age skip):", e)
    session_text, killzone = session_read(now_muscat)

    # HTF: 1h/4h derived, 1D fetched. EMA20 + aakhri band candle.
    def htf_read(candles):
        if len(candles) < 22:
            return False, False
        ema = ema_from_closes([c["c"] for c in candles], 20)
        return candles[-1]["c"] > ema, candles[-1]["c"] < ema

    h1_bull, h1_bear = htf_read(aggregate(cs, 4))
    h4_bull, h4_bear = htf_read(aggregate(cs, 16))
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
    htf_strong_bull = bool(h1_bull and h4_bull)
    htf_strong_bear = bool(h1_bear and h4_bear)
    # htf_text neechy alignment counts ke saath ek hi jagah banta hai
    # (htf_wording), taake Bias aur Alignment kabhi takrayen nahi.

    eur_bull = eur_bear = False
    eur_text = "Data nahi mila (neutral)"
    if len(eur15) > 22:
        eur_ema = calc_ema(eur15, 20)
        eur_close = float(eur15[1]["close"])
        eur_bull, eur_bear = eur_close > eur_ema, eur_close < eur_ema
        eur_text = "EUR/USD upar (dollar kamzor)" if eur_bull else "EUR/USD neeche (dollar mazboot)"

    r = evaluate_setup(cs, bull_htf_count, bear_htf_count,
                       htf_strong_bull, htf_strong_bear,
                       news_ok=news_ok, killzone=killzone,
                       eur_bull=eur_bull, eur_bear=eur_bear,
                       latest_price=latest_price,
                       closed_candle_age_minutes=closed_age_minutes)
    direction, score, reason = r["direction"], r["score"], r["reason"]
    entry, sl, tp1, tp2 = r["entry"], r["sl"], r["tp1"], r["tp2"]
    supply_zone, demand_zone = r["supply"], r["demand"]

    state = load_state()
    if direction in ("BUY", "SELL") and duplicate_block(
            state, direction, latest_price if latest_price else cl, now_muscat):
        reason = f"Duplicate roka gaya: pehle wala {direction} signal abhi khula hai (TP1/SL nahi hua)"
        direction = "NO TRADE"
        score = min(score, 6)  # raw breakdown report me alag dikhega
        entry = sl = tp1 = tp2 = None

    if direction in ("BUY", "SELL"):
        small_sig = (
            f"⚠️ GOLD {direction} SIGNAL ⚠️\n"
            f"Time: {time_str} (GMT+4) | Price: {cl:.2f}\n"
            f"Entry: {entry:.2f} | SL: {sl:.2f} | TP1: {tp1:.2f} | TP2: {tp2:.2f} | 0.01 Lot"
        )
        send_whatsapp(small_sig)
        # Signal ja chuka hai: chart/state/journal fail hon to print karo,
        # poora run fail mat karo.
        try:
            chart = make_chart(cs, supply_zone, demand_zone, r["bull_ob"], r["bear_ob"],
                               r["bull_fvg"], r["bear_fvg"],
                               f"XAUUSD 15m | {direction} | {cl:.2f} | {time_str} Muscat")
            if chart:
                send_chart(chart, f"GOLD {direction} chart — Entry {entry:.2f} | SL {sl:.2f} | TP1 {tp1:.2f} | TP2 {tp2:.2f}")
        except Exception as e:
            print("Chart step fail (non-fatal):", e)
        try:
            state["last_signal"] = {
                "direction": direction, "entry": entry, "sl": sl,
                "tp1": tp1, "tp2": tp2, "time": now_muscat.isoformat(),
            }
            save_state(state)
            journal_signal([now_muscat.strftime("%Y-%m-%d %H:%M"), direction,
                            entry, sl, tp1, tp2, score, reason])
        except Exception as e:
            print("State/journal step fail (non-fatal):", e)

    # HTF alignment x/4: 15m structure + 1H + 4H + 1D
    m15_bull = r["trend"].startswith("Bullish")
    m15_bear = r["trend"].startswith("Bearish")
    align_bull = int(m15_bull) + bull_htf_count
    align_bear = int(m15_bear) + bear_htf_count
    htf_text, align_text = htf_wording(align_bull, align_bear,
                                       htf_strong_bull, htf_strong_bear)

    bos_text = ("Bullish BOS" if r["bos_up"] else "Bearish BOS" if r["bos_dn"] else
                "Bullish CHoCH" if r["choch_up"] else "Bearish CHoCH" if r["choch_dn"] else
                "BOS/CHoCH nahi mila")
    pd_text = "Discount (sasta hissa)" if r["in_discount"] else "Premium (mehnga hissa)"
    smc_lines = f"🏗️ Structure: {r['trend']} | {bos_text}\n"
    if r["bull_ob"] or r["bear_ob"]:
        parts = []
        if r["bull_ob"]:
            parts.append(f"Bullish OB {r['bull_ob'][0]:.2f}-{r['bull_ob'][1]:.2f}")
        if r["bear_ob"]:
            parts.append(f"Bearish OB {r['bear_ob'][0]:.2f}-{r['bear_ob'][1]:.2f}")
        smc_lines += "🧱 Order Block: " + " | ".join(parts) + "\n"
    if r["bull_fvg"] or r["bear_fvg"]:
        parts = []
        if r["bull_fvg"]:
            parts.append(f"Bullish FVG {r['bull_fvg'][0]:.2f}-{r['bull_fvg'][1]:.2f}")
        if r["bear_fvg"]:
            parts.append(f"Bearish FVG {r['bear_fvg'][0]:.2f}-{r['bear_fvg'][1]:.2f}")
        smc_lines += "🕳️ FVG: " + " | ".join(parts) + "\n"
    if r["eqh"] or r["eql"]:
        parts = []
        if r["eqh"]:
            parts.append(f"EQH {r['eqh']:.2f}")
        if r["eql"]:
            parts.append(f"EQL {r['eql']:.2f}")
        smc_lines += "💧 Liquidity: " + " | ".join(parts) + "\n"
    for name, pdir, status, neck, why in r["patterns"][:3]:
        badge = {"confirmed": "✓ CONFIRMED", "forming": "⏳ FORMING", "failed": "✕ FAILED"}.get(status, status)
        smc_lines += f"📐 {name} {badge}: {why}\n"
    smc_lines += f"⚖️ Zone: {pd_text} (Eq {r['equilibrium']:.2f}) | 🕐 {session_text} | ATR {r['volatility']:.2f}\n"
    smc_lines += f"🚀 Momentum: {r.get('momentum', 'None')}\n"
    smc_lines += f"💵 Dollar Filter: {eur_text}\n"
    bd = r["breakdown"]
    raw_score = r.get("raw_score", sum(bd.values()))
    score_text = (f"Zone {bd['zone']}/3 + HTF {bd['htf']}/2 + Confirmation "
                  f"{bd['confirmation']}/2 + Confluence {bd['confluence']}/2 + News {bd['news']}/1"
                  f" = Raw {raw_score}/10")
    if raw_score != score:
        score_text += f" (Veto ke baad final score {score}/10)"

    up_trig = round(supply_zone, 2)
    dn_trig = round(demand_zone, 2)
    report = (
        f"🤖 *F.R.I.D.A.Y. 15M GOLD SNIPER*\n"
        f"⏰ Time: {time_str} (Muscat) | Price: {(latest_price if latest_price else cl):.2f}\n"
        f"📊 Decision: *{direction}* (Score: {score}/10)\n"
        f"🧮 Score breakdown: {score_text}\n"
        f"🕯️ Closed 15m Candle: {detect_candle_pattern(closed)} | {r['candle_pattern']} "
        f"(O:{o:.2f} H:{h:.2f} L:{l:.2f} C:{cl:.2f})\n"
        f"📈 HTF Bias: {htf_text} | Alignment {align_text} (15m/1H/4H/1D)\n"
        f"{smc_lines}"
        f"🧭 Reason: {reason}\n"
        f"🔮 *Expected Move:* {expected_move(direction, cl, tp1, up_trig, dn_trig)}\n"
        f"📰 USD News: {news_status}\n\n"
        f"🎯 *CONDITIONAL RANGE SETUPS (0.01 Lot):*\n"
        f"🔼 Upar strong body Close > *{up_trig}* (BUY): Entry {up_trig} | SL {round(up_trig - 6.0, 2)} | TP1 {round(up_trig + 7.5, 2)} | TP2 {round(up_trig + 14.0, 2)}\n"
        f"🔽 Neechy strong body Close < *{dn_trig}* (SELL): Entry {dn_trig} | SL {round(dn_trig + 6.0, 2)} | TP1 {round(dn_trig - 7.5, 2)} | TP2 {round(dn_trig - 14.0, 2)}\n\n"
        f"🛡️ *Note:* 0.01 Lot only. TP1 hit hotay hi SL ko Break-Even par shift karein.\n"
        f"ℹ️ Shakal milna signal nahi - signal sirf strong body close confirmation par hai."
    )
    send_whatsapp(report)


if __name__ == "__main__":
    analyze()
