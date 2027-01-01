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


def format_12h(dt):
    h = dt.hour % 12 or 12
    return f"{h}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"


def get_candles(symbol, interval, outputsize=120):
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
    out = []
    for x in reversed(raw[1:]):
        try:
            out.append({
                "o": float(x["open"]),
                "h": float(x["high"]),
                "l": float(x["low"]),
                "c": float(x["close"]),
                "t": x.get("datetime"),
            })
        except Exception:
            pass
    return out


def calc_ema(closes, period=20):
    if not closes:
        return 0.0
    if len(closes) < period:
        return closes[-1]
    k = 2 / (period + 1)
    ema = sum(closes[:period]) / period
    for p in closes[period:]:
        ema = (p * k) + (ema * (1 - k))
    return ema


def calc_atr(cs, period=14):
    if len(cs) < period + 1:
        return 2.5
    vals = [
        max(cs[i]["h"] - cs[i]["l"], abs(cs[i]["h"] - cs[i - 1]["c"]), abs(cs[i]["l"] - cs[i - 1]["c"]))
        for i in range(-period, 0)
    ]
    return max(sum(vals) / len(vals), 0.5)


def aggregate(cs, n):
    groups = []
    end = len(cs)
    while end - n >= 0:
        chunk = cs[end - n:end]
        groups.append({
            "o": chunk[0]["o"],
            "h": max(c["h"] for c in chunk),
            "l": min(c["l"] for c in chunk),
            "c": chunk[-1]["c"],
        })
        end -= n
    return list(reversed(groups))


def check_usd_news(now_muscat):
    try:
        r = requests.get("https://nfs.faireconomy.media/ff_calendar_thisweek.json", timeout=15).json()
        for ev in r:
            if ev.get("country") == "USD" and ev.get("impact") == "High":
                ev_dt = datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(MUSCAT_TZ)
                if abs((now_muscat - ev_dt).total_seconds()) / 60.0 <= 30:
                    return False, f"CLOSED ({ev.get('title')} at {format_12h(ev_dt)})"
        return True, "OPEN (No High-Impact USD News within 30m)"
    except Exception:
        # Fail-closed (2027-01-01): feed verify na ho to signal band,
        # pehle fail-open tha — feed fail par bhi signal ja sakta tha.
        return False, "UNVERIFIED (News Feed Fail — fail-closed, signal band)"


def find_swings(cs, n=2):
    highs, lows = [], []
    for i in range(n, len(cs) - n):
        win = [j for j in range(i - n, i + n + 1) if j != i]
        if all(cs[i]["h"] >= cs[j]["h"] for j in win) and any(cs[i]["h"] > cs[j]["h"] for j in win):
            highs.append((i, cs[i]["h"]))
        if all(cs[i]["l"] <= cs[j]["l"] for j in win) and any(cs[i]["l"] < cs[j]["l"] for j in win):
            lows.append((i, cs[i]["l"]))
    return highs, lows


def equal_levels(highs, lows, tol):
    eqh = eql = None
    for a in range(len(highs)):
        for b in range(a + 1, len(highs)):
            if abs(highs[a][1] - highs[b][1]) <= tol:
                eqh = round((highs[a][1] + highs[b][1]) / 2, 2)
    for a in range(len(lows)):
        for b in range(a + 1, len(lows)):
            if abs(lows[a][1] - lows[b][1]) <= tol:
                eql = round((lows[a][1] + lows[b][1]) / 2, 2)
    return eqh, eql


def find_zones(cs, atr_val):
    bodies = [abs(c["c"] - c["o"]) for c in cs[-25:]]
    avg_body = sum(bodies) / max(len(bodies), 1)
    bull_ob = bear_ob = bull_fvg = bear_fvg = None
    for i in range(2, len(cs)):
        body = cs[i]["c"] - cs[i]["o"]
        if body >= max(atr_val * 0.7, avg_body * 1.35) and cs[i - 1]["c"] < cs[i - 1]["o"]:
            z = (cs[i - 1]["l"], cs[i - 1]["h"])
            if all(cs[j]["c"] >= z[0] for j in range(i, len(cs))):
                bull_ob = z
        if -body >= max(atr_val * 0.7, avg_body * 1.35) and cs[i - 1]["c"] > cs[i - 1]["o"]:
            z = (cs[i - 1]["l"], cs[i - 1]["h"])
            if all(cs[j]["c"] <= z[1] for j in range(i, len(cs))):
                bear_ob = z
        if cs[i]["l"] > cs[i - 2]["h"]:
            z = (cs[i - 2]["h"], cs[i]["l"])
            if all(cs[j]["c"] >= z[0] for j in range(i, len(cs))):
                bull_fvg = z
        if cs[i]["h"] < cs[i - 2]["l"]:
            z = (cs[i]["h"], cs[i - 2]["l"])
            if all(cs[j]["c"] <= z[1] for j in range(i, len(cs))):
                bear_fvg = z
    return bull_ob, bear_ob, bull_fvg, bear_fvg


def asian_box(cs):
    asian = []
    for c in cs[-60:]:
        try:
            dt = datetime.fromisoformat(str(c["t"]))
            if 8 <= dt.hour < 12:
                asian.append(c)
        except Exception:
            pass
    if len(asian) < 4:
        return None, None
    return max(c["h"] for c in asian), min(c["l"] for c in asian)


def load_state():
    try:
        with open(STATE_FILE) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_state(state):
    try:
        with open(STATE_FILE, "w") as f:
            json.dump(state, f, indent=2)
    except Exception as e:
        print("State save fail:", e)


def journal_signal(row):
    try:
        new = not os.path.exists(JOURNAL_FILE)
        with open(JOURNAL_FILE, "a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["time_muscat", "regime", "direction", "entry", "sl", "tp1", "tp2", "score", "reason"])
            w.writerow(row)
    except Exception as e:
        print("Journal fail:", e)


def send_whatsapp(msg):
    url = f"https://api.green-api.com/waInstance{INSTANCE_ID}/sendMessage/{GREEN_TOKEN}"
    for attempt in range(2):
        try:
            r = requests.post(url, json={"chatId": CHAT_ID, "message": msg}, timeout=20)
            print("WhatsApp Status:", r.status_code)
            if r.status_code < 400:
                return True
        except Exception as e:
            print(f"WhatsApp attempt {attempt + 1} fail:", e)
    return False


def make_chart(cs, supply, demand, bull_ob, bear_ob, title):
    try:
        from PIL import Image, ImageDraw
        data = cs[-45:]
        W, H = 900, 600
        top, bot = 55, H - 35
        hi = max(c["h"] for c in data)
        lo = min(c["l"] for c in data)
        pad = (hi - lo) * 0.08 + 0.5
        hi += pad
        lo -= pad
        y = lambda p: top + (hi - p) / (hi - lo) * (bot - top)
        img = Image.new("RGB", (W, H), (10, 16, 32))
        d = ImageDraw.Draw(img, "RGBA")
        d.text((20, 18), title, fill=(245, 214, 120))
        step = (W - 140) / len(data)
        for z, col, lbl in [(bull_ob, (60, 200, 140, 75), "Bull OB"), (bear_ob, (235, 90, 90, 75), "Bear OB")]:
            if z and lo <= z[0] <= hi:
                d.rectangle([10, y(z[1]), W - 130, y(z[0])], fill=col)
                d.text((W - 125, y(z[1])), lbl, fill=(230, 230, 230))
        for p, col, lbl in [(supply, (235, 90, 90), "Supply"), (demand, (60, 200, 140), "Demand")]:
            if p and lo <= p <= hi:
                d.line([(10, y(p)), (W - 130, y(p))], fill=col, width=2)
                d.text((W - 125, y(p) - 6), f"{lbl} {p:.2f}", fill=col)
        for i, c in enumerate(data):
            x = 20 + i * step + step / 2
            col = (60, 200, 140) if c["c"] >= c["o"] else (235, 90, 90)
            d.line([(x, y(c["h"])), (x, y(c["l"]))], fill=col, width=2)
            d.rectangle([x - step * 0.32, y(max(c["o"], c["c"])), x + step * 0.32, y(min(c["o"], c["c"]))], fill=col)
        path = "/tmp/friday_chart.png"
        img.save(path)
        return path
    except Exception:
        return None


def send_chart(path, caption):
    if not path or not os.path.exists(path):
        return
    url = f"https://api.green-api.com/waInstance{INSTANCE_ID}/sendFileByUpload/{GREEN_TOKEN}"
    try:
        with open(path, "rb") as f:
            requests.post(url, data={"chatId": CHAT_ID, "caption": caption}, files={"file": ("chart.png", f, "image/png")}, timeout=30)
    except Exception as e:
        print("Chart send fail:", e)



# --- Guards (Ali bhai hukum 2026-12-28): bot sirf number parhta tha, jagah/chase/risk
# nahi dekhta tha. Teen jaanch: location, chase, risk. Koi ek fail = NO TRADE.
BOT_MAX_RISK_PTS = 15.0  # 0.01 lot par $15 = $300 capital ka 5% (2026-12-29). (F.R.I.D.A.Y. report
                         # Signal1 ki hadd 11 pts hai, bot ki hadd Ali bhai ne $5 rakhi.)
CHASE_ATR_MULT = 2.5     # leg is se bari aur pullback na aaya ho to chase hai
COST_PTS = 0.35          # spread/slippage andaza cost (points), signal se pehle hisaab
MAX_DOLLAR_RISK = 15.0   # $15 binding cap, 0.01 lot par 1 point = $1

def guard_block(direction, entry, sl, atr_val, range_lo, range_hi,
                leg_move, pullback_seen, pullback_rejection, score=0,
                tp1=None, wall=None, opp_zone=None):
    """Return block reason string, or None if signal may pass."""
    if direction not in ("BUY", "SELL") or entry is None or sl is None:
        return None
    # 1. Location: 60-candle range position. SELL sirf upper half me, BUY sirf
    #    lower half me — siwaye pullback rejection entry ke (OB/FVG/trap).
    span = max(range_hi - range_lo, 0.01)
    pos = (entry - range_lo) / span
    # 1a. Location law sakht (2027-01-01): demand kinare par SELL aur supply
    #     kinare par BUY kisi surat nahi, pullback/flip maafi yahan nahi chalegi.
    if direction == "SELL" and (pos < 0.15 or entry - range_lo <= atr_val * 0.4):
        return (f"Location law: SELL demand {range_lo:.2f} ke kinare par hai "
                f"(pos {pos:.2f}) — demand par SELL nahi, koi score ho")
    if direction == "BUY" and (pos > 0.85 or range_hi - entry <= atr_val * 0.4):
        return (f"Location law: BUY supply {range_hi:.2f} ke kinare par hai "
                f"(pos {pos:.2f}) — supply par BUY nahi, koi score ho")
    if direction == "SELL" and pos < 0.5 and not pullback_rejection:
        return (f"Location guard: SELL range ke neeche wale hisse me hai "
                f"(pos {pos:.2f}, demand {range_lo:.2f} ke paas) — demand par SELL nahi")
    if direction == "BUY" and pos > 0.5 and not pullback_rejection:
        return (f"Location guard: BUY range ke upar wale hisse me hai "
                f"(pos {pos:.2f}, supply {range_hi:.2f} ke paas) — supply par BUY nahi")
    # 1c. Zone guard (2026-12-30): entry mukhalif OB/FVG zone ke ANDAR ho to
    #     signal nahi (11:46 SELL bull FVG ke andar tha, SL hit hua).
    if opp_zone is not None and opp_zone[0] <= entry <= opp_zone[1]:
        return (f"Zone guard: {direction} entry {entry:.2f} mukhalif zone "
                f"{opp_zone[0]:.2f}-{opp_zone[1]:.2f} ke andar hai — "
                f"zone ke kinare rejection ya zone tootne ka intezar karo")
    # 1b. Deewar guard (2026-12-29): TP1 se pehle qareebi supply/demand/EQH/EQL
    #     deewar 0.75xATR ke andar ho to entry deewar se takrayegi (subah wala
    #     BUY 3614.58 supply 3617.03 se 2.45 pts pehle tha, flop gaya).
    if wall is not None and tp1 is not None:
        wall_gap = (wall - entry) if direction == "BUY" else (entry - wall)
        tp_gap = abs(tp1 - entry)
        if 0 < wall_gap < min(0.75 * atr_val, tp_gap):
            return (f"Deewar guard: {direction} entry {entry:.2f} se sirf "
                    f"{wall_gap:.2f} pts par deewar {wall:.2f} hai, TP1 {tp1:.2f} "
                    f"us ke paar hai — deewar toote ya retest aaye tab entry")
    # 2. Chase: signal ki simt me leg pehle hi 2.5x ATR se bari aur darmiyan
    #    pullback nahi aaya to peeche bhagna hai, pullback ka intezar karo.
    if leg_move > CHASE_ATR_MULT * atr_val and not pullback_seen:
        return (f"Chase guard: price pehle hi {leg_move:.2f} pts "
                f"({leg_move / max(atr_val, 0.01):.1f}x ATR) chal chuka hai, "
                f"pullback nahi aaya — intezar karo")
    # 2b. Cost gate (2027-01-01): TP1 cost ke baad bhi asal RR de, warna
    #     spread/slippage munafa kha jayega.
    if tp1 is not None:
        tp_gap = abs(tp1 - entry)
        risk_tmp = max(abs(entry - sl), 0.01)
        if tp_gap - COST_PTS <= 0 or (tp_gap - COST_PTS) / (risk_tmp + COST_PTS) < 1.0:
            return (f"Cost guard: TP1 faasla {tp_gap:.2f} pts, cost {COST_PTS} pts "
                    f"ke baad net RR 1.0 se kam — signal nahi")
    # 3. Risk: SL faasla hadd se bara to signal nahi. $15 cap alag binding
    #    check hai (0.01 lot par dollar risk = risk points).
    risk_pts = abs(entry - sl)
    if risk_pts > MAX_DOLLAR_RISK and score < 8:
        return (f"Risk cap: dollar risk ${risk_pts:.2f} hadd ${MAX_DOLLAR_RISK:.2f} "
                f"se zyada — signal band")
    if risk_pts > BOT_MAX_RISK_PTS:
        if score >= 8:
            return (f"WAIT_FOR_RETEST: Mazboot setup (Score {score}/10), SL {risk_pts:.2f} pts "
                    f"hadd ${BOT_MAX_RISK_PTS:.2f} se zyada — pullback/retest ka intezar karo "
                    f"taake SL hadd ke andar aaye, chase nahi. Retest 20 candles me na aaye to jaal cancel")
        return (f"Risk guard: SL faasla {risk_pts:.2f} pts = ${risk_pts:.2f} risk "
                f"0.01 lot par, hadd ${BOT_MAX_RISK_PTS:.2f} (5% of $300) se zyada")
    return None


def kill_check(direction, score, atr_val, htf_bull, bos_up, bos_dn, pos, wall_gap):
    """Kill-my-trade 6 hamlay (2027-01-01): koi hamla 3 ya kul 8+ = KILL.
    Return block reason ya None."""
    attacks = []
    if (direction == "BUY" and htf_bull <= 1) or (direction == "SELL" and htf_bull >= 2):
        attacks.append(("HTF khilaf", 2))
    if (direction == "BUY" and pos > 0.7) or (direction == "SELL" and pos < 0.3):
        attacks.append(("location kinara khilaf", 2))
    if wall_gap is not None and 0 < wall_gap < atr_val * 0.75:
        attacks.append(("deewar qareeb", 2))
    if atr_val > 7.5:
        attacks.append(("ATR tez", 1))
    if (direction == "BUY" and bos_dn) or (direction == "SELL" and bos_up):
        attacks.append(("structure khilaf BOS", 3))
    if score < 8:
        attacks.append(("score kam", 1))
    total = sum(v for _, v in attacks)
    if any(v >= 3 for _, v in attacks) or total >= 8:
        return (f"Kill jaanch KILL ({total}): " +
                ", ".join(f"{n} {v}" for n, v in attacks) + " — signal band")
    return None

def analyze():
    now_muscat = datetime.now(MUSCAT_TZ)
    time_str = format_12h(now_muscat)
    if now_muscat.weekday() >= 5 or not (8 <= now_muscat.hour < 22):
        print(f"[{time_str}] Market window band hai")
        return

    news_ok, news_status = check_usd_news(now_muscat)
    c15 = get_candles("XAU/USD", "15min", 400)
    if len(c15) < 100:
        print("Candle data incomplete")
        return

    cs = parse_candles(c15)
    # Data/cache umar jaanch (2027-01-01): forming candle ka waqt 25 minute
    # se purana ho to data stale hai, us par signal nahi.
    try:
        data_dt = datetime.fromisoformat(str(c15[0]["datetime"]))
        if data_dt.tzinfo is None:
            data_dt = data_dt.replace(tzinfo=MUSCAT_TZ)
        if (now_muscat - data_dt).total_seconds() > 25 * 60:
            print(f"[{time_str}] Data stale hai ({data_dt}), signal band")
            return
    except Exception:
        pass
    closed, prev = cs[-1], cs[-2]
    o, h, l, cl = closed["o"], closed["h"], closed["l"], closed["c"]
    live_price = float(c15[0]["close"]) if c15 else cl
    atr_val = calc_atr(cs, 14)

    # 1. HTF Bias (15m + 1H + 4H EMA20)
    ema15 = calc_ema([c["c"] for c in cs], 20)
    h1_cs = aggregate(cs, 4)
    h4_cs = aggregate(cs, 16)
    h1_bull = h1_cs[-1]["c"] > calc_ema([c["c"] for c in h1_cs], 20)
    h4_bull = h4_cs[-1]["c"] > calc_ema([c["c"] for c in h4_cs], 20)
    htf_bull = int(cl > ema15) + int(h1_bull) + int(h4_bull)
    htf_bear = 3 - htf_bull

    # 2. Structural Zones (60 Candles = 15 Hours) + Asian Trap Box
    win60 = cs[-61:-1]
    supply_60 = max(c["h"] for c in win60)
    demand_60 = min(c["l"] for c in win60)
    eq_60 = (supply_60 + demand_60) / 2
    asian_hi, asian_lo = asian_box(cs)
    highs, lows = find_swings(cs[-60:])
    eqh, eql = equal_levels(highs, lows, tol=atr_val * 0.25)
    bull_ob, bear_ob, bull_fvg, bear_fvg = find_zones(cs[-40:], atr_val)

    # 3. Candle Confirmation
    body = abs(cl - o)
    rng = max(h - l, 0.01)
    strong_up = cl > o and body >= atr_val * 0.45 and body / rng >= 0.52
    strong_dn = cl < o and body >= atr_val * 0.45 and body / rng >= 0.52

    # 4. Adaptive 4-Regime Auto-Detection
    mins = now_muscat.hour * 60 + now_muscat.minute
    killzone = (12 * 60 <= mins < 15 * 60) or (17 * 60 + 30 <= mins < 21 * 60)
    sweep_hi_lvl = max([x for x in [supply_60, asian_hi, eqh] if x], default=supply_60)
    sweep_lo_lvl = min([x for x in [demand_60, asian_lo, eql] if x], default=demand_60)

    trap_sell = h > sweep_hi_lvl and cl < sweep_hi_lvl and cl < o and (strong_dn or (h - max(o, cl)) > body * 1.5)
    trap_buy = l < sweep_lo_lvl and cl > sweep_lo_lvl and cl > o and (strong_up or (min(o, cl) - l) > body * 1.5)

    ob_fvg_buy = bool(((bull_ob and l <= bull_ob[1] + atr_val * 0.25 and cl > bull_ob[1]) or
                  (bull_fvg and l <= bull_fvg[1] + atr_val * 0.25 and cl > bull_fvg[1])) and strong_up)
    ob_fvg_sell = bool(((bear_ob and h >= bear_ob[0] - atr_val * 0.25 and cl < bear_ob[0]) or
                   (bear_fvg and h >= bear_fvg[0] - atr_val * 0.25 and cl < bear_fvg[0])) and strong_dn)

    bos_up = cl > max(c["h"] for c in cs[-12:-1]) and strong_up
    bos_dn = cl < min(c["l"] for c in cs[-12:-1]) and strong_dn

    # Plan B Flip (Signal2, 2026-12-29): level paar strong body close, phir
    # 20 candles andar retest par wick rejection band close = flip entry.
    # 7:05 shaam wala SELL isi jaal se pakra gaya tha, bot me ye tha hi nahi.
    def flip_signal(levels, want):
        cur = cs[-1]
        cbody = abs(cur["c"] - cur["o"]); crng = max(cur["h"] - cur["l"], 0.01)
        for lvl in levels:
            if not lvl:
                continue
            for back in range(2, min(21, len(cs))):
                br = cs[-back]
                bbody = abs(br["c"] - br["o"]); brng = max(br["h"] - br["l"], 0.01)
                strong = bbody >= atr_val * 0.45 and bbody / brng >= 0.5
                if want == "SELL":
                    broke = br["c"] < lvl and br["o"] > lvl and strong
                    # Retest body simt lazmi (2027-01-01): SELL retest par
                    # bearish body band close, bullish body par flip nahi.
                    retest = (cur["c"] < cur["o"]
                              and cur["h"] >= lvl - atr_val * 0.15 and cur["h"] <= lvl + atr_val * 0.6
                              and cur["c"] < lvl and cur["c"] >= lvl - atr_val * 0.5
                              and (cur["h"] - max(cur["o"], cur["c"])) >= crng * 0.4)
                else:
                    broke = br["c"] > lvl and br["o"] < lvl and strong
                    retest = (cur["c"] > cur["o"]
                              and cur["l"] <= lvl + atr_val * 0.15 and cur["l"] >= lvl - atr_val * 0.6
                              and cur["c"] > lvl and cur["c"] <= lvl + atr_val * 0.5
                              and (min(cur["o"], cur["c"]) - cur["l"]) >= crng * 0.4)
                if broke and retest:
                    return lvl
        return None

    flip_sell_lvl = flip_signal([demand_60, eql, asian_lo] + [v for _, v in lows[-8:]], "SELL")
    flip_buy_lvl = flip_signal([supply_60, eqh, asian_hi] + [v for _, v in highs[-8:]], "BUY")

    direction = "NO TRADE"
    regime = "RANGE_SCAN"
    score = 5
    reason = "Confirmed setup ya liquidity sweep ka intezar hai"

    if not news_ok:
        regime = "CHAOS_SHIELD"
        reason = f"News Shield Active: {news_status}"
    elif atr_val > 9.5:
        regime = "CHAOS_SHIELD"
        reason = f"Extreme Volatility Spike (ATR {atr_val:.2f}) — SL hunt se bachao"
    elif trap_buy:
        regime = "TRAP_REVERSAL"
        direction = "BUY"
        score = 8 + int(cl < eq_60)
        reason = f"Liquidity Sweep Reversal: {sweep_lo_lvl:.2f} ke neeche stop-hunt wick + strong bullish close"
    elif trap_sell:
        regime = "TRAP_REVERSAL"
        direction = "SELL"
        score = 8 + int(cl > eq_60)
        reason = f"Liquidity Sweep Reversal: {sweep_hi_lvl:.2f} ke upar stop-hunt wick + strong bearish close"
    elif flip_sell_lvl:
        regime = "TRAP_PLAN_B_FLIP"
        direction = "SELL"
        score = 8
        reason = f"Plan B Flip SELL: {flip_sell_lvl:.2f} neeche strong close ke baad retest wick rejection band close"
    elif flip_buy_lvl:
        regime = "TRAP_PLAN_B_FLIP"
        direction = "BUY"
        score = 8
        reason = f"Plan B Flip BUY: {flip_buy_lvl:.2f} paar strong close ke baad retest wick rejection band close"
    elif htf_bull >= 2 and (ob_fvg_buy or bos_up):
        regime = "TREND_RIDER"
        direction = "BUY"
        score = 7 + int(htf_bull == 3) + int(ob_fvg_buy)
        reason = f"Trend-Rider BUY ({htf_bull}/3 HTF Bullish) + {'OB/FVG Pullback' if ob_fvg_buy else 'Structure BOS'}"
    elif htf_bear >= 2 and (ob_fvg_sell or bos_dn):
        regime = "TREND_RIDER"
        direction = "SELL"
        score = 7 + int(htf_bear == 3) + int(ob_fvg_sell)
        reason = f"Trend-Rider SELL ({htf_bear}/3 HTF Bearish) + {'OB/FVG Pullback' if ob_fvg_sell else 'Structure BOS'}"
    elif cl <= demand_60 + atr_val * 0.4 and strong_up:
        regime = "RANGE_PINGPONG"
        direction = "BUY"
        score = 7
        reason = f"60-Candle Demand Bounce ({demand_60:.2f}) + strong bullish confirmation"
    elif cl >= supply_60 - atr_val * 0.4 and strong_dn:
        regime = "RANGE_PINGPONG"
        direction = "SELL"
        score = 7
        reason = f"60-Candle Supply Rejection ({supply_60:.2f}) + strong bearish confirmation"

    score = min(score, 10)

    # 5. ATR-Scaled Stale Guard (No chase if live price ran > 1.2x ATR)
    if direction == "BUY" and abs(live_price - cl) > atr_val * 1.2:
        direction, regime = "NO TRADE", "STALE_GUARD"
        reason = f"Price entry {cl:.2f} se pehle hi {abs(live_price - cl)*10:.0f} pips door nikal chuka hai"
    elif direction == "SELL" and abs(live_price - cl) > atr_val * 1.2:
        direction, regime = "NO TRADE", "STALE_GUARD"
        reason = f"Price entry {cl:.2f} se pehle hi {abs(live_price - cl)*10:.0f} pips door nikal chuka hai"

    # 6. Dynamic ATR SL / TP1 / TP2 + Liquidity Magnets (EQH/EQL as Targets)
    entry = sl = tp1 = tp2 = None
    if direction in ("BUY", "SELL"):
        entry = round(cl, 2)
        risk = round(min(max(atr_val * 1.4, 4.5), 11.0), 2)
        if direction == "BUY":
            sl = round(min(l - atr_val * 0.3, entry - risk), 2)
            risk = round(entry - sl, 2)
            tp1 = round(entry + risk * 1.4, 2)
            if eqh and eqh > entry + risk * 0.9:
                tp1 = round(min(tp1, eqh), 2)
            tp2 = round(entry + risk * 2.5, 2)
        else:
            sl = round(max(h + atr_val * 0.3, entry + risk), 2)
            risk = round(sl - entry, 2)
            tp1 = round(entry - risk * 1.4, 2)
            if eql and eql < entry - risk * 0.9:
                tp1 = round(max(tp1, eql), 2)
            tp2 = round(entry - risk * 2.5, 2)


    # 6b. Location / Chase / Risk guards (2026-12-28)
    if direction in ("BUY", "SELL"):
        if direction == "SELL":
            leg_move = max(c["h"] for c in cs[-20:]) - entry
            pullback_seen = bool(flip_sell_lvl or trap_sell) or any(
                c["c"] > c["o"] and (c["c"] - c["o"]) >= atr_val * 0.35 for c in cs[-7:-1])
            pullback_rejection = bool(ob_fvg_sell or trap_sell)  # flip par location maafi nahi (2027-01-01)
        else:
            leg_move = entry - min(c["l"] for c in cs[-20:])
            pullback_seen = bool(flip_buy_lvl or trap_buy) or any(
                c["c"] < c["o"] and (c["o"] - c["c"]) >= atr_val * 0.35 for c in cs[-7:-1])
            pullback_rejection = bool(ob_fvg_buy or trap_buy)  # flip par location maafi nahi (2027-01-01)
        # 60-candle extreme deewar sirf tab jab wo purana ho (20 candles se
        # pehle bana ho); taza break ka low/high deewar nahi, raasta hai.
        supply_old = supply_60 if max(range(len(win60)), key=lambda i: win60[i]["h"]) < len(win60) - 4 else None
        demand_old = demand_60 if min(range(len(win60)), key=lambda i: win60[i]["l"]) < len(win60) - 4 else None
        # Qareebi swing cluster deewar (2027-01-01): 3+ swing touches ek
        # jagah hon to wo deewar hai, Asian high/low bhi deewar list me.
        def cluster_levels(points):
            out = []
            for _, v in points:
                near = [u for _, u in points if abs(u - v) <= atr_val * 0.25]
                if len(near) >= 3:
                    out.append(round(sum(near) / len(near), 2))
            return out
        if direction == "BUY":
            walls = [w for w in [supply_old, eqh, asian_hi,
                                 bear_ob[0] if bear_ob else None,
                                 bear_fvg[0] if bear_fvg else None]
                     + cluster_levels(highs) if w and w > entry]
            wall = min(walls) if walls else None
        else:
            walls = [w for w in [demand_old, eql, asian_lo,
                                 bull_ob[1] if bull_ob else None,
                                 bull_fvg[1] if bull_fvg else None]
                     + cluster_levels(lows) if w and w < entry]
            wall = max(walls) if walls else None
        opp_zones = [z for z in ([bull_ob, bull_fvg] if direction == "SELL"
                                 else [bear_ob, bear_fvg]) if z]
        opp_zone = next((z for z in opp_zones if z[0] <= entry <= z[1]), None)
        block = guard_block(direction, entry, sl, atr_val, demand_60, supply_60,
                            leg_move, pullback_seen, pullback_rejection, score,
                            tp1=tp1, wall=wall, opp_zone=opp_zone)
        if not block:
            wall_gap = None
            if wall is not None:
                wall_gap = (wall - entry) if direction == "BUY" else (entry - wall)
            block = kill_check(direction, score, atr_val, htf_bull, bos_up, bos_dn,
                               (entry - demand_60) / max(supply_60 - demand_60, 0.01),
                               wall_gap)
        if block:
            direction = "NO TRADE"
            regime = "WAIT_FOR_RETEST" if block.startswith("WAIT_FOR_RETEST") else "GUARD_BLOCK"
            reason = block


    # --- Early forming-candle flip alert ---
    # Forming candle raw[0] hai, parse_candles use chhor deta hai. Yahan usi ko
    # judge karte hain taake signal candle band honay se pehle mile, jaise
    # F.R.I.D.A.Y. report me hota hai. Label saaf: close par confirm.
    try:
        f0 = c15[0]
        fo, fh, fl = float(f0["open"]), float(f0["high"]), float(f0["low"])
        fc = live_price
        fbody = abs(fc - fo)
        early = None
        for lvl, want in ([(demand_60, "SELL"), (eql, "SELL"), (asian_lo, "SELL")]
                          + [(v, "SELL") for _, v in lows[-8:]]
                          + [(supply_60, "BUY"), (eqh, "BUY"), (asian_hi, "BUY")]
                          + [(v, "BUY") for _, v in highs[-8:]]):
            if not lvl or early:
                continue
            for back in range(1, min(21, len(cs))):
                br = cs[-back]
                bbody = abs(br["c"] - br["o"]); brng = max(br["h"] - br["l"], 0.01)
                strong = bbody >= atr_val * 0.45 and bbody / brng >= 0.5
                if want == "SELL":
                    broke = br["c"] < lvl and br["o"] > lvl and strong
                    retest = (fc < fo  # body simt lazmi (2027-01-01)
                              and fh >= lvl - atr_val * 0.15 and fh <= lvl + atr_val * 0.6
                              and fc < lvl
                              and (fh - max(fo, fc)) >= max(fh - fl, 0.01) * 0.4)
                else:
                    broke = br["c"] > lvl and br["o"] < lvl and strong
                    retest = (fc > fo  # body simt lazmi (2027-01-01)
                              and fl <= lvl + atr_val * 0.15 and fl >= lvl - atr_val * 0.6
                              and fc > lvl
                              and (min(fo, fc) - fl) >= max(fh - fl, 0.01) * 0.4)
                if broke and retest:
                    early = (want, lvl)
                    break
        if early and direction == "NO TRADE" and news_ok and atr_val <= 9.5:
            want, lvl = early
            state0 = load_state()
            key = f"{want}-{lvl:.2f}-{now_muscat.strftime('%Y-%m-%d')}"
            if state0.get("early_alert_key") != key:
                risk_e = round(min(max(atr_val * 1.4, 4.5), 11.0), 2)
                if want == "SELL":
                    e_entry = round(fc, 2); e_sl = round(max(fh + atr_val * 0.3, e_entry + risk_e), 2)
                    e_risk = round(e_sl - e_entry, 2)
                    e_tp1 = round(e_entry - e_risk * 1.4, 2); e_tp2 = round(e_entry - e_risk * 2.5, 2)
                else:
                    e_entry = round(fc, 2); e_sl = round(min(fl - atr_val * 0.3, e_entry - risk_e), 2)
                    e_risk = round(e_entry - e_sl, 2)
                    e_tp1 = round(e_entry + e_risk * 1.4, 2); e_tp2 = round(e_entry + e_risk * 2.5, 2)
                # Early alert bhi guards se guzre (2027-01-01): location,
                # deewar, cost, risk — pehle ye seedha group me jata tha.
                e_wall = None
                if want == "BUY":
                    _w = [w for w in [supply_60, eqh, asian_hi] if w and w > e_entry]
                    e_wall = min(_w) if _w else None
                else:
                    _w = [w for w in [demand_60, eql, asian_lo] if w and w < e_entry]
                    e_wall = max(_w) if _w else None
                e_block = guard_block(want, e_entry, e_sl, atr_val, demand_60,
                                      supply_60, 0, True, False, 8,
                                      tp1=e_tp1, wall=e_wall)
                if e_block:
                    print("Early alert guard block:", e_block)
                elif e_risk <= BOT_MAX_RISK_PTS:
                    send_whatsapp(
                        f"⚠️ *GOLD {want} EARLY SIGNAL — close par confirm* ⚠️\n"
                        f"⏰ Time: {time_str} (Muscat) | Price: {live_price:.2f}\n"
                        f"🎯 Entry ~{e_entry:.2f} | SL {e_sl:.2f} | TP1 {e_tp1:.2f} | TP2 {e_tp2:.2f} | Lot 0.01\n"
                        f"🧭 Plan B Flip: {lvl:.2f} retest rejection forming candle me hai, "
                        f"band close par final. Candle palat jaye to signal cancel.")
                    state0["early_alert_key"] = key
                    save_state(state0)
    except Exception as e:
        print("Early alert check fail:", e)

    # 7. Duplicate Check via Persistent State
    state = load_state()
    last = state.get("last_signal", {})
    if direction in ("BUY", "SELL") and last.get("direction") == direction:
        try:
            sent_dt = datetime.fromisoformat(last["time"])
            if now_muscat - sent_dt < timedelta(hours=3):
                if (direction == "BUY" and last["sl"] < live_price < last["tp1"]) or \
                   (direction == "SELL" and last["tp1"] < live_price < last["sl"]):
                    direction = "NO TRADE"
                    reason = f"Active {last['direction']} trade ({last['entry']}) abhi chal rahi hai"
        except Exception:
            pass

    if direction in ("BUY", "SELL"):
        alert = (
            f"🚨 *F.R.I.D.A.Y. ADAPTIVE GOLD {direction}* 🚨\n"
            f"🧠 Mode: *{regime}* | Rukh taqat: *{score}/10*\n"
            f"⏰ Time: {time_str} (Muscat) | Live: {live_price:.2f}\n"
            f"🎯 Entry: *{entry:.2f}*\n"
            f"🛑 SL: *{sl:.2f}* | ✅ TP1: *{tp1:.2f}* | 🚀 TP2: *{tp2:.2f}*\n"
            f"📐 Lot: 0.01 Only (TP1 par SL Break-Even karein)\n"
            f"🧭 Logic: {reason}"
        )
        send_whatsapp(alert)
        chart = make_chart(cs, supply_60, demand_60, bull_ob, bear_ob, f"XAUUSD 15m | {regime} | {direction} @ {entry:.2f}")
        if chart:
            send_chart(chart, f"GOLD {direction} ({regime}) — Entry {entry:.2f} | SL {sl:.2f} | TP1 {tp1:.2f}")
        state["last_signal"] = {"direction": direction, "entry": entry, "sl": sl, "tp1": tp1, "tp2": tp2, "time": now_muscat.isoformat()}
        save_state(state)
        journal_signal([now_muscat.strftime("%Y-%m-%d %H:%M"), regime, direction, entry, sl, tp1, tp2, score, reason])

      # Save Live Telemetry for J.A.R.V.I.S. Web HUD
    state["telemetry"] = {
        "updated_at": f"{now_muscat.strftime('%d %b %Y')} {time_str} (Muscat)",
        "live_price": round(live_price, 2),
        "atr": round(atr_val, 2),
        "regime": regime,
        "direction": direction,
        "score": score,
        "reason": reason,
        "news": news_status,
        "htf_bull": htf_bull,
        "htf_bear": htf_bear,
        "h1_bias": "BULLISH" if h1_bull else "BEARISH",
        "h4_bias": "BULLISH" if h4_bull else "BEARISH",
        "demand_60": round(demand_60, 2),
        "supply_60": round(supply_60, 2),
        "asian_hi": round(asian_hi, 2) if asian_hi else None,
        "asian_lo": round(asian_lo, 2) if asian_lo else None,
        "eqh": eqh,
        "eql": eql,
        "bull_ob": [round(bull_ob[0], 2), round(bull_ob[1], 2)] if bull_ob else None,
        "bear_ob": [round(bear_ob[0], 2), round(bear_ob[1], 2)] if bear_ob else None,
        "bull_fvg": [round(bull_fvg[0], 2), round(bull_fvg[1], 2)] if bull_fvg else None,
        "bear_fvg": [round(bear_fvg[0], 2), round(bear_fvg[1], 2)] if bear_fvg else None,
        "killzone": killzone,
        "entry": entry,
        "sl": sl,
        "tp1": tp1,
        "tp2": tp2
    }
    if direction in ("BUY", "SELL"):
        hist = state.get("history", [])
        hist.insert(0, {
            "time": f"{now_muscat.strftime('%d %b')} {time_str}",
            "regime": regime,
            "direction": direction,
            "entry": entry,
            "sl": sl,
            "tp1": tp1,
            "tp2": tp2,
            "score": score
        })
        state["history"] = hist[:15]
    save_state(state)

    # Periodic Market Pulse Report — F.R.I.D.A.Y. short report andaaz (2026-12-29)
    span60 = max(supply_60 - demand_60, 0.01)
    pos60 = (live_price - demand_60) / span60
    jagah = "demand kinara" if pos60 < 0.25 else ("supply kinara" if pos60 > 0.75 else "beech")
    body_pct = abs(cl - o) / max(h - l, 0.01) * 100
    candle_shakal = "strong body" if body_pct >= 60 else ("pin/rejection wick" if max(h - max(o, cl), min(o, cl) - l) / max(h - l, 0.01) >= 0.5 else "chhoti body, chop")
    if cl > o and prev["c"] < prev["o"] and cl >= prev["o"] and o <= prev["c"]:
        candle_shakal += ", bullish engulfing jodi"
    elif cl < o and prev["c"] > prev["o"] and cl <= prev["o"] and o >= prev["c"]:
        candle_shakal += ", bearish engulfing jodi"
    upar_chance = 55 if htf_bull >= 2 else (30 if htf_bear >= 2 else 40)
    neeche_chance = 55 if htf_bear >= 2 else (30 if htf_bull >= 2 else 40)
    beech_chance = max(100 - upar_chance - neeche_chance, 5)
    verdict = "READY" if direction in ("BUY", "SELL") else ("WAIT" if regime == "WAIT_FOR_RETEST" else "SKIP")
    report = (
        f"⚡ *F.R.I.D.A.Y. GOLD 15m REPORT*\n"
        f"⏰ {time_str} (Muscat) | Price: *{live_price:.2f}* | ATR: {atr_val:.2f}\n"
        f"🧠 Regime: *{regime}* | Rukh taqat: *{score}/10* | Faisla: *{direction}*\n"
        f"📈 HTF: {htf_bull}/3 Bullish vs {htf_bear}/3 Bearish | Jagah: {jagah} (pos {pos60:.2f})\n"
        f"📦 Demand {demand_60:.2f} — Supply {supply_60:.2f} | EQH {eqh or 'None'} | EQL {eql or 'None'}\n"
        f"🕯️ Chart reading: aakhri candle {candle_shakal} (body {body_pct:.0f}%), price {jagah} par hai\n"
        f"🎲 Possibilities: upar {upar_chance}% | neeche {neeche_chance}% | beech {beech_chance}%\n"
        f"🧭 Wajah: {reason}\n"
        f"⚖️ Verdict: {verdict} | Size: 0.01 lot | Max loss: $15 (5% of $300)\n"
        f"📰 News: {news_status}"
    )
    if now_muscat.minute % 15 <= 2:
        send_whatsapp(report)

if __name__ == "__main__":
    analyze()
