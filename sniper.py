#!/usr/bin/env python3
"""
F.R.I.D.A.Y. 2.0 — AI Gold Market Analysis & Signal System (XAUUSD)

Ali bhai ka hukum (2026-12-31): bot ko F.R.I.D.A.Y. 2.0 script par hi set
karna hai. Ye file usi script ki 9 cheezon par bani hai:
 1. Market monitor: M5/M15/H1/H4, nayi candle close par analysis update
 2. Structure: Swing H/L, HH/HL/LH/LL, BOS, CHoCH, trend/reversal assess
 3. Liquidity: EQH/EQL, buy/sell-side pools, sweeps/stop hunts, breakout+retest
 4. Supply/Demand zones, OB, FVG, mitigation/invalidation, zone reaction
 5. Teen independent plans: A supply/demand+structure, B breakout/retest/swing,
    C Asia/Muscat session
 6. Filter: confirmation + risk + opposing zones; sharten poori na hon to NO TRADE
 7. Complete signal: entry zone, SL, TP1, TP2, wajah, plan, invalidation, risk
 8. Trade monitoring: TP1 qareeb/partial, reversal risk, SL/invalidation alert,
    TP adjust sirf predefined confirmation par
 9. Performance record: har signal, win/loss, expectancy, Plan A/B/C alag,
    historical vs live, failed setups ki wajah

Usool: setup clear na ho to khamoshi se NO TRADE, random signal nahi.
Koi signal guaranteed profitable nahi.

Tay rules: capital $300, risk hadd $15 (5%), lot 0.01, SL max 11 points,
TP1 1.4R/magnet + Break-Even, TP2 2.5R, location law (demand par SELL nahi,
supply par BUY nahi), news +-30min / ATR>9.5 NO TRADE, martingale nahi.
2026-12-31 seekh: retest body simt lazmi, qareebi swing cluster deewar,
flip par location maafi nahi, displacement par limit entry (chase nahi).

2027-01-01 additions (Ali bhai hukum): WAIT_FOR_RETEST state, HTF cache
umar jaanch, jaal map pin, PDH/PDL anday, candle simt record, do-tarfa
jaal (sweep=reversal / strong close=flip dono pehle tay), missed-move
audit, no-fill audit, halki kill jaanch (6 hamlay, KILL par signal nahi).

2027-01-01 upgrade (dusri taraf ki findings par): news gate FAIL-CLOSED
(feed verify na ho to NO TRADE / RESEARCH_ONLY, signal nahi), $15 risk
cap alag binding check (calculated risk; broker contract verify na ho to
record me saaf), M5 research trigger alag ledger me (asal signal se mix
nahi), H1 bias asal H1 candles se jab mile warna aggregated note,
ATR gate counterfactual research (9.5/12/15/baghair, asal gate change
nahi), cost gate signal se pehle, drawdown + signal frequency record,
ledger hash chain (record badla jaye to pakra jaye), sweep+continuation
candidate alag research ledger me.

LIVE WHATSAPP MODE default hai (Ali bhai hukum 2027-01-01): confirmed
BUY/SELL signal seedha WhatsApp group me jata hai, alag se
FRIDAY_SEND_ENABLED secret banane ki zaroorat nahi. Band karna ho to
FRIDAY_SEND_ENABLED=0 set karo. Token/instance/chat missing hon to log
me saaf DELIVERY BLOCKED wajah aati hai, chup chaap fail nahi hota.
NO TRADE report bhi har run group me jata hai chart image ke saath
(Ali bhai hukum 2027-01-01), purane bot ki tarah.

OPPORTUNITY MODEL (Ali bhai hukum 2027-01-01, experiment live):
detection aur permission alag — scanner har candidate record karta hai,
gates baad me faisla karte hain, miss ghayab nahi hota. Do-tarfa jaal
A sweep reversal / B flip continuation / C Asian range kinara, dual
entry (aggressive live ledger, confirmed kagaz record alag), multiple
candidates par arbitration (NO_TRADE takrao khatam, behtareen chuna,
baqi arbitrated-out record), missed-move audit. Plan A fix: kill
hadd 2, ATR 8.5 se upar reversal nahi, pos 0.35 se neeche A nahi
(pos hadd December dekh kar chuni, overfit khatra, hisaab forward
signals se hoga). Raw structural risk 11 se zyada ho to stop clip
nahi, permission deny / WAIT_FOR_RETEST.

DROP-IN BADLAAV (Ali bhai hukum 2027-01-01): setup jaise chal raha hai
waisa hi chalega — workflow, GitHub Secrets, cron-job, group sab waisa
hi. Sirf sniper.py file badalni hai. Keys purane environment naamon
(TWELVEDATA_API_KEY, GREENAPI_TOKEN) se hi aati hain, naya secret koi
nahi. Purane code me INSTANCE_ID aur CHAT_ID andar likhe thay; nayi
file me neeche saaf nishan wali jagah par purani wohi 2 values rakhni
hain, baqi kuch nahi badalna.
"""
import csv
import hashlib
import json
import os
from collections import Counter
from datetime import datetime, timedelta, timezone

try:
    import requests
except Exception:  # replay/test me requests lazmi nahi
    requests = None

# ---------------- Config (tay rules) ----------------
CAPITAL = 300.0
RISK_HADD_USD = 15.0          # 5% of $300
LOT = 0.01                    # 1 point = $1 is lot par
SL_MAX_PTS = 11.0
SL_MIN_PTS = 4.5
TP1_R = 1.4
TP2_R = 2.5
ATR_CHAOS = 9.5
# Opportunity model Plan A fix (2027-01-01): reversal = momentum ke
# khilaf trade, zyada saboot lazmi. B flip ko sakht nahi kiya.
A_KILL_MAX = 2
A_ATR_MAX = 8.5
A_POS_MIN = 0.35  # December dekh kar chuni hadd, overfit khatra saaf
NEWS_BLOCK_MIN = 30
# Live default ON: code lagate hi confirmed signal WhatsApp group me
# jaye. Sirf FRIDAY_SEND_ENABLED=0 set karne par band hoga.
# Ali bhai hukum 2027-01-01: group signal BAND. Dobara on sirf un ke hukum par.
SEND_ENABLED = False
TD_KEY = os.environ.get("TWELVEDATA_API_KEY", "").strip()


def _env_first(*names):
    """Pehla bhara hua environment naam lo. Purane live bot ke naam
    (GREENAPI_TOKEN waghera) bhi chalte hain taake GitHub Secrets ke
    purane naam badalne ki zaroorat na pare. Values code me kabhi nahi."""
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return ""


GREEN_TOKEN = _env_first("GREEN_API_TOKEN", "GREENAPI_TOKEN")

# ============================================================
# >>> PURANI 2 LINES YAHAAN WAISI HI RAKHO <<<
# Purane sniper.py me INSTANCE_ID aur CHAT_ID code ke andar likhe thay.
# Nayi file lagate waqt purani file ki wohi 2 values neeche khaali
# jagah ("" ke andar) paste kar do. Baqi kuch badalna nahi — workflow,
# secrets, cron-job sab waisa hi chalega. Values is file me pehle se
# nahi likhin, is liye ye 2 jagah khaali chhori hain.
INSTANCE_ID_PURANI = "710722829339"   # <-- purani INSTANCE_ID value yahan rakho
CHAT_ID_PURANI = "120363431600342174@g.us"       # <-- purani CHAT_ID value yahan rakho
# ============================================================

# Pehle environment (agar kabhi secret bana ho), phir purani andar wali
# jagah — taake sirf sniper.py badalne se bot chal jaye.
INSTANCE_ID = (_env_first("GREEN_API_INSTANCE_ID", "GREENAPI_INSTANCE_ID",
                          "GREEN_INSTANCE_ID")
               or INSTANCE_ID_PURANI.strip())
CHAT_ID = (_env_first("WHATSAPP_CHAT_ID", "GREENAPI_CHAT_ID",
                      "WHATSAPP_GROUP_ID")
           or CHAT_ID_PURANI.strip())


def delivery_missing():
    """WhatsApp delivery ke liye jo env cheezen missing hain, un ke naam
    (values kabhi nahi). Signal chup chaap fail nahi hoga — missing
    saaf record/print hoga."""
    missing = []
    if not GREEN_TOKEN:
        missing.append("GREENAPI_TOKEN secret")
    if not INSTANCE_ID:
        missing.append("INSTANCE_ID (purani line nishan wali jagah par rakho)")
    if not CHAT_ID:
        missing.append("CHAT_ID (purani line nishan wali jagah par rakho)")
    if requests is None:
        missing.append("requests library")
    return missing
MUSCAT_TZ = timezone(timedelta(hours=4))
# Purane bot wale hi file naam, taake maujooda workflow ka state/cache
# waisa hi chale aur sirf sniper.py badalne se kuch aur na badle.
STATE_FILE = os.environ.get("FRIDAY_STATE_FILE", "sniper_state.json")
JOURNAL_FILE = os.environ.get("FRIDAY_JOURNAL_FILE", "sniper_journal.csv")
HTF_CACHE_FILE = os.environ.get(
    "FRIDAY_HTF_CACHE_FILE",
    os.path.expanduser("~/workspace/friday-sniper/cache/gold-htf.md"))
HTF_CACHE_MAX_MIN = 10
# Cost gate: spread/slippage ka andaza cost (points) signal se pehle
# hisaab me. Asal broker cost verify nahi, is liye record me saaf rehta hai.
COST_PTS = float(os.environ.get("FRIDAY_COST_PTS", "0.35"))
# Broker contract specification verify hui hai ya nahi. Na ho to dollar
# risk sirf calculated hai (0.01 lot par 1 point = $1 farz), asal account
# risk sabit nahi — record me ye note lazmi jata hai.
BROKER_CONTRACT_VERIFIED = os.environ.get(
    "FRIDAY_BROKER_CONTRACT_VERIFIED", "0") == "1"
LEDGER_FILE = os.environ.get("FRIDAY_LEDGER_FILE", "sniper_ledger.jsonl")
# Research ATR gates counterfactual ke liye; asal gate ATR_CHAOS hi hai,
# ye sirf alag research ledger me chalte hain, production change nahi.
RESEARCH_ATR_GATES = (9.5, 12.0, 15.0, None)


def dollar_risk(entry, sl, lot=LOT):
    """Calculated dollar risk. 0.01 lot par 1 point = $1 farz hai; broker
    contract specification verify na ho to ye asal account risk sabit
    nahi karta."""
    return round(abs(entry - sl) * lot * 100, 2)


def risk_note():
    if BROKER_CONTRACT_VERIFIED:
        return "broker contract specification verified"
    return ("calculated risk hai (0.01 lot par 1 point = $1 farz); broker "
            "contract specification verify nahi, asal account risk sabit nahi")


def fmt12(dt):
    return f"{dt.hour % 12 or 12}:{dt.minute:02d} {'subah' if dt.hour < 12 else ('dopahar' if dt.hour < 17 else ('shaam' if dt.hour < 20 else 'raat'))}"


# ---------------- 1. Market data ----------------
def get_candles(interval, outputsize=400):
    """Twelve Data se closed candles (oldest-first). Fail par khaali list,
    fake data kabhi nahi."""
    if requests is None or not TD_KEY:
        return []
    try:
        r = requests.get(
            "https://api.twelvedata.com/time_series",
            params={"symbol": "XAU/USD", "interval": interval,
                    "outputsize": outputsize, "timezone": "Asia/Muscat",
                    "apikey": TD_KEY},
            timeout=20).json()
    except Exception as e:
        # Exception me URL/apikey aa sakta hai, sirf type print karo.
        print(f"Twelve Data request fail ({type(e).__name__})")
        return []
    if not isinstance(r, dict) or r.get("status") != "ok":
        print("Twelve Data error:", r.get("message", r) if isinstance(r, dict) else r)
        return []
    return parse_candles(r.get("values", []))


def parse_candles(raw):
    """Twelve Data values newest-first aate hain; aakhri (forming) chhor kar
    oldest-first closed candles do. Helper oldest-first de to bhi sambhal lo."""
    rows = []
    for x in raw:
        try:
            rows.append({"o": float(x["open"]), "h": float(x["high"]),
                         "l": float(x["low"]), "c": float(x["close"]),
                         "t": x.get("datetime")})
        except Exception:
            pass
    if len(rows) >= 2 and str(rows[0]["t"]) > str(rows[-1]["t"]):
        rows = list(reversed(rows[1:]))   # newest-first: forming hatao
    return rows


def aggregate(cs, n):
    out, end = [], len(cs)
    while end - n >= 0:
        ch = cs[end - n:end]
        out.append({"o": ch[0]["o"], "h": max(c["h"] for c in ch),
                    "l": min(c["l"] for c in ch), "c": ch[-1]["c"],
                    "t": ch[-1].get("t")})
        end -= n
    return list(reversed(out))


def calc_ema(closes, period=20):
    if not closes:
        return 0.0
    if len(closes) < period:
        return closes[-1]
    k = 2 / (period + 1)
    ema = sum(closes[:period]) / period
    for p in closes[period:]:
        ema = p * k + ema * (1 - k)
    return ema


def calc_atr(cs, period=14):
    if len(cs) < period + 1:
        return 2.5
    vals = [max(cs[i]["h"] - cs[i]["l"], abs(cs[i]["h"] - cs[i - 1]["c"]),
                abs(cs[i]["l"] - cs[i - 1]["c"])) for i in range(-period, 0)]
    return max(sum(vals) / len(vals), 0.5)


def check_usd_news(now_muscat):
    """High-impact USD news +-30 min ho to band. FAIL-CLOSED: feed
    unavailable / request fail / data malformed ho to news status verify
    nahi mana jata — signal nahi, sirf NO TRADE / RESEARCH_ONLY record.
    Return: (ok, note, status) status VERIFIED_CLEAR / BLOCKED_NEWS /
    UNVERIFIED."""
    if requests is None:
        return False, ("news status verify nahi hua (feed unavailable) — "
                       "fail-closed, NO TRADE / RESEARCH_ONLY"), "UNVERIFIED"
    try:
        r = requests.get("https://nfs.faireconomy.media/ff_calendar_thisweek.json",
                         timeout=15).json()
        if not isinstance(r, list):
            raise ValueError("news feed malformed")
        for ev in r:
            if ev.get("country") == "USD" and ev.get("impact") == "High":
                ev_dt = datetime.fromisoformat(
                    ev["date"].replace("Z", "+00:00")).astimezone(MUSCAT_TZ)
                if abs((now_muscat - ev_dt).total_seconds()) / 60.0 <= NEWS_BLOCK_MIN:
                    return (False,
                            f"high-impact USD news {fmt12(ev_dt)} ke qareeb",
                            "BLOCKED_NEWS")
        return True, "news saaf (feed verified)", "VERIFIED_CLEAR"
    except Exception:
        return False, ("news status verify nahi hua (feed fail) — "
                       "fail-closed, NO TRADE / RESEARCH_ONLY"), "UNVERIFIED"


# ---------------- 2. Market structure ----------------
def find_swings(cs, n=2):
    highs, lows = [], []
    for i in range(n, len(cs) - n):
        win = [j for j in range(i - n, i + n + 1) if j != i]
        if all(cs[i]["h"] >= cs[j]["h"] for j in win) and any(cs[i]["h"] > cs[j]["h"] for j in win):
            highs.append((i, cs[i]["h"]))
        if all(cs[i]["l"] <= cs[j]["l"] for j in win) and any(cs[i]["l"] < cs[j]["l"] for j in win):
            lows.append((i, cs[i]["l"]))
    return highs, lows


def structure(cs):
    """HH/HL/LH/LL labels, trend, BOS, CHoCH — aakhri band candle par."""
    highs, lows = find_swings(cs[-80:])
    labels = []
    if len(highs) >= 2:
        labels.append("HH" if highs[-1][1] > highs[-2][1] else "LH")
    if len(lows) >= 2:
        labels.append("HL" if lows[-1][1] > lows[-2][1] else "LL")
    if labels == ["HH", "HL"]:
        trend = "UP"
    elif labels == ["LH", "LL"]:
        trend = "DOWN"
    else:
        trend = "RANGE"
    last = cs[-1]
    body = abs(last["c"] - last["o"])
    rng = max(last["h"] - last["l"], 0.01)
    strong_up = last["c"] > last["o"] and body / rng >= 0.5
    strong_dn = last["c"] < last["o"] and body / rng >= 0.5
    # BOS: band close aakhri swing ke paar, strong body ke saath.
    # Swing aakhri 3 candles se purana ho taake khud ko hi break na kare.
    sh = [v for i, v in highs if i < len(cs[-80:]) - 3]
    sl_ = [v for i, v in lows if i < len(cs[-80:]) - 3]
    bos_up = bool(sh and last["c"] > sh[-1] and strong_up)
    bos_dn = bool(sl_ and last["c"] < sl_[-1] and strong_dn)
    # CHoCH: BOS purane trend ke khilaf = character change, reversal ishara.
    choch_up = bos_up and trend == "DOWN"
    choch_dn = bos_dn and trend == "UP"
    return {"labels": labels, "trend": trend, "bos_up": bos_up,
            "bos_dn": bos_dn, "choch_up": choch_up, "choch_dn": choch_dn,
            "swing_highs": highs, "swing_lows": lows,
            "last_swing_high": sh[-1] if sh else None,
            "last_swing_low": sl_[-1] if sl_ else None}


# ---------------- 3. Liquidity ----------------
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


def liquidity(cs, atr_val, supply, demand, asian_hi, asian_lo, pdh=None, pdl=None):
    highs, lows = find_swings(cs[-60:])
    eqh, eql = equal_levels(highs, lows, tol=atr_val * 0.25)
    buy_side = [x for x in [supply, asian_hi, eqh, pdh] if x]  # upar stops + PDH anda
    sell_side = [x for x in [demand, asian_lo, eql, pdl] if x]  # neeche stops + PDL anda
    last = cs[-1]
    body = abs(last["c"] - last["o"])
    # Sweep / stop hunt: wick pool ke paar, band close wapas andar,
    # body simt reversal ki taraf lazmi.
    sweep_up_lvl = max(buy_side) if buy_side else None
    sweep_dn_lvl = min(sell_side) if sell_side else None
    sweep_sell = bool(sweep_up_lvl and last["h"] > sweep_up_lvl
                      and last["c"] < sweep_up_lvl and last["c"] < last["o"]
                      and (last["h"] - max(last["o"], last["c"])) > body * 0.8)
    sweep_buy = bool(sweep_dn_lvl and last["l"] < sweep_dn_lvl
                     and last["c"] > sweep_dn_lvl and last["c"] > last["o"]
                     and (min(last["o"], last["c"]) - last["l"]) > body * 0.8)
    return {"eqh": eqh, "eql": eql, "pdh": pdh, "pdl": pdl, "buy_side": buy_side,
            "sell_side": sell_side, "sweep_sell": sweep_sell,
            "sweep_buy": sweep_buy, "sweep_up_lvl": sweep_up_lvl,
            "sweep_dn_lvl": sweep_dn_lvl, "highs": highs, "lows": lows}


# ---------------- 4. Supply/Demand, OB, FVG ----------------
def find_zones(cs, atr_val):
    """OB/FVG + mitigation (price zone me wapas aaya) + invalidation
    (band close zone ke paar = zone khatam)."""
    bodies = [abs(c["c"] - c["o"]) for c in cs[-25:]]
    avg_body = sum(bodies) / max(len(bodies), 1)
    zones = {"bull_ob": None, "bear_ob": None, "bull_fvg": None, "bear_fvg": None}
    for i in range(2, len(cs)):
        body = cs[i]["c"] - cs[i]["o"]
        big = max(atr_val * 0.7, avg_body * 1.35)
        cand = []
        if body >= big and cs[i - 1]["c"] < cs[i - 1]["o"]:
            cand.append(("bull_ob", (cs[i - 1]["l"], cs[i - 1]["h"])))
        if -body >= big and cs[i - 1]["c"] > cs[i - 1]["o"]:
            cand.append(("bear_ob", (cs[i - 1]["l"], cs[i - 1]["h"])))
        if cs[i]["l"] > cs[i - 2]["h"]:
            cand.append(("bull_fvg", (cs[i - 2]["h"], cs[i]["l"])))
        if cs[i]["h"] < cs[i - 2]["l"]:
            cand.append(("bear_fvg", (cs[i]["h"], cs[i - 2]["l"])))
        for name, z in cand:
            bull = name.startswith("bull")
            invalid = any((cs[j]["c"] < z[0]) if bull else (cs[j]["c"] > z[1])
                          for j in range(i, len(cs)))
            if invalid:
                continue
            mitigated = any(cs[j]["l"] <= z[1] and cs[j]["h"] >= z[0]
                            for j in range(i + 1, len(cs)))
            zones[name] = {"zone": z, "mitigated": mitigated, "born_idx": i}
    return zones


def asian_box(cs):
    # Sirf aaj (aakhri candle wale din) ki 8:00-12:00 candles — purane
    # dinon ki Asian candles milana range ko ghalat bara kar deta tha.
    asian = []
    try:
        today = datetime.fromisoformat(str(cs[-1]["t"])).date()
    except Exception:
        today = None
    for c in cs[-80:]:
        try:
            dt = datetime.fromisoformat(str(c["t"]))
            if 8 <= dt.hour < 12 and (today is None or dt.date() == today):
                asian.append(c)
        except Exception:
            pass
    if len(asian) < 4:
        return None, None
    return max(c["h"] for c in asian), min(c["l"] for c in asian)


def cluster_wall(cs, atr_val, direction, entry):
    """2026-12-31 seekh: qareebi swing cluster (3+ touches) deewar hai."""
    band = atr_val * 0.35
    if direction == "SELL":
        lvls = sorted(c["l"] for c in cs[-12:])
        best = None
        for lv in lvls:
            touches = [x for x in lvls if lv <= x <= lv + band]
            if len(touches) >= 3 and max(touches) < entry:
                best = max(touches)
        return best
    lvls = sorted(c["h"] for c in cs[-12:])
    best = None
    for lv in lvls:
        touches = [x for x in lvls if lv - band <= x <= lv]
        if len(touches) >= 3 and min(touches) > entry:
            cand = min(touches)
            if best is None or cand < best:
                best = cand
    return best


# ---------------- 6. Filter (sab plans par ek jaanch) ----------------
def filter_block(direction, entry, sl, tp1, atr_val, demand, supply,
                 wall, opp_zone, news_ok, atr_gate=ATR_CHAOS,
                 cost_pts=COST_PTS, lot=LOT, raw_risk_pts=None,
                 level=None):
    """Ek bhi jaanch fail = signal nahi. Flip par bhi maafi nahi.
    atr_gate sirf research counterfactual me badalta hai; asal gate
    ATR_CHAOS (9.5) hai. atr_gate=None matlab research model baghair
    gate ke — 11-point cap aur risk controls phir bhi barqarar."""
    if not news_ok:
        return "news shield: news status verify nahi ya high-impact USD news +-30 min (fail-closed)"
    if atr_gate is not None and atr_val > atr_gate:
        return f"CHAOS: ATR {atr_val:.2f} hadd {atr_gate} se upar"
    risk = abs(entry - sl)
    # Raw structural risk alag, final risk alag: raw 11 se zyada ho to
    # stop ko kaat (clip) kar signal nahi banana — permission deny.
    if raw_risk_pts is not None and raw_risk_pts > SL_MAX_PTS:
        return (f"WAIT_FOR_RETEST raw risk: asal structural risk "
                f"{raw_risk_pts:.2f} pts hadd {SL_MAX_PTS} se zyada, "
                f"clip nahi hoga")
    # $15 risk cap alag BINDING check hai, SL points cap se independent:
    # lot ya contract badle to ye check phir bhi signal band karega.
    risk_usd = dollar_risk(entry, sl, lot)
    if risk_usd > RISK_HADD_USD:
        return (f"risk cap: calculated risk ${risk_usd:.2f} hadd "
                f"${RISK_HADD_USD:.0f} se zyada ({risk_note()})")
    if risk > SL_MAX_PTS:
        return f"risk: SL {risk:.2f} pts hadd {SL_MAX_PTS} se zyada"
    # Cost gate: spread/slippage cost signal se pehle hisaab me. TP1
    # faasla cost ke baad bhi risk ke muqable qabil-e-qubool ho.
    if tp1 is not None and cost_pts:
        tp1_dist = abs(tp1 - entry)
        if tp1_dist <= cost_pts * 4:
            return (f"cost gate: TP1 faasla {tp1_dist:.2f} pts cost "
                    f"{cost_pts} pts ke muqable bohat kam")
        net_rr = (tp1_dist - cost_pts) / max(risk, 0.01)
        if net_rr < 1.0:
            return (f"cost gate: cost ke baad net RR {net_rr:.2f} hadd "
                    f"1.0 se kam (cost {cost_pts} pts)")
    if risk < SL_MIN_PTS:
        return f"risk: SL {risk:.2f} pts bohat chhota, noise me katega"
    span = max(supply - demand, 0.01)
    pos = (entry - demand) / span
    if direction == "SELL" and pos < 0.15:
        return f"location: SELL demand kinare par hai (pos {pos:.2f})"
    if direction == "BUY" and pos > 0.85:
        return f"location: BUY supply kinare par hai (pos {pos:.2f})"
    if level is not None and abs(entry - level) > 1.2 * atr_val:
        return (f"stale/chase: entry level {level:.2f} se "
                f"{abs(entry - level):.2f} pts door hai (1.2ATR se zyada)")
    if opp_zone and opp_zone[0] <= entry <= opp_zone[1]:
        return (f"zone: entry mukhalif zone {opp_zone[0]:.2f}-{opp_zone[1]:.2f} "
                f"ke andar hai")
    if wall is not None and tp1 is not None:
        gap = (wall - entry) if direction == "BUY" else (entry - wall)
        if 0 < gap < risk:  # deewar 1R ke andar, TP1 se pehle
            return (f"deewar: entry se {gap:.2f} pts par deewar {wall:.2f} hai, "
                    f"TP1 us ke paar hai")
    return None


def build_trade(direction, entry, sl_anchor, atr_val, magnet, plan, setup,
                score, limit_entry=False, tp1_cap=None, level=None,
                src=None, mode="confirmed", fill_window=4):
    """SL wick/anchor ke peeche, hadd 11 pts; TP1 1.4R/magnet, TP2 2.5R."""
    entry = round(entry, 2)
    raw_risk = round(abs(entry - sl_anchor), 2)  # cap se pehle asal SL faasla
    if direction == "BUY":
        sl = round(min(sl_anchor, entry - SL_MIN_PTS), 2)
        if entry - sl > SL_MAX_PTS:
            sl = round(entry - SL_MAX_PTS, 2)
    else:
        sl = round(max(sl_anchor, entry + SL_MIN_PTS), 2)
        if sl - entry > SL_MAX_PTS:
            sl = round(entry + SL_MAX_PTS, 2)
    risk = round(abs(entry - sl), 2)
    if direction == "BUY":
        tp1 = round(entry + risk * TP1_R, 2)
        if magnet and entry + risk * 0.9 < magnet < tp1:
            tp1 = round(magnet, 2)
        if tp1_cap and entry < tp1_cap < tp1:
            tp1 = round(tp1_cap, 2)
        tp2 = round(entry + risk * TP2_R, 2)
        inval = f"15m band close {sl:.2f} ke neeche"
    else:
        tp1 = round(entry - risk * TP1_R, 2)
        if magnet and tp1 < magnet < entry - risk * 0.9:
            tp1 = round(magnet, 2)
        if tp1_cap and tp1 < tp1_cap < entry:
            tp1 = round(tp1_cap, 2)
        tp2 = round(entry - risk * TP2_R, 2)
        inval = f"15m band close {sl:.2f} ke upar"
    zone_half = round(atr_val * 0.15, 2)
    return {"direction": direction, "plan": plan, "setup": setup,
            "score": min(score, 10), "entry": entry,
            "entry_zone": (round(entry - zone_half, 2), round(entry + zone_half, 2)),
            "sl": sl, "tp1": tp1, "tp2": tp2, "risk_pts": risk,
            "risk_usd": dollar_risk(entry, sl), "risk_cap_usd": RISK_HADD_USD,
            "risk_note": risk_note(), "cost_pts": COST_PTS,
            "raw_risk_pts": raw_risk, "lot": LOT,
            "limit_entry": limit_entry or mode == "aggressive",
            "invalidation": inval,
            "type": {"A": "A_SWEEP", "B": "B_FLIP",
                     "C": "C_RANGE"}.get(plan, plan),
            "mode": mode, "level": round(level, 2) if level else None,
            "src": src, "fill_window_candles": fill_window}


# ---------------- 5. Teen independent plans ----------------
def pdh_pdl(cs):
    """Pichhle calendar din ka high/low — alag liquidity anday."""
    try:
        today = datetime.fromisoformat(str(cs[-1]["t"])).date()
    except Exception:
        return None, None
    prev = []
    for c in cs:
        try:
            if datetime.fromisoformat(str(c["t"])).date() < today:
                prev.append(c)
        except Exception:
            pass
    if not prev:
        return None, None
    try:
        last_day = datetime.fromisoformat(str(prev[-1]["t"])).date()
    except Exception:
        return None, None
    day = [c for c in prev
           if datetime.fromisoformat(str(c["t"])).date() == last_day]
    if not day:
        return None, None
    return max(c["h"] for c in day), min(c["l"] for c in day)

def value_area(cs):
    """Auction Market Theory: pichhle trading din ka Value Area
    (time-at-price, volume data nahi hai is liye volume-profile ka
    daawa nahi). Jan-Nov 2026 test (11 month): VAH rejection
    +76 pts 9/12 month plus, VAL rejection +87 pts, acceptance
    neeche +166, acceptance upar flop -99. December akela bara
    number tha, 11 month me asar chhota magar plus raha. Is liye
    VAH/VAL jaal levels hain, gates wahi purane — force trade nahi."""
    try:
        today = datetime.fromisoformat(str(cs[-1]["t"])).date()
    except Exception:
        return None, None, None
    prev = []
    for c in cs:
        try:
            if datetime.fromisoformat(str(c["t"])).date() < today:
                prev.append(c)
        except Exception:
            pass
    if not prev:
        return None, None, None
    try:
        last_day = datetime.fromisoformat(str(prev[-1]["t"])).date()
    except Exception:
        return None, None, None
    day = [c for c in prev
           if datetime.fromisoformat(str(c["t"])).date() == last_day]
    if len(day) < 20:
        return None, None, None
    lo = min(c["l"] for c in day); hi = max(c["h"] for c in day)
    if hi - lo < 1:
        return None, None, None
    nb = 24; w = (hi - lo) / nb
    bins = {}
    for c in day:
        tp = (c["h"] + c["l"] + c["c"]) / 3
        b = min(nb - 1, int((tp - lo) / w))
        bins[b] = bins.get(b, 0) + 1
    poc_bin = max(bins, key=bins.get)
    total = sum(bins.values()); cnt = bins[poc_bin]
    a = b = poc_bin
    while cnt < 0.7 * total and (a > 0 or b < nb - 1):
        na = bins.get(a - 1, 0); nbv = bins.get(b + 1, 0)
        if nbv >= na and b < nb - 1:
            b += 1; cnt += nbv
        elif a > 0:
            a -= 1; cnt += na
        else:
            break
    return (round(lo + (b + 1) * w, 2), round(lo + a * w, 2),
            round(lo + (poc_bin + 0.5) * w, 2))


def htf_cache_status(now=None, path=None):
    """HTF cache umar: file ho aur 10 minute se purani ho to signal nahi.
    File hi na ho to 'unavailable' record, block nahi (HTF candles se
    code khud bhi nikaalta hai) — ye hadd report me saaf hai."""
    path = path or HTF_CACHE_FILE
    now = now or datetime.now(MUSCAT_TZ)
    try:
        mtime = datetime.fromtimestamp(os.path.getmtime(path), tz=MUSCAT_TZ)
    except Exception:
        return {"ok": True, "age_min": None, "note": "HTF cache file nahi mili"}
    age = (now - mtime).total_seconds() / 60.0
    return {"ok": age <= HTF_CACHE_MAX_MIN, "age_min": round(age, 1),
            "note": f"HTF cache umar {age:.1f} minute"}


def _ctx(cs, news_ok=True, h1_candles=None, atr_gate=ATR_CHAOS):
    atr_val = calc_atr(cs, 14)
    win60 = cs[-61:-1] if len(cs) > 61 else cs[:-1]
    supply = max(c["h"] for c in win60)
    demand = min(c["l"] for c in win60)
    asian_hi, asian_lo = asian_box(cs)
    pdh, pdl = pdh_pdl(cs)
    vah, val, poc = value_area(cs)
    st = structure(cs)
    liq = liquidity(cs, atr_val, supply, demand, asian_hi, asian_lo, pdh, pdl)
    zones = find_zones(cs[-40:], atr_val)
    # H1 bias asal H1 candles se jab data mile; warna M15 se aggregated
    # aur record me saaf note (claim aur implementation ka farq chhupa nahi).
    if h1_candles and len(h1_candles) >= 5:
        h1 = h1_candles
        h1_source = "H1 asal candles"
    else:
        h1 = aggregate(cs, 4)
        h1_source = "H1 aggregated M15 se (asal H1 data nahi mila)"
    h4 = aggregate(cs, 16)
    ema15 = calc_ema([c["c"] for c in cs], 20)
    htf_bull = int(cs[-1]["c"] > ema15)
    if len(h1) >= 5:
        htf_bull += int(h1[-1]["c"] > calc_ema([c["c"] for c in h1], 20))
    if len(h4) >= 5:
        htf_bull += int(h4[-1]["c"] > calc_ema([c["c"] for c in h4], 20))
    return {"atr": atr_val, "supply": supply, "demand": demand,
            "asian_hi": asian_hi, "asian_lo": asian_lo, "pdh": pdh, "pdl": pdl,
            "vah": vah, "val": val, "poc": poc,
            "structure": st, "wait_for_retest": [], "detection": [],
            "liquidity": liq, "zones": zones, "htf_bull": htf_bull,
            "htf_bear": 3 - htf_bull, "news_ok": news_ok, "last": cs[-1],
            "h1_source": h1_source, "h4_source": "H4 aggregated M15 se",
            "atr_gate": atr_gate}


def _walls(ctx, cs, direction, entry):
    """Deewar sirf mazboot level: EQH/EQL, Asian kinara, PDH/PDL,
    swing cluster (opportunity model gate, December test jaisa).
    Supply/demand range kinara aur OB/FVG deewar nahi mane jate."""
    if direction == "BUY":
        cand = [ctx["liquidity"]["eqh"], ctx["asian_hi"], ctx.get("pdh"),
                cluster_wall(cs, ctx["atr"], "BUY", entry)]
        cand = [w for w in cand if w and w > entry]
        return min(cand) if cand else None
    cand = [ctx["liquidity"]["eql"], ctx["asian_lo"], ctx.get("pdl"),
            cluster_wall(cs, ctx["atr"], "SELL", entry)]
    cand = [w for w in cand if w and w < entry]
    return max(cand) if cand else None

def _opp_zone(ctx, direction, entry):
    z = ctx["zones"]
    names = ["bull_ob", "bull_fvg"] if direction == "SELL" else ["bear_ob", "bear_fvg"]
    for n in names:
        if z.get(n) and z[n]["zone"][0] <= entry <= z[n]["zone"][1]:
            return z[n]["zone"]
    return None



def opportunity_kill(ctx, trade, wall):
    """Opportunity model kill score (December test wala): HTF khilaf 2,
    beech location 2, deewar 2, ATR garam 2. Kul 8+ gate, Plan A par
    hadd 2 (fix)."""
    d, entry = trade["direction"], trade["entry"]
    span = max(ctx["supply"] - ctx["demand"], 0.01)
    pos = (entry - ctx["demand"]) / span
    kill = 0
    if (d == "BUY" and ctx["htf_bear"] >= 2) or \
            (d == "SELL" and ctx["htf_bull"] >= 2):
        kill += 2
    if 0.35 < pos < 0.65:
        kill += 2
    # Deewar sirf tab hamla hai jab TP1 se pehle ho (December test
    # wala tareeqa), door wali supply/demand deewar nahi mani jati.
    if wall is not None:
        gap = (wall - entry) if d == "BUY" else (entry - wall)
        if 0 < gap < abs(trade["tp1"] - entry):
            kill += 2
    if ctx["atr"] > 8:
        kill += 2
    return kill, round(pos, 2)


def _finish(ctx, cs, trade):
    """Detection record pehle, permission gates baad me. Har candidate
    record hota hai chahe gate roke ya na roke — miss ghayab nahi."""
    wall = _walls(ctx, cs, trade["direction"], trade["entry"])
    kill, pos = opportunity_kill(ctx, trade, wall)
    trade["kill_model"] = kill
    trade["pos"] = pos
    trade["wall"] = wall
    gates = []
    block = filter_block(trade["direction"], trade["entry"], trade["sl"],
                         trade["tp1"], ctx["atr"], ctx["demand"],
                         ctx["supply"], wall,
                         None,  # opp-zone gate model me nahi
                         ctx["news_ok"],
                         atr_gate=ctx.get("atr_gate", ATR_CHAOS),
                         raw_risk_pts=trade.get("raw_risk_pts"),
                         level=trade.get("level"))
    if block:
        gates.append(block)
    if kill >= 8:
        gates.append(f"KILL_8PLUS kill score {kill}")
    # Plan A fix (2027-01-01): profit trades waisi hi, minus ki ghalti
    # fix. B flip ko nahi chhera, wahi kamaai hai.
    if trade["plan"] == "A":
        if kill > A_KILL_MAX:
            gates.append(f"A_KILL_SAKHT kill {kill} hadd {A_KILL_MAX} se zyada")
        if ctx["atr"] > A_ATR_MAX:
            gates.append(f"A_ATR_GARAM ATR {ctx['atr']:.2f} hadd "
                         f"{A_ATR_MAX} se upar, reversal nahi")
        if pos < A_POS_MIN:
            gates.append(f"A_POS_DEEP pos {pos:.2f} hadd {A_POS_MIN} se "
                         f"neeche, location/momentum khilaf")
    ctx.setdefault("detection", []).append({
        "plan": trade["plan"], "type": trade.get("type"),
        "direction": trade["direction"], "mode": trade.get("mode"),
        "level": trade.get("level"), "src": trade.get("src"),
        "entry": trade["entry"], "sl": trade["sl"], "tp1": trade["tp1"],
        "tp2": trade["tp2"], "score": trade["score"],
        "raw_risk_pts": trade.get("raw_risk_pts"),
        "risk_pts": trade["risk_pts"], "kill": kill, "pos": pos,
        "atr": round(ctx["atr"], 2), "permitted": not gates,
        "gates": gates, "setup": trade["setup"]})
    if gates:
        return None, "; ".join(gates)
    return trade, None


def _jaal_levels(ctx):
    """Liquidity levels priority ke saath: PDH/PDL 4, EQH/EQL 3,
    Asian 2, supply/demand/swing 1. (price, kind, src, priority)"""
    liq = ctx["liquidity"]
    raw = [(ctx.get("pdh"), "high", "PDH", 4),
           (ctx.get("pdl"), "low", "PDL", 4),
           (liq["eqh"], "high", "EQH", 3), (liq["eql"], "low", "EQL", 3),
           (ctx.get("vah"), "high", "VAH", 3),
           (ctx.get("val"), "low", "VAL", 3),
           (ctx["asian_hi"], "high", "AsianHigh", 2),
           (ctx["asian_lo"], "low", "AsianLow", 2),
           (ctx["supply"], "high", "Range60High", 1),
           (ctx["demand"], "low", "Range60Low", 1)]
    raw += [(v, "high", "swing", 1) for _, v in liq["highs"][-8:]]
    raw += [(v, "low", "swing", 1) for _, v in liq["lows"][-8:]]
    out = []
    for lvl, kind, src, pr in sorted(
            [r for r in raw if r[0]], key=lambda x: -x[3]):
        if not any(k == kind and abs(p0 - lvl) <= 0.5
                   for p0, k, _, _ in out):
            out.append((lvl, kind, src, pr))
    return out


def plan_a(ctx, cs):
    """Plan A sweep reversal: pichhli candle wick level paar + band
    close andar, aakhri candle displacement strong close palat simt.
    Dual entry: aggressive body-darmiyan limit, confirmed band close.
    Akeli sweep entry nahi."""
    atr_val = ctx["atr"]
    s_c, c = cs[-2], cs[-1]
    rng = max(c["h"] - c["l"], 0.01)
    body = abs(c["c"] - c["o"])
    cands = []
    for lvl, kind, src, pr in _jaal_levels(ctx):
        if kind == "high" and s_c["h"] > lvl + 0.05 and s_c["c"] < lvl:
            if c["c"] < c["o"] and body / rng >= 0.5 \
                    and rng >= 0.55 * atr_val and c["c"] < s_c["c"]:
                sc = 5 + pr + body / rng + (1 if ctx["htf_bear"] >= 2 else 0)
                anchor = max(s_c["h"], c["h"]) + 0.3 * atr_val
                setup = (f"{src} {lvl:.2f} sweep + displacement neeche "
                         f"(sweep reversal)")
                cands.append(build_trade(
                    "SELL", (c["o"] + c["c"]) / 2, anchor, atr_val,
                    ctx["liquidity"]["eql"], "A", setup, sc,
                    level=lvl, src=src, mode="aggressive", fill_window=4))
                cands.append(build_trade(
                    "SELL", c["c"], anchor, atr_val,
                    ctx["liquidity"]["eql"], "A", setup + " close", sc,
                    level=lvl, src=src, mode="confirmed"))
        if kind == "low" and s_c["l"] < lvl - 0.05 and s_c["c"] > lvl:
            if c["c"] > c["o"] and body / rng >= 0.5 \
                    and rng >= 0.55 * atr_val and c["c"] > s_c["c"]:
                sc = 5 + pr + body / rng + (1 if ctx["htf_bull"] >= 2 else 0)
                anchor = min(s_c["l"], c["l"]) - 0.3 * atr_val
                setup = (f"{src} {lvl:.2f} sweep + displacement upar "
                         f"(sweep reversal)")
                cands.append(build_trade(
                    "BUY", (c["o"] + c["c"]) / 2, anchor, atr_val,
                    ctx["liquidity"]["eqh"], "A", setup, sc,
                    level=lvl, src=src, mode="aggressive", fill_window=4))
                cands.append(build_trade(
                    "BUY", c["c"], anchor, atr_val,
                    ctx["liquidity"]["eqh"], "A", setup + " close", sc,
                    level=lvl, src=src, mode="confirmed"))
    return _pick(ctx, cs, cands)


def _flip(cs, levels, want, atr_val):
    """Breakout strong close paar, phir 20 candles andar retest
    rejection. Retest body simt lazmi. levels: (price, src, pr)."""
    cur = cs[-1]
    crng = max(cur["h"] - cur["l"], 0.01)
    for lvl, src, pr in levels:
        if not lvl:
            continue
        for back in range(2, min(21, len(cs))):
            br = cs[-back]
            bbody = abs(br["c"] - br["o"])
            brng = max(br["h"] - br["l"], 0.01)
            strong = bbody >= atr_val * 0.45 and bbody / brng >= 0.5
            if want == "SELL":
                broke = br["c"] < lvl and br["o"] > lvl and strong
                retest = (cur["h"] >= lvl - atr_val * 0.15
                          and cur["h"] <= lvl + atr_val * 0.6
                          and cur["c"] < lvl
                          and cur["c"] >= lvl - atr_val * 0.5
                          and cur["c"] < cur["o"]
                          and (cur["h"] - max(cur["o"], cur["c"]))
                          >= crng * 0.4)
            else:
                broke = br["c"] > lvl and br["o"] < lvl and strong
                retest = (cur["l"] <= lvl + atr_val * 0.15
                          and cur["l"] >= lvl - atr_val * 0.6
                          and cur["c"] > lvl
                          and cur["c"] <= lvl + atr_val * 0.5
                          and cur["c"] > cur["o"]
                          and (min(cur["o"], cur["c"]) - cur["l"])
                          >= crng * 0.4)
            if broke and retest:
                return lvl, src, pr
    return None


def plan_b(ctx, cs):
    """Plan B flip continuation, dual entry: aggressive pre-mapped
    limit flip level par (fresh strong close paar, fill window 20
    candles), confirmed retest rejection band close. Chase nahi."""
    last, atr_val = ctx["last"], ctx["atr"]
    levels = _jaal_levels(ctx)
    highs = [(p, src, pr) for p, k, src, pr in levels if k == "high"]
    lows = [(p, src, pr) for p, k, src, pr in levels if k == "low"]
    cands = []
    body = abs(last["c"] - last["o"])
    rng = max(last["h"] - last["l"], 0.01)
    # Aggressive: fresh flip strong body close level paar
    if body / rng >= 0.5 and rng >= 0.8 * atr_val:
        for lvl, src, pr in highs:
            if last["o"] < lvl < last["c"]:
                sc = 5 + pr + body / rng + (1 if ctx["htf_bull"] >= 2 else 0)
                cands.append(build_trade(
                    "BUY", lvl + 0.1, last["l"] - 0.3 * atr_val, atr_val,
                    ctx["liquidity"]["eqh"], "B",
                    f"{src} {lvl:.2f} flip strong close paar, limit entry "
                    f"level par (pre-mapped jaal)", sc,
                    level=lvl, src=src, mode="aggressive", fill_window=20))
        for lvl, src, pr in lows:
            if last["o"] > lvl > last["c"]:
                sc = 5 + pr + body / rng + (1 if ctx["htf_bear"] >= 2 else 0)
                cands.append(build_trade(
                    "SELL", lvl - 0.1, last["h"] + 0.3 * atr_val, atr_val,
                    ctx["liquidity"]["eql"], "B",
                    f"{src} {lvl:.2f} flip strong close neeche, limit "
                    f"entry level par (pre-mapped jaal)", sc,
                    level=lvl, src=src, mode="aggressive", fill_window=20))
    # Confirmed: flip retest rejection
    fb = _flip(cs, highs, "BUY", atr_val)
    if fb:
        lvl, src, pr = fb
        sc = 5 + pr + body / rng + (1 if ctx["htf_bull"] >= 2 else 0)
        cands.append(build_trade(
            "BUY", last["c"], min(last["l"], lvl) - 0.3 * atr_val,
            atr_val, ctx["liquidity"]["eqh"], "B",
            f"{src} {lvl:.2f} flip retest rejection band close", sc,
            level=lvl, src=src, mode="confirmed"))
    fs = _flip(cs, lows, "SELL", atr_val)
    if fs:
        lvl, src, pr = fs
        sc = 5 + pr + body / rng + (1 if ctx["htf_bear"] >= 2 else 0)
        cands.append(build_trade(
            "SELL", last["c"], max(last["h"], lvl) + 0.3 * atr_val,
            atr_val, ctx["liquidity"]["eql"], "B",
            f"{src} {lvl:.2f} flip retest rejection band close", sc,
            level=lvl, src=src, mode="confirmed"))
    return _pick(ctx, cs, cands)


def plan_c(ctx, cs, now_dt):
    """Plan C Asian range kinara: sirf 8:00-12:00, range width
    3xATR+, kinara rejection wick ke saath, TP1 range mid.
    Range toote to C band, B on."""
    if now_dt is None or not (8 <= now_dt.hour < 12):
        return None, "Plan C: Asia session (8:00-12:00) ke bahar", []
    hi, lo = ctx["asian_hi"], ctx["asian_lo"]
    if not hi or not lo:
        return None, "Plan C: Asian range abhi bana nahi", []
    atr_val, last = ctx["atr"], ctx["last"]
    if hi - lo < 3 * atr_val:
        return None, f"Plan C: range width {hi - lo:.2f} pts 3xATR se kam", []
    rng = max(last["h"] - last["l"], 0.01)
    mid = (hi + lo) / 2
    cands = []
    if last["l"] <= lo + 0.2 * atr_val and last["c"] > lo \
            and last["c"] > last["o"] \
            and (min(last["o"], last["c"]) - last["l"]) >= 0.4 * rng:
        cands.append(build_trade(
            "BUY", last["c"], last["l"] - 0.3 * atr_val, atr_val, None,
            "C", f"Asian range neeche kinara {lo:.2f} rejection", 7,
            tp1_cap=mid, level=lo, src="AsianLow", mode="confirmed"))
    if last["h"] >= hi - 0.2 * atr_val and last["c"] < hi \
            and last["c"] < last["o"] \
            and (last["h"] - max(last["o"], last["c"])) >= 0.4 * rng:
        cands.append(build_trade(
            "SELL", last["c"], last["h"] + 0.3 * atr_val, atr_val, None,
            "C", f"Asian range upar kinara {hi:.2f} rejection", 7,
            tp1_cap=mid, level=hi, src="AsianHigh", mode="confirmed"))
    return _pick(ctx, cs, cands)


def _pick(ctx, cs, cands):
    """Plan ke candidates detection record + gates se guzaro. Return
    (behtareen passed, block wajah, saare passed) — arbitration
    analyze_market me hoti hai."""
    blocks, passed, seen = [], [], []
    for t in sorted(cands, key=lambda x: -x["score"]):
        # Qareebi duplicate level candidate dobara record nahi
        if any(u["plan"] == t["plan"] and u["direction"] == t["direction"]
               and u.get("mode") == t.get("mode")
               and t.get("level") and u.get("level")
               and abs(u["level"] - t["level"]) <= 2 for u in seen):
            continue
        seen.append(t)
        trade, block = _finish(ctx, cs, t)
        if trade:
            passed.append(trade)
        else:
            blocks.append(f"Plan {t['plan']} {t['direction']} "
                          f"({t.get('mode')}): {block}")
            if t["score"] >= 7 and t.get("raw_risk_pts", 0) > SL_MAX_PTS:
                ctx.setdefault("wait_for_retest", []).append({
                    "state": "WAIT_FOR_RETEST", "plan": t["plan"],
                    "direction": t["direction"], "entry": t["entry"],
                    "raw_risk_pts": t["raw_risk_pts"], "score": t["score"],
                    "setup": t["setup"],
                    "shart": "retest par entry level ke qareeb aaye aur "
                             "SL hadd 11 pts ke andar ho tab hi dobara jaanch"})
    if passed:
        return passed[0], None, passed
    return None, ("; ".join(blocks) if blocks else None), []

# ---------------- Research candidates (alag ledger, mix nahi) ----------------
def _research_trade(direction, entry, sl_anchor, atr_val, magnet, ledger,
                    setup, score):
    t = build_trade(direction, entry, sl_anchor, atr_val, magnet,
                    ledger, setup, score)
    t["ledger"] = ledger
    t["actionable"] = False
    t["research_only"] = True
    return t


def m5_research_candidate(m5, ctx):
    """M5 research entry trigger — ALAG ledger, asal M15 signal se mix
    nahi, actionable nahi. Shart: aakhri band M5 displacement body ke
    saath pichhli 12 M5 swing ke paar band ho, simt HTF se takraye nahi."""
    if not m5 or len(m5) < 30:
        return None
    last = m5[-1]
    body = abs(last["c"] - last["o"])
    rng = max(last["h"] - last["l"], 0.01)
    if body / rng < 0.6 or body < ctx["atr"] * 0.35:
        return None
    prior = m5[-13:-1]
    hi, lo = max(c["h"] for c in prior), min(c["l"] for c in prior)
    if last["c"] > hi and last["c"] > last["o"] and ctx["htf_bull"] >= 2:
        t = _research_trade("BUY", last["c"], lo - ctx["atr"] * 0.2,
                            ctx["atr"], ctx["liquidity"]["eqh"],
                            "M5_RESEARCH",
                            f"M5 displacement close {hi:.2f} paar (research)",
                            7)
    elif last["c"] < lo and last["c"] < last["o"] and ctx["htf_bear"] >= 2:
        t = _research_trade("SELL", last["c"], hi + ctx["atr"] * 0.2,
                            ctx["atr"], ctx["liquidity"]["eql"],
                            "M5_RESEARCH",
                            f"M5 displacement close {lo:.2f} neeche (research)",
                            7)
    else:
        return None
    if t["raw_risk_pts"] > SL_MAX_PTS or t["risk_usd"] > RISK_HADD_USD:
        return None
    return t


def continuation_research_candidate(ctx, cs):
    """Sweep+continuation candidate — ALAG research ledger, asal plans
    se mix nahi. Sweep lazmi nahi: HTF + structure trend ke saath
    displacement continuation, location law phir bhi lazmi."""
    st, last, atr_val = ctx["structure"], ctx["last"], ctx["atr"]
    body = abs(last["c"] - last["o"])
    rng = max(last["h"] - last["l"], 0.01)
    if body < atr_val * 0.5 or body / rng < 0.55:
        return None
    span = max(ctx["supply"] - ctx["demand"], 0.01)
    pos = (last["c"] - ctx["demand"]) / span
    t = None
    if st["trend"] == "UP" and ctx["htf_bull"] >= 2 and last["c"] > last["o"] \
            and pos <= 0.65 and not ctx["liquidity"]["sweep_buy"]:
        anchor = st["last_swing_low"] or last["l"]
        t = _research_trade("BUY", last["c"], min(last["l"], anchor) - atr_val * 0.3,
                            atr_val, ctx["liquidity"]["eqh"],
                            "CONTINUATION_RESEARCH",
                            "trend continuation displacement, sweep baghair (research)",
                            7)
    elif st["trend"] == "DOWN" and ctx["htf_bear"] >= 2 and last["c"] < last["o"] \
            and pos >= 0.35 and not ctx["liquidity"]["sweep_sell"]:
        anchor = st["last_swing_high"] or last["h"]
        t = _research_trade("SELL", last["c"], max(last["h"], anchor) + atr_val * 0.3,
                            atr_val, ctx["liquidity"]["eql"],
                            "CONTINUATION_RESEARCH",
                            "trend continuation displacement, sweep baghair (research)",
                            7)
    if t is None or t["raw_risk_pts"] > SL_MAX_PTS \
            or t["risk_usd"] > RISK_HADD_USD:
        return None
    return t


# ---------------- Jaal map / simt / kill / audit records ----------------
def jaal_map(ctx):
    """Jaal map pin + do-tarfa jaal: har level par sweep=reversal aur
    strong close=flip, dono Entry/SL/TP pehle naap kar record."""
    atr_val = ctx["atr"]
    levels = []
    raw = [("PDH", ctx.get("pdh")), ("PDL", ctx.get("pdl")),
           ("supply", ctx["supply"]), ("demand", ctx["demand"]),
           ("EQH", ctx["liquidity"]["eqh"]), ("EQL", ctx["liquidity"]["eql"]),
           ("Asian high", ctx["asian_hi"]), ("Asian low", ctx["asian_lo"]),
           ("VAH", ctx.get("vah")), ("VAL", ctx.get("val"))]
    seen = set()
    for name, lvl in raw:
        if not lvl or round(lvl, 2) in seen:
            continue
        seen.add(round(lvl, 2))
        risk = round(min(max(atr_val * 0.8, SL_MIN_PTS), SL_MAX_PTS), 2)
        levels.append({
            "level_name": name, "level": round(lvl, 2),
            "sweep_reversal": {
                "shart": f"wick {lvl:.2f} paar + band close andar + agli "
                         f"candle displacement",
                "entry_tayyar": round(lvl, 2),
                "sl_tayyar": round(lvl + risk, 2) if name in
                ("PDH", "supply", "EQH", "Asian high", "VAH") else round(lvl - risk, 2),
                "tp1_tayyar": round(lvl - risk * TP1_R, 2) if name in
                ("PDH", "supply", "EQH", "Asian high", "VAH") else round(lvl + risk * TP1_R, 2)},
            "strong_close_flip": {
                "shart": f"strong body band close {lvl:.2f} paar + 20 candles "
                         f"andar retest rejection, chase nahi",
                "entry_tayyar": round(lvl, 2),
                "sl_tayyar": round(lvl - risk, 2) if name in
                ("PDH", "supply", "EQH", "Asian high", "VAH") else round(lvl + risk, 2),
                "tp1_tayyar": round(lvl + risk * TP1_R, 2) if name in
                ("PDH", "supply", "EQH", "Asian high", "VAH") else round(lvl - risk * TP1_R, 2)}})
    return levels


def wyckoff_reading(ctx, cs):
    """Wyckoff market-state reading. Jan-Nov 2026 hisaab (11 month,
    4h horizon): Upthrust N=162 win 54.9% avg +4.40 pts, 9/12 month
    plus; Distribution breakout down N=34 win 64.7% avg +9.54,
    9/12 plus. Spring flop -478 pts, Accumulation breakout flop
    -105. Matlab 2026 me sell-side Wyckoff chala, buy-side nahi —
    ye ek saal ka hisaab hai, hamesha ka qanoon nahi. Reading
    record/report ke liye hai, trade permission gates se hi hogi."""
    if len(cs) < 90:
        return {"state": None}
    r = cs[-1]; a = max(ctx["atr"], 0.01)
    prior = cs[-41:-1]
    rhi = max(c["h"] for c in prior); rlo = min(c["l"] for c in prior)
    width = rhi - rlo
    body = abs(r["c"] - r["o"]); rng = max(r["h"] - r["l"], 0.01)
    trend_before = cs[-41]["c"] - cs[-81]["c"]
    state = None
    if width >= 3 * a and r["h"] > rhi and r["c"] < rhi and r["c"] < r["o"]:
        state = "UPTHRUST (range high sweep, sell-side Wyckoff)"
    elif trend_before > 2 * a and width <= 6 * a and r["c"] < rlo \
            and body >= 0.5 * rng and body >= 0.8 * a:
        state = "DISTRIBUTION breakout down (sell-side Wyckoff)"
    elif width >= 3 * a and r["l"] < rlo and r["c"] > rlo and r["c"] > r["o"]:
        state = "SPRING (range low sweep, buy-side — 2026 hisaab flop, extra saboot)"
    elif trend_before < -2 * a and width <= 6 * a and r["c"] > rhi \
            and body >= 0.5 * rng and body >= 0.8 * a:
        state = "ACCUMULATION breakout up (buy-side — 2026 hisaab flop, extra saboot)"
    return {"state": state, "range40": [round(rlo, 2), round(rhi, 2)],
            "note": "Jan-Nov 2026: sell-side Wyckoff plus, buy-side flop; "
                    "ek saal ka hisaab, qanoon nahi"}


def candle_simt(ctx, cs):
    """Agli candle BUY/SELL simt + wajah + ghalat hadd (record ke liye)."""
    st, last = ctx["structure"], cs[-1]
    bull_pts = ctx["htf_bull"] + int(st["trend"] == "UP") + int(last["c"] > last["o"])
    bear_pts = ctx["htf_bear"] + int(st["trend"] == "DOWN") + int(last["c"] < last["o"])
    if bull_pts >= bear_pts:
        hadd = st["last_swing_low"] or ctx["demand"]
        return {"simt": "BUY",
                "wajah": f"HTF bull {ctx['htf_bull']}/3, structure {st['trend']}",
                "ghalat_hadd": round(hadd, 2),
                "ghalat_shart": f"{hadd:.2f} ke neeche strong band close"}
    hadd = st["last_swing_high"] or ctx["supply"]
    return {"simt": "SELL",
            "wajah": f"HTF bear {ctx['htf_bear']}/3, structure {st['trend']}",
            "ghalat_hadd": round(hadd, 2),
            "ghalat_shart": f"{hadd:.2f} ke upar strong band close"}


def compression_reading(ctx, cs):
    """Still/compression market ki reading (Ali bhai hukum 2027-01-01):
    market still ho tab bhi faisla — compression pehchano, liquidity
    dono taraf naapo, breakout dono rukh jaal pehle tay, simt
    judgement chances ke saath. Chances hisaab se hain, daawa nahi:
    Pre-move replay Jan-Nov 2026 (13,304 judgements, 4h horizon):
    compression ke baghair asal still sirf ~0.5% tha, purana still
    chance 15-35 bohat zyada tha; compression (112 cases, holiday
    clusters) me still 100% raha. Is liye still chance calibration
    theek ki: compression me 60-80, warna 5. Simt accuracy 50.9%
    coin-flip ke qareeb hai, simt chance 45 se upar nahi jata."""
    last = cs[-1]
    price = last["c"]
    win16, win32 = cs[-16:], cs[-32:]
    hi16 = max(c["h"] for c in win16)
    lo16 = min(c["l"] for c in win16)
    width16 = hi16 - lo16
    avg_body = sum(abs(c["c"] - c["o"]) for c in win32) / len(win32)
    atr_val = max(ctx["atr"], 0.01)
    # Compression: 16-candle width chhoti ya ATR gir gaya ho
    is_compression = width16 <= 6.0 or atr_val <= 1.0
    # Liquidity dono taraf: qareebi level upar / neeche
    liq = ctx["liquidity"]
    above = [x for x in (liq.get("eqh"), ctx["supply"], ctx.get("pdh"),
                         ctx.get("asian_hi")) if x and x > price]
    below = [x for x in (liq.get("eql"), ctx["demand"], ctx.get("pdl"),
                         ctx.get("asian_lo")) if x and x < price]
    liq_up = round(min(above), 2) if above else None
    liq_dn = round(max(below), 2) if below else None
    # Simt points: HTF, structure trend, labels LH/HL, position
    st = ctx["structure"]
    labels = st.get("labels") or []
    up_pts = ctx["htf_bull"] + (2 if st["trend"] == "UP" else 0) \
        + labels.count("HL") + labels.count("HH")
    dn_pts = ctx["htf_bear"] + (2 if st["trend"] == "DOWN" else 0) \
        + labels.count("LH") + labels.count("LL")
    span = max(ctx["supply"] - ctx["demand"], 0.01)
    pos = (price - ctx["demand"]) / span
    if pos < 0.35:
        up_pts += 1  # demand ke paas, neeche jagah kam
    elif pos > 0.65:
        dn_pts += 1  # supply ke paas, upar jagah kam
    # Still chance: width jitni chhoti, still utna zyada (35-65)
    still = int(min(80, max(60, 85 - width16 * 4))) if is_compression else 5
    rest = 100 - still
    tot = max(up_pts + dn_pts, 1)
    # Simt split naram rakho: December still episodes me simt
    # coin-flip ke qareeb thi, points sirf halka jhukao den
    share = 0.5 + 0.3 * (up_pts - dn_pts) / tot
    up_ch = int(round(rest * share))
    if is_compression:
        # compression me simt coin-flip ke qareeb hai (replay hisaab),
        # simt chance cap 45, baqi still me
        up_ch = min(max(up_ch, 5), 45)
        dn_ch = rest - up_ch
        if dn_ch > 45:
            still += dn_ch - 45
            dn_ch = 45
    else:
        up_ch = min(max(up_ch, 10), rest - 10)
        dn_ch = rest - up_ch
    simt = "BUY" if up_ch >= dn_ch else "SELL"
    risk = round(min(max(atr_val * 0.8, SL_MIN_PTS), SL_MAX_PTS), 2)
    return {
        "is_compression": bool(is_compression),
        "width16_pts": round(width16, 2),
        "range16": [round(lo16, 2), round(hi16, 2)],
        "avg_body32": round(avg_body, 3),
        "atr": round(atr_val, 2),
        "liquidity_upar": liq_up, "liquidity_neeche": liq_dn,
        "chances": {"upar": up_ch, "neeche": dn_ch, "still": still},
        "simt_judgement": simt,
        "ghalat_hadd": liq_dn if simt == "BUY" else liq_up,
        "trigger_upar": (f"{liq_up} paar strong body band close + retest "
                         f"rejection par BUY flip tayyar; sweep + displacement "
                         f"neeche aaye to SELL reversal"
                         if liq_up else None),
        "trigger_neeche": (f"{liq_dn} ke neeche strong body band close + "
                           f"retest rejection par SELL flip tayyar; sweep + "
                           f"displacement upar aaye to BUY reversal"
                           if liq_dn else None),
        "jaal_upar": ({"entry": liq_up, "sl": round(liq_up - risk, 2),
                       "tp1": round(liq_up + risk * TP1_R, 2)}
                      if liq_up else None),
        "jaal_neeche": ({"entry": liq_dn, "sl": round(liq_dn + risk, 2),
                         "tp1": round(liq_dn - risk * TP1_R, 2)}
                        if liq_dn else None),
        "note": "chances hisaab se, guarantee nahi; trigger se pehle "
                "chase nahi, dono rukh jaal tayyar",
    }



def pre_move_reading(ctx, cs):
    """Causal pre-move pressure read (Ali bhai hukum 2027-01-01):
    har candle close par sirf us waqt tak ki candles se judgement,
    chances ke saath, record ke liye taake baad me MFE/MAE audit ho.
    Jan-Nov 2026 replay hisaab (13,304 judgements, 4h horizon):
    compression simt accuracy 50.9% sab se behtar, candle simt 50.3%,
    combined vote 50.1% — vote jorna flop raha, is liye judgement
    compression/liquidity simt hai, candle simt sirf record.
    Wyckoff sell-side (Upthrust/Distribution) simt 54-55% sahi,
    buy-side (Spring/Accumulation) 41-42% flop — warning record.
    Dual entry: aggressive retest limit +213 pts cost ke baad
    (492 filled, 6/11 month plus), confirmed rejection-close entry
    -135 pts flop — aggressive live, confirmed kagaz record hi
    rahega. Level touch par pehle se limit (supply par BUY) sakht
    flop tha, kabhi nahi. Ye reading permission nahi deti, gates
    wahi purane hain."""
    comp = compression_reading(ctx, cs)
    wy = wyckoff_reading(ctx, cs)
    wst = wy.get("state") or ""
    warning = None
    if wst.startswith(("UPTHRUST", "DISTRIBUTION")):
        warning = "Wyckoff sell-side state, BUY par extra saboot"
    elif wst.startswith(("SPRING", "ACCUMULATION")):
        warning = "Wyckoff buy-side state 2026 me flop, extra saboot"
    return {"judgement": comp["simt_judgement"],
            "chances": comp["chances"],
            "is_compression": comp["is_compression"],
            "liquidity_upar": comp["liquidity_upar"],
            "liquidity_neeche": comp["liquidity_neeche"],
            "ghalat_hadd": comp["ghalat_hadd"],
            "wyckoff_state": wy.get("state"), "warning": warning,
            "va_position": ("above_vah" if ctx.get("vah") and cs[-1]["c"] > ctx["vah"]
                            else "below_val" if ctx.get("val") and cs[-1]["c"] < ctx["val"]
                            else "inside_va" if ctx.get("vah") else None),
            "audit_note": "judgement record hai; outcome MFE/MAE baad me "
                          "audit hoga, future data judgement me nahi"}

def kill_check(ctx, trade):
    """Halki kill jaanch: 6 hamlay, har 0-3. Koi 3 ya kul 8+ = KILL
    (signal nahi), 4-7 WAIT (warning record), 0-3 SURVIVED."""
    d, entry = trade["direction"], trade["entry"]
    span = max(ctx["supply"] - ctx["demand"], 0.01)
    pos = (entry - ctx["demand"]) / span
    wall = trade.get("wall")
    gap = None
    if wall is not None:
        gap = (wall - entry) if d == "BUY" else (entry - wall)
    attacks = {
        "htf_khilaf": 2 if (ctx["htf_bull"] == 0 if d == "BUY"
                            else ctx["htf_bear"] == 0) else
                      (1 if (ctx["htf_bull"] < 2 if d == "BUY"
                             else ctx["htf_bear"] < 2) else 0),
        "location_kinara": 2 if (pos > 0.8 if d == "BUY" else pos < 0.2) else
                           (1 if (pos > 0.65 if d == "BUY" else pos < 0.35) else 0),
        "deewar_qareeb": 3 if (gap is not None and 0 < gap < 0.5 * ctx["atr"]) else
                         (1 if (gap is not None and 0 < gap < ctx["atr"]) else 0),
        "atr_tez": 2 if ctx["atr"] > 7.5 else (1 if ctx["atr"] > 6 else 0),
        "structure_khilaf": 2 if ctx["structure"]["trend"] ==
                            ("DOWN" if d == "BUY" else "UP") else 0,
        "score_kam": 1 if trade["score"] < 8 else 0,
    }
    total = sum(attacks.values())
    verdict = ("KILL" if (max(attacks.values()) >= 3 or total >= 8)
               else "WAIT" if total >= 4 else "SURVIVED")
    return {"attacks": attacks, "total": total, "verdict": verdict}


def missed_move_audit(cs, direction, reason, captured_pips=None):
    """Din ki bari harkat vs pakra kitna + miss wajah record."""
    try:
        today = datetime.fromisoformat(str(cs[-1]["t"])).date()
        day = [c for c in cs
               if datetime.fromisoformat(str(c["t"])).date() == today]
    except Exception:
        day = cs[-32:]
    if not day:
        day = cs[-1:]
    hi, lo = max(c["h"] for c in day), min(c["l"] for c in day)
    return {"date": str(day[-1].get("t", ""))[:10],
            "day_range_pips": round((hi - lo) * 10, 1),
            "day_high": round(hi, 2), "day_low": round(lo, 2),
            "captured_pips": captured_pips,
            "signal_direction": direction,
            "miss_wajah": reason if direction == "NO TRADE" else None}


def no_fill_audit(trade, future_candles):
    """Limit entry fill na ho to record: touch hua, target gaya, ya
    invalidation hit hui — cancel sahi tha ya nahi."""
    entry = trade["entry"]
    touched = any(c["l"] <= entry <= c["h"] for c in future_candles)
    if trade["direction"] == "BUY":
        target_gaya = any(c["h"] >= trade["tp1"] for c in future_candles)
        inval = any(c["l"] <= trade["sl"] for c in future_candles)
    else:
        target_gaya = any(c["l"] <= trade["tp1"] for c in future_candles)
        inval = any(c["h"] >= trade["sl"] for c in future_candles)
    return {"outcome": "NO_FILL", "plan": trade["plan"],
            "direction": trade["direction"], "entry": entry,
            "level_touch_hua": touched, "fill_baghair_target_gaya": target_gaya,
            "invalidation_hit": inval,
            "cancel_sahi": bool(inval and not target_gaya)}


def analyze_market(cs, now_dt=None, news_ok=True, news_note="",
                   htf_cache_ok=True, htf_cache_note="", m5=None,
                   h1_candles=None, news_status=None, research_mode=False,
                   atr_gate=ATR_CHAOS, used_jaal=None):
    """Opportunity model: detection record pehle, permission gates
    baad me. Arbitration: multiple permitted candidates aayen to
    NO_TRADE takrao nahi — aggressive ledger me behtareen score chuna
    jata hai, baqi arbitrated-out record. Confirmed ledger kagaz
    record alag rehta hai."""
    if len(cs) < 80:
        return {"direction": "NO TRADE", "reason": "candle data kam hai",
                "plans": {}}
    # News status: verify na ho to fail-closed. research_mode me
    # candidate record ho sakta hai magar actionable signal nahi banta
    # (RESEARCH_ONLY). Historical replay isi mode me chalta hai kyunke
    # purani news status verify nahi ho sakti.
    if news_status is None:
        news_status = "VERIFIED_CLEAR" if news_ok else "UNVERIFIED"
    news_verified = news_status == "VERIFIED_CLEAR"
    ctx = _ctx(cs, news_ok=news_ok or research_mode,
               h1_candles=h1_candles, atr_gate=atr_gate)
    if now_dt is None:
        try:
            now_dt = datetime.fromisoformat(str(cs[-1]["t"]))
        except Exception:
            now_dt = datetime.now(MUSCAT_TZ)
    results = {}
    passed_all = []
    for name, fn in (("A", lambda: plan_a(ctx, cs)),
                     ("B", lambda: plan_b(ctx, cs)),
                     ("C", lambda: plan_c(ctx, cs, now_dt))):
        trade, block, passed = fn()
        results[name] = {"trade": trade, "block": block}
        passed_all.extend(passed)
    base = {"atr": round(ctx["atr"], 2), "structure": {
                "labels": ctx["structure"]["labels"],
                "trend": ctx["structure"]["trend"],
                "bos_up": ctx["structure"]["bos_up"],
                "bos_dn": ctx["structure"]["bos_dn"],
                "choch_up": ctx["structure"]["choch_up"],
                "choch_dn": ctx["structure"]["choch_dn"]},
            "liquidity": {"eqh": ctx["liquidity"]["eqh"],
                          "eql": ctx["liquidity"]["eql"]},
            "supply": round(ctx["supply"], 2), "demand": round(ctx["demand"], 2),
            "htf_bull": ctx["htf_bull"], "htf_bear": ctx["htf_bear"],
            "pdh": ctx.get("pdh"), "pdl": ctx.get("pdl"),
            "vah": ctx.get("vah"), "val": ctx.get("val"), "poc": ctx.get("poc"),
            "jaal_map": jaal_map(ctx), "candle_simt": candle_simt(ctx, cs),
            "wyckoff": wyckoff_reading(ctx, cs),
            "compression": compression_reading(ctx, cs),
            "pre_move": pre_move_reading(ctx, cs),
            "wait_for_retest": ctx.get("wait_for_retest", []),
            "htf_cache_note": htf_cache_note,
            "m5_trend": (structure(m5)["trend"] if m5 and len(m5) >= 30 else None),
            "news_note": news_note, "news_status": news_status,
            "research_only": bool(research_mode or not news_verified),
            "actionable": bool(news_verified and not research_mode),
            "h1_source": ctx.get("h1_source"), "h4_source": ctx.get("h4_source"),
            "atr_gate": atr_gate, "cost_pts": COST_PTS,
            "risk_note": risk_note(),
            "research_ledgers": {
                "M5_RESEARCH": m5_research_candidate(m5, ctx),
                "CONTINUATION_RESEARCH": continuation_research_candidate(ctx, cs)},
            "detection": ctx.get("detection", []),
            "detection_count": len(ctx.get("detection", [])),
            "permitted_count": sum(1 for d in ctx.get("detection", [])
                                   if d["permitted"]),
            "plans": {k: {"direction": v["trade"]["direction"] if v["trade"] else "NO TRADE",
                          "block": v["block"]} for k, v in results.items()}}
    if not news_verified and not research_mode:
        reason = (f"news gate fail-closed: status {news_status} — "
                  f"NO TRADE / RESEARCH_ONLY, signal nahi")
        base.update({"direction": "NO TRADE", "reason": reason,
                     "missed_audit": missed_move_audit(cs, "NO TRADE", reason)})
        return base
    if not htf_cache_ok:
        reason = f"HTF cache purani hai ({htf_cache_note}), signal nahi"
        base.update({"direction": "NO TRADE", "reason": reason,
                     "missed_audit": missed_move_audit(cs, "NO TRADE", reason)})
        return base
    # Arbitration: aggressive ledger live hai, confirmed kagaz record.
    aggressive = [t for t in passed_all if t.get("mode") == "aggressive"]
    confirmed = [t for t in passed_all if t.get("mode") != "aggressive"]
    base["confirmed_candidates"] = [
        {"plan": t["plan"], "direction": t["direction"],
         "entry": t["entry"], "score": t["score"]} for t in confirmed]
    used = set(used_jaal or [])
    def jaal_key(t):
        return "|".join([str(now_dt.date()), t["plan"], t["direction"],
                         str(round(t.get("level") or t["entry"], 1)),
                         t.get("mode") or "confirmed"])
    fresh = [t for t in aggressive if jaal_key(t) not in used]
    arbitrated = [{"plan": t["plan"], "direction": t["direction"],
                   "mode": t.get("mode"), "entry": t["entry"],
                   "score": t["score"],
                   "wajah": "duplicate jaal, ek jaal ek dafa"}
                  for t in aggressive if jaal_key(t) in used]
    if not fresh:
        blocks = [v["block"] for v in results.values() if v["block"]]
        if confirmed and not aggressive:
            blocks.append("confirmed candidate record hai, aggressive "
                          "ledger me permitted nahi")
        if arbitrated:
            blocks.append("permitted jaal pehle istemal ho chuka "
                          "(ek jaal ek dafa)")
        reason = "; ".join(blocks) if blocks else \
            "koi opportunity gate pass nahi karti, khamoshi"
        if base["wait_for_retest"]:
            reason = "WAIT_FOR_RETEST: " + reason
        base["arbitrated_out"] = arbitrated
        base.update({"direction": "NO TRADE", "reason": reason,
                     "missed_audit": missed_move_audit(cs, "NO TRADE", reason)})
        return base
    fresh.sort(key=lambda t: -t["score"])
    best = fresh[0]
    arbitrated += [{"plan": t["plan"], "direction": t["direction"],
                    "mode": t.get("mode"), "entry": t["entry"],
                    "score": t["score"], "wajah": "arbitration: kam score"}
                   for t in fresh[1:]]
    base["arbitrated_out"] = arbitrated
    base["kill_check"] = kill_check(ctx, best)
    best["jaal_key"] = jaal_key(best)
    base.update({"direction": best["direction"], "trade": best,
                 "reason": best["setup"],
                 "missed_audit": missed_move_audit(cs, best["direction"], None)})
    return base

# ---------------- 7. Signal message + WhatsApp delivery ----------------
def format_signal(trade, time_str, price):
    """Group ke liye saaf short signal: direction, Entry, SL, TP1, TP2,
    lot aur wajah ek line me."""
    ez = trade["entry_zone"]
    wajah = " ".join(str(trade["setup"]).split())
    return (
        f"⚠️ GOLD {trade['direction']} SIGNAL ⚠️\n"
        f"Time: {time_str} (Muscat) | Price: {price:.2f} | Plan {trade['plan']}\n"
        f"Entry: {trade['entry']:.2f} (zone {ez[0]:.2f}–{ez[1]:.2f}"
        f"{', LIMIT — fill na ho to cancel' if trade['limit_entry'] else ''}) | "
        f"SL: {trade['sl']:.2f} | TP1: {trade['tp1']:.2f} | "
        f"TP2: {trade['tp2']:.2f} | Lot: {trade['lot']}\n"
        f"Wajah: {wajah}\n"
        f"TP1 par aadha profit + SL Break-Even. Guarantee koi nahi."
    )


LAST_DELIVERY = {"status": None, "detail": None}


def deliver(msg):
    """Live default ON (Ali bhai hukum 2027-01-01): confirmed signal
    WhatsApp group me jata hai. FRIDAY_SEND_ENABLED=0 ho to band.
    Token/instance/chat missing hon to log me saaf wajah, chup nahi."""
    missing = delivery_missing()
    if not SEND_ENABLED:
        LAST_DELIVERY.update(status="band", detail="FRIDAY_SEND_ENABLED=0")
        print("[SEND BAND — FRIDAY_SEND_ENABLED=0 hai, message nahi gaya"
              + (f"; missing: {', '.join(missing)}" if missing else "")
              + "]\n" + msg)
        return False
    if missing:
        LAST_DELIVERY.update(status="blocked", detail=", ".join(missing))
        print("[DELIVERY BLOCKED — message nahi gaya; ye missing hai: "
              f"{', '.join(missing)}]\n" + msg)
        return False
    url = f"https://api.green-api.com/waInstance{INSTANCE_ID}/sendMessage/{GREEN_TOKEN}"
    for koshish in (1, 2):
        try:
            r = requests.post(url, json={"chatId": CHAT_ID, "message": msg}, timeout=20)
            if r.status_code < 400:
                LAST_DELIVERY.update(status="bhej_diya",
                                     detail=f"Green-API {r.status_code}, koshish {koshish}")
                print(f"[WHATSAPP SIGNAL BHEJ DIYA — status {r.status_code}]")
                return True
            LAST_DELIVERY.update(status="blocked",
                                 detail=f"Green-API status {r.status_code}")
            print(f"[DELIVERY BLOCKED — Green-API status {r.status_code}; "
                  "instance/token/chat ID aur WhatsApp authorization check karo]")
        except Exception as e:
            LAST_DELIVERY.update(status="blocked",
                                 detail=f"request fail {type(e).__name__}")
            print(f"[DELIVERY BLOCKED — WhatsApp request fail ({type(e).__name__}); "
                  "network/Green-API check karo]")
    return False


# ---------------- Chart image (purane live bot se, 2027-01-01) ----------------
def make_chart(cs, supply, demand, bull_ob, bear_ob, title, extra_levels=None):
    """Purane bot wala chart: candles + Supply/Demand lines + Bull/Bear OB
    zones, saath EQH/EQL/PDH/PDL levels. Fail ho to None, signal/report
    chart ki wajah se kabhi nahi rukta."""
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
        for z, col, lbl in [(bull_ob, (60, 200, 140, 75), "Bull OB"),
                            (bear_ob, (235, 90, 90, 75), "Bear OB")]:
            if z and lo <= z[0] <= hi:
                d.rectangle([10, y(z[1]), W - 130, y(z[0])], fill=col)
                d.text((W - 125, y(z[1])), lbl, fill=(230, 230, 230))
        levels = [(supply, (235, 90, 90), "Supply"),
                  (demand, (60, 200, 140), "Demand")]
        for p, lbl in (extra_levels or []):
            levels.append((p, (245, 214, 120), lbl))
        for p, col, lbl in levels:
            if p and lo <= p <= hi:
                d.line([(10, y(p)), (W - 130, y(p))], fill=col, width=2)
                d.text((W - 125, y(p) - 6), f"{lbl} {p:.2f}", fill=col)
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
        print(f"Chart banana fail ({type(e).__name__})")
        return None


def send_chart(path, caption):
    """Chart image WhatsApp group me. Token URL me hai, log kabhi nahi."""
    if not path or not os.path.exists(path):
        return False
    if not SEND_ENABLED or delivery_missing():
        print("[CHART NAHI GAYA — delivery band/missing, wajah upar log me]")
        return False
    url = f"https://api.green-api.com/waInstance{INSTANCE_ID}/sendFileByUpload/{GREEN_TOKEN}"
    try:
        with open(path, "rb") as f:
            r = requests.post(url, data={"chatId": CHAT_ID, "caption": caption},
                              files={"file": ("chart.png", f, "image/png")},
                              timeout=30)
        print(f"[CHART IMAGE BHEJ DIYA — status {r.status_code}]")
        return r.status_code < 400
    except Exception as e:
        print(f"Chart send fail ({type(e).__name__})")
        return False


def format_report(result, now, price, news_note):
    """Purane bot jaisa periodic report (NO TRADE par bhi jata hai), magar
    faisla bare code (teen plan/structure/liquidity) ka hai."""
    direction = result["direction"]
    trade = result.get("trade")
    regime = f"Plan {trade['plan']}" if trade else "NO TRADE"
    score = trade["score"] if trade else 5
    demand, supply = result["demand"], result["supply"]
    span = max(supply - demand, 0.01)
    pos = (price - demand) / span
    jagah = ("demand kinara" if pos < 0.25 else
             ("supply kinara" if pos > 0.75 else "beech"))
    st = result.get("structure") or {}
    simt = result.get("candle_simt") or {}
    plans = result.get("plans") or {}
    plan_line = " | ".join(
        f"Plan {k}: {v.get('direction', 'NO TRADE')}"
        for k, v in sorted(plans.items()))
    verdict = ("READY" if direction in ("BUY", "SELL") else
               ("WAIT" if result.get("wait_for_retest") else "SKIP"))
    eqh = (result.get("liquidity") or {}).get("eqh")
    eql = (result.get("liquidity") or {}).get("eql")
    lines = [
        "⚡ *F.R.I.D.A.Y. GOLD 15m REPORT*",
        f"⏰ {fmt12(now)} (Muscat) | Price: *{price:.2f}* | ATR: {result.get('atr')}",
        f"🧠 Regime: *{regime}* | Rukh taqat: *{score}/10* | Faisla: *{direction}*",
        f"📈 HTF: {result.get('htf_bull')}/3 Bullish vs {result.get('htf_bear')}/3 Bearish | Jagah: {jagah} (pos {pos:.2f})",
        f"📦 Demand {demand:.2f} — Supply {supply:.2f} | EQH {eqh or 'None'} | EQL {eql or 'None'} | PDH {result.get('pdh') or 'None'} | PDL {result.get('pdl') or 'None'} | VA {result.get('val') or 'None'}-{result.get('vah') or 'None'} POC {result.get('poc') or 'None'}",
        f"🕯️ Chart reading: structure {st.get('trend')} {st.get('labels')}, agli candle simt {simt.get('simt')} — ghalat hadd {simt.get('ghalat_shart')}",
        f"🧭 Plans: {plan_line}",
        f"🎯 Opportunity record: {result.get('detection_count', 0)} candidates, "
        f"{result.get('permitted_count', 0)} permitted, "
        f"{len(result.get('arbitrated_out') or [])} arbitrated out",
        f"🧭 Wajah: {result['reason']}",
    ]
    comp = result.get("compression") or {}
    if comp.get("is_compression"):
        ch = comp.get("chances") or {}
        lines.append(
            f"🗜️ Still/compression: range {comp.get('range16')} "
            f"({comp.get('width16_pts')} pts) | liquidity upar "
            f"{comp.get('liquidity_upar')} neeche {comp.get('liquidity_neeche')} | "
            f"chances upar {ch.get('upar')}% neeche {ch.get('neeche')}% "
            f"still {ch.get('still')}% | simt judgement "
            f"{comp.get('simt_judgement')}, ghalat hadd {comp.get('ghalat_hadd')} | "
            f"dono rukh jaal tayyar, trigger se pehle chase nahi")
    wy = result.get("wyckoff") or {}
    if wy.get("state"):
        lines.append(f"🏛️ Wyckoff state: {wy['state']} | range40 {wy.get('range40')}")
    lines += [
        f"⚖️ Verdict: {verdict} | Size: 0.01 lot | Max loss: $15 (5% of $300)",
        f"📰 News: {news_note}",
    ]
    return "\n".join(lines)


# ---------------- 8. Trade monitoring ----------------
def monitor_trade(trade, candle, ctx_atr, structure_now):
    """Khuli trade par alerts ki list. TP adjust sirf predefined
    confirmation par: TP1 hit + displacement continuation band close."""
    alerts = []
    d = trade["direction"]
    price = candle["c"]
    body = abs(candle["c"] - candle["o"])
    rng = max(candle["h"] - candle["l"], 0.01)
    strong_against = (candle["c"] < candle["o"] if d == "BUY"
                      else candle["c"] > candle["o"]) and body / rng >= 0.6
    choch_against = structure_now["choch_dn"] if d == "BUY" else structure_now["choch_up"]
    if not trade.get("tp1_done"):
        near = abs(price - trade["tp1"]) <= ctx_atr * 0.25
        hit = candle["h"] >= trade["tp1"] if d == "BUY" else candle["l"] <= trade["tp1"]
        if hit:
            alerts.append(f"TP1 hit {trade['tp1']:.2f}: aadha profit lo, "
                          f"SL Break-Even {trade['entry']:.2f} par rakho")
            trade["tp1_done"] = True
            trade["sl"] = trade["entry"]
            # Predefined confirmation: TP1 wali candle displacement simt me
            # band ho to hi TP2 barhane ki tajweez, warna nahi.
            cont = (candle["c"] > candle["o"] if d == "BUY"
                    else candle["c"] < candle["o"]) and body / rng >= 0.6
            if cont:
                alerts.append("TP adjust tajweez: displacement jaari hai, "
                              "TP2 agle liquidity pool tak barha sakte hain "
                              "(sirf aadhi position par)")
        elif near:
            alerts.append(f"TP1 qareeb hai ({trade['tp1']:.2f}), "
                          f"partial profit ke liye tayyar rahen")
    if choch_against or strong_against:
        alerts.append("Reversal risk: mukhalif "
                      + ("CHoCH" if choch_against else "strong body close")
                      + " bana hai, position par nazar rakhen")
    sl_hit = candle["l"] <= trade["sl"] if d == "BUY" else candle["h"] >= trade["sl"]
    tp2_hit = candle["h"] >= trade["tp2"] if d == "BUY" else candle["l"] <= trade["tp2"]
    if sl_hit:
        alerts.append(f"SL/invalidation hit {trade['sl']:.2f}: trade band")
        trade["closed"] = "SL" if not trade.get("tp1_done") else "BE"
    elif tp2_hit and trade.get("tp1_done"):
        alerts.append(f"TP2 hit {trade['tp2']:.2f}: trade mukammal")
        trade["closed"] = "TP2"
    return alerts



# ---------------- Ledger hash chain ----------------
def _record_hash(prev_hash, record):
    payload = prev_hash + json.dumps(record, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


def ledger_append(record, path=None):
    """Append-only JSONL ledger hash chain ke saath: har record pichhle
    record ke hash se bandha hai, purana record badla jaye to
    verify_ledger me pakra jayega."""
    path = path or LEDGER_FILE
    prev_hash = "GENESIS"
    try:
        with open(path) as f:
            lines = [ln for ln in f.read().splitlines() if ln.strip()]
        if lines:
            prev_hash = json.loads(lines[-1]).get("record_hash", "GENESIS")
    except Exception:
        pass
    rec = dict(record)
    rec["prev_hash"] = prev_hash
    rec["record_hash"] = _record_hash(prev_hash, rec)
    try:
        with open(path, "a") as f:
            f.write(json.dumps(rec, default=str) + "\n")
    except Exception as e:
        print("Ledger fail:", e)
    return rec


def verify_ledger(path=None):
    """Hash chain verify: (ok, records, broken_index). Record badla ya
    hataya gaya ho to chain tootegi aur index milega."""
    path = path or LEDGER_FILE
    try:
        with open(path) as f:
            lines = [ln for ln in f.read().splitlines() if ln.strip()]
    except Exception:
        return True, 0, None
    prev_hash = "GENESIS"
    for i, ln in enumerate(lines):
        try:
            rec = json.loads(ln)
        except Exception:
            return False, len(lines), i
        stored = rec.pop("record_hash", None)
        if rec.get("prev_hash") != prev_hash:
            return False, len(lines), i
        if stored != _record_hash(prev_hash, rec):
            return False, len(lines), i
        prev_hash = stored
    return True, len(lines), None


# ---------------- 9. Performance record ----------------
def load_state():
    try:
        with open(STATE_FILE) as f:
            d = json.load(f)
        if not isinstance(d, dict):
            return {}
    except Exception:
        return {}
    # Purane bot ki state file bhi yahi hai (sniper_state.json). Us ke
    # purane keys (last_signal waghera) naye code ko crash na karen:
    # open_trade/pending_limit sirf tab rakho jab format naya wala ho.
    for key in ("open_trade", "pending_limit"):
        t = d.get(key)
        if t is not None and not (isinstance(t, dict)
                                  and t.get("direction") in ("BUY", "SELL")
                                  and all(k in t for k in
                                          ("entry", "sl", "tp1", "tp2",
                                           "plan"))):
            print(f"Purani state ka {key} naye format me nahi, chhor diya")
            d[key] = None
    return d


def save_state(state):
    try:
        with open(STATE_FILE, "w") as f:
            json.dump(state, f, indent=2)
    except Exception as e:
        print("State save fail:", e)


def journal_row(row):
    fields = ["time_muscat", "plan", "direction", "entry", "sl", "tp1", "tp2",
              "score", "setup", "outcome", "r_multiple", "fail_reason",
              "prev_hash", "record_hash"]
    # Journal bhi hash chain me: purani row badli jaye to pakri jaye.
    prev_hash = "GENESIS"
    try:
        with open(JOURNAL_FILE) as f:
            rows = list(csv.DictReader(f))
        if rows:
            prev_hash = rows[-1].get("record_hash") or "GENESIS"
    except Exception:
        pass
    row = dict(row)
    row["prev_hash"] = prev_hash
    row["record_hash"] = _record_hash(
        prev_hash, {k: row.get(k, "") for k in fields if k != "record_hash"})
    try:
        new = not os.path.exists(JOURNAL_FILE)
        with open(JOURNAL_FILE, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            if new:
                w.writeheader()
            w.writerow({k: row.get(k, "") for k in fields})
    except Exception as e:
        print("Journal fail:", e)


def performance(records, trading_days=None):
    """Plan A/B/C alag: signals, win/loss, expectancy R, failed wajah.
    records: dicts with plan, outcome (TP2/TP1_BE/SL/NO_FILL/OPEN),
    r_multiple, fail_reason."""
    out = {}
    for plan in ("A", "B", "C", "ALL"):
        recs = [r for r in records if plan == "ALL" or r.get("plan") == plan]
        filled = [r for r in recs if r.get("outcome") not in ("NO_FILL", "OPEN", None)]
        wins = [r for r in filled if (r.get("r_multiple") or 0) > 0]
        losses = [r for r in filled if (r.get("r_multiple") or 0) < 0]
        total_r = round(sum(r.get("r_multiple") or 0 for r in filled), 3)
        # Drawdown: equity curve (R aur pips) ka sab se bara girna.
        eq_r = peak_r = max_dd_r = 0.0
        eq_p = peak_p = max_dd_p = 0.0
        for r in filled:
            eq_r += r.get("r_multiple") or 0
            peak_r = max(peak_r, eq_r)
            max_dd_r = max(max_dd_r, peak_r - eq_r)
            eq_p += r.get("pips") or 0
            peak_p = max(peak_p, eq_p)
            max_dd_p = max(max_dd_p, peak_p - eq_p)
        dates = sorted({str(r.get("date") or r.get("time_muscat", ""))[:10]
                        for r in recs if r.get("date") or r.get("time_muscat")})
        freq = (round(len(recs) / trading_days, 3) if trading_days else None)
        out[plan] = {
            "signals": len(recs), "filled": len(filled),
            "no_fill": len([r for r in recs if r.get("outcome") == "NO_FILL"]),
            "wins": len(wins), "losses": len(losses),
            "win_rate": round(100 * len(wins) / len(filled), 1) if filled else None,
            "total_r": total_r,
            "expectancy_r": round(total_r / len(filled), 3) if filled else None,
            "total_pips": round(sum(r.get("pips") or 0 for r in filled), 1),
            "max_drawdown_r": round(max_dd_r, 3),
            "max_drawdown_pips": round(max_dd_p, 1),
            "signal_days": len(dates),
            "trading_days": trading_days,
            "signals_per_trading_day": freq,
            "khaali_din": (trading_days - len(dates)) if trading_days else None,
            "fail_reasons": dict(Counter(r["fail_reason"] for r in losses
                                         if r.get("fail_reason"))),
        }
    return out


def historical_vs_live(historical_records, live_records):
    return {"historical": performance(historical_records),
            "live": performance(live_records)}



# ---------------- Replay / ATR counterfactual (research) ----------------
def _simulate_outcome(trade, future):
    """TP1 aadha + BE, TP2 baqi; ek candle me SL aur TP dono hon to SL
    pehle (conservative). Limit entry 4 candles me fill na ho to NO_FILL."""
    d, entry = trade["direction"], trade["entry"]
    risk = trade["risk_pts"]
    start = 0
    if trade.get("limit_entry"):
        filled_at = None
        for j, c in enumerate(future[:trade.get("fill_window_candles", 4)]):
            if c["l"] <= entry <= c["h"]:
                filled_at = j
                break
        if filled_at is None:
            return {"outcome": "NO_FILL", "r_multiple": 0.0, "pips": 0.0,
                    "bars": min(trade.get("fill_window_candles", 4),
                                len(future))}
        start = filled_at
    tp1_dist = abs(trade["tp1"] - entry)
    tp2_dist = abs(trade["tp2"] - entry)
    tp1_done = False
    for j in range(start, len(future)):
        c = future[j]
        if d == "BUY":
            sl_hit = c["l"] <= (entry if tp1_done else trade["sl"])
            tp1_hit = c["h"] >= trade["tp1"]
            tp2_hit = c["h"] >= trade["tp2"]
        else:
            sl_hit = c["h"] >= (entry if tp1_done else trade["sl"])
            tp1_hit = c["l"] <= trade["tp1"]
            tp2_hit = c["l"] <= trade["tp2"]
        if not tp1_done and sl_hit:
            return {"outcome": "SL", "r_multiple": -1.0,
                    "pips": round(-risk * 10, 1), "bars": j - start + 1}
        if tp1_done and sl_hit and not tp2_hit:
            return {"outcome": "TP1_BE",
                    "r_multiple": round(0.5 * tp1_dist / risk, 3),
                    "pips": round(0.5 * tp1_dist * 10, 1),
                    "bars": j - start + 1}
        if not tp1_done and tp1_hit:
            tp1_done = True
            if tp2_hit:
                return {"outcome": "TP1_TP2",
                        "r_multiple": round(0.5 * (tp1_dist + tp2_dist) / risk, 3),
                        "pips": round(0.5 * (tp1_dist + tp2_dist) * 10, 1),
                        "bars": j - start + 1}
            continue
        if tp1_done and tp2_hit:
            return {"outcome": "TP1_TP2",
                    "r_multiple": round(0.5 * (tp1_dist + tp2_dist) / risk, 3),
                    "pips": round(0.5 * (tp1_dist + tp2_dist) * 10, 1),
                    "bars": j - start + 1}
    if tp1_done:
        return {"outcome": "TP1_BE", "r_multiple": round(0.5 * tp1_dist / risk, 3),
                "pips": round(0.5 * tp1_dist * 10, 1), "bars": len(future) - start}
    return {"outcome": "OPEN", "r_multiple": 0.0, "pips": 0.0,
            "bars": len(future) - start}


def _apply_cost(rec, cost_pts):
    """Cost ke baad hisaab: filled trade par cost pips aur R dono me kata."""
    if rec.get("outcome") in ("NO_FILL", "OPEN", None) or not cost_pts:
        rec["pips_after_cost"] = rec.get("pips", 0.0)
        rec["r_after_cost"] = rec.get("r_multiple", 0.0)
        return rec
    rec["pips_after_cost"] = round(rec["pips"] - cost_pts * 10, 1)
    rec["r_after_cost"] = round(rec["r_multiple"] - cost_pts / rec["risk_pts"], 3)
    return rec


def replay(cs, m5=None, h1_candles=None, atr_gate=ATR_CHAOS,
           cost_pts=COST_PTS, use_real_h1=False):
    """Historical replay RESEARCH mode me: purani news status verify nahi
    ho sakti, is liye candidates RESEARCH_ONLY record hote hain,
    actionable signal nahi. Window Mon-Fri 8:00-22:00 (candle start),
    ek waqt me ek trade, research ledgers alag simulate hote hain."""
    records, research = [], {"M5_RESEARCH": [], "CONTINUATION_RESEARCH": []}
    busy_until = -1
    research_busy = {k: -1 for k in research}
    trading_days = len({str(c["t"])[:10] for c in cs
                        if datetime.fromisoformat(str(c["t"])).weekday() < 5})
    # M5/H1 slice ke liye pehle se index (har candle par poori list scan nahi)
    m5_times = [str(c["t"]) for c in m5] if m5 else []
    h1_times = [str(c["t"]) for c in h1_candles] if h1_candles else []
    import bisect as _bisect
    for i in range(80, len(cs)):
        try:
            dt = datetime.fromisoformat(str(cs[i]["t"]))
        except Exception:
            continue
        if dt.weekday() >= 5 or not (8 <= dt.hour < 22):
            continue
        m5_slice = None
        if m5:
            j = _bisect.bisect_right(m5_times, str(cs[i]["t"]))
            m5_slice = m5[max(0, j - 120):j]
        h1_slice = None
        if use_real_h1 and h1_candles:
            # Look-ahead rok: sirf woh H1 candle jo M15 band honay tak
            # band ho chuki ho (H1 start <= M15 start - 45 minute).
            cutoff = (dt - timedelta(minutes=45)).strftime("%Y-%m-%d %H:%M:%S")
            j = _bisect.bisect_right(h1_times, cutoff)
            h1_slice = h1_candles[max(0, j - 100):j]
        result = analyze_market(
            cs[:i + 1], now_dt=dt, news_ok=False,
            news_note="historical replay: news status verify nahi",
            news_status="UNVERIFIED", research_mode=True,
            atr_gate=atr_gate, m5=m5_slice, h1_candles=h1_slice)
        for ledger, cand in (result.get("research_ledgers") or {}).items():
            if cand and i > research_busy[ledger]:
                out = _simulate_outcome(cand, cs[i + 1:])
                rec = {"date": str(cs[i]["t"])[:10], "time_muscat": str(cs[i]["t"]),
                       "plan": ledger, "direction": cand["direction"],
                       "entry": cand["entry"], "sl": cand["sl"],
                       "tp1": cand["tp1"], "tp2": cand["tp2"],
                       "risk_pts": cand["risk_pts"], "score": cand["score"],
                       "setup": cand["setup"], "actionable": False, **out}
                research[ledger].append(_apply_cost(rec, cost_pts))
                research_busy[ledger] = i + max(out["bars"], 1)
        if i <= busy_until or result["direction"] not in ("BUY", "SELL"):
            continue
        trade = result["trade"]
        out = _simulate_outcome(trade, cs[i + 1:])
        rec = {"date": str(cs[i]["t"])[:10], "time_muscat": str(cs[i]["t"]),
               "plan": trade["plan"], "direction": trade["direction"],
               "entry": trade["entry"], "sl": trade["sl"],
               "tp1": trade["tp1"], "tp2": trade["tp2"],
               "risk_pts": trade["risk_pts"], "risk_usd": trade["risk_usd"],
               "risk_note": trade["risk_note"], "score": trade["score"],
               "setup": trade["setup"], "limit_entry": trade["limit_entry"],
               "research_only": True, "actionable": False, **out}
        records.append(_apply_cost(rec, cost_pts))
        busy_until = i + max(out["bars"], 1)
        if trade.get("limit_entry") and out["outcome"] == "NO_FILL":
            busy_until = i + 4
    return {"records": records, "research": research,
            "trading_days": trading_days,
            "performance": performance(records, trading_days),
            "research_performance": {
                k: performance(v, trading_days)["ALL"]
                for k, v in research.items()}}


def atr_counterfactual(cs, m5=None, h1_candles=None, cost_pts=COST_PTS,
                       use_real_h1=False):
    """Chaaron ATR research models alag ledger me: 9.5 / 12 / 15 /
    baghair gate. 11-point cap, $15 risk cap aur cost gate har model me
    barqarar. Asal gate change nahi hota, ye sirf research hisaab hai."""
    out = {}
    for gate in RESEARCH_ATR_GATES:
        label = f"ATR {gate}" if gate is not None else "ATR baghair gate"
        out[label] = replay(cs, m5=m5, h1_candles=h1_candles,
                            atr_gate=gate, cost_pts=cost_pts,
                            use_real_h1=use_real_h1)
    return out


# ---------------- Main (live run, WhatsApp delivery default ON) ----------------
def analyze():
    now = datetime.now(MUSCAT_TZ)
    if now.weekday() >= 5 or not (3 <= now.hour < 22):
        print(f"[{fmt12(now)}] Market window band hai")
        return
    news_ok, news_note, news_status = check_usd_news(now)
    # 1. M5/M15/H1/H4 monitor; faisla M15 band candle par, HTF H1/H4 se.
    m15 = get_candles("15min", 400)
    if len(m15) < 100:
        print("Candle data incomplete — fake signal nahi")
        return
    m5 = get_candles("5min", 100)   # M5 research trigger alag ledger me
    h1_candles = get_candles("1h", 100)  # H1 bias asal candles se jab mile
    cache = htf_cache_status(now)
    state = load_state()
    result = analyze_market(m15, now_dt=now, news_ok=news_ok,
                            news_note=news_note, news_status=news_status,
                            htf_cache_ok=cache["ok"],
                            htf_cache_note=cache["note"], m5=m5,
                            h1_candles=h1_candles or None,
                            used_jaal=state.get("used_jaal", []))
    # Har analysis hash-chain ledger me record (signal ho ya NO TRADE).
    ledger_append({"time_muscat": now.isoformat(),
                   "direction": result["direction"],
                   "reason": result["reason"],
                   "news_status": news_status,
                   "research_only": result.get("research_only"),
                   "actionable": result.get("actionable"),
                   "send_enabled": SEND_ENABLED,
                   "delivery_missing": delivery_missing(),
                   "atr": result.get("atr"), "atr_gate": ATR_CHAOS,
                   "detection": result.get("detection", []),
                   "arbitrated_out": result.get("arbitrated_out", []),
                   "confirmed_candidates":
                       result.get("confirmed_candidates", []),
                   "missed_audit": result.get("missed_audit"),
                   "h1_source": result.get("h1_source"),
                   "research_ledgers": {
                       k: ({"direction": v["direction"], "entry": v["entry"]}
                           if v else None)
                       for k, v in (result.get("research_ledgers") or {}).items()}})
    # Opportunity memory: har candidate record, miss ghayab nahi.
    memory = state.setdefault("opportunity_memory", [])
    for det in result.get("detection", []):
        memory.append({"time_muscat": now.isoformat(), **det})
    state["opportunity_memory"] = memory[-1000:]
    state.setdefault("missed_audits", []).append(
        {"time_muscat": now.isoformat(),
         **(result.get("missed_audit") or {})})
    state["missed_audits"] = state["missed_audits"][-200:]
    # Pending limit: fill check, fill window me fill na ho to no-fill audit
    pending = state.get("pending_limit")
    if pending:
        pending["candles_waited"] = pending.get("candles_waited", 0) + 1
        pending.setdefault("seen", []).append(
            {k: m15[-1][k] for k in ("o", "h", "l", "c")})
        if m15[-1]["l"] <= pending["entry"] <= m15[-1]["h"]:
            state["open_trade"] = pending
            state["pending_limit"] = None
            print(f"Limit entry fill ho gayi {pending['entry']:.2f}")
        elif pending["candles_waited"] >= pending.get(
                "fill_window_candles", 4):
            audit = no_fill_audit(pending, pending["seen"])
            state.setdefault("no_fill_audits", []).append(
                {**audit, "time_muscat": now.isoformat()})
            journal_row({"time_muscat": now.strftime("%Y-%m-%d %H:%M"),
                         "plan": pending["plan"],
                         "direction": pending["direction"],
                         "entry": pending["entry"], "sl": pending["sl"],
                         "tp1": pending["tp1"], "tp2": pending["tp2"],
                         "score": pending.get("score"),
                         "setup": pending.get("setup"), "outcome": "NO_FILL"})
            print(f"Limit fill nahi hui, cancel + no-fill audit: {audit}")
            state["pending_limit"] = None
        else:
            state["pending_limit"] = pending
        save_state(state)
    # 8. Khuli trade ki monitoring pehle
    open_trade = state.get("open_trade")
    if open_trade and not open_trade.get("closed"):
        ctx = _ctx(m15, news_ok=news_ok, h1_candles=h1_candles or None)
        for alert in monitor_trade(open_trade, m15[-1], ctx["atr"], ctx["structure"]):
            deliver(f"🔔 GOLD {open_trade['direction']} (Plan {open_trade['plan']}) — {alert}")
        if open_trade.get("closed"):
            journal_row({"time_muscat": now.strftime("%Y-%m-%d %H:%M"),
                         "plan": open_trade["plan"],
                         "direction": open_trade["direction"],
                         "entry": open_trade["entry"], "sl": open_trade["sl"],
                         "tp1": open_trade["tp1"], "tp2": open_trade["tp2"],
                         "score": open_trade.get("score"),
                         "setup": open_trade.get("setup"),
                         "outcome": open_trade["closed"]})
            state["open_trade"] = None
        save_state(state)
    # 7. Naya signal sirf jab khuli trade na ho (duplicate rok)
    if result["direction"] in ("BUY", "SELL") and not state.get("open_trade") \
            and not state.get("pending_limit"):
        trade = result["trade"]
        sent = deliver(format_signal(trade, fmt12(now), m15[-1]["c"]))
        if sent:
            if trade.get("jaal_key"):
                used = state.setdefault("used_jaal", [])
                if trade["jaal_key"] not in used:
                    used.append(trade["jaal_key"])
                state["used_jaal"] = used[-500:]
            rec = {**trade, "entry_zone": list(trade["entry_zone"]),
                   "opened_at": now.isoformat()}
            if trade.get("limit_entry"):
                rec["candles_waited"] = 0
                state["pending_limit"] = rec
            else:
                state["open_trade"] = rec
            save_state(state)
        else:
            # Signal group me gaya hi nahi, is liye trade khuli nahi mani
            # jayegi; wajah upar DELIVERY BLOCKED log me saaf hai aur
            # agli run me setup ab bhi valid ho to dobara koshish hogi.
            print("[SIGNAL RECORD NAHI KIYA — pehle delivery theek karo]")
    else:
        print(f"[{fmt12(now)}] NO TRADE — {result['reason']}")
    # Periodic report + chart image har run (Ali bhai hukum 2027-01-01):
    # NO TRADE ka message bhi group me aata rahe jaise purana bot bhejta
    # tha, format purane jaisa, faisla bare code ka. Report window purane
    # bot wali 8 subah-10 raat hai; us se pehle sirf signal/monitoring.
    if 8 <= now.hour < 22:
        price = m15[-1]["c"]
        deliver(format_report(result, now, price, news_note))
        try:
            ctx_chart = _ctx(m15, news_ok=news_ok,
                             h1_candles=h1_candles or None)
            zones = ctx_chart["zones"]
            bull_ob = zones["bull_ob"]["zone"] if zones.get("bull_ob") else None
            bear_ob = zones["bear_ob"]["zone"] if zones.get("bear_ob") else None
            trade = result.get("trade")
            title = (f"XAUUSD 15m | Plan {trade['plan']} | {trade['direction']} "
                     f"@ {trade['entry']:.2f}" if trade else
                     f"XAUUSD 15m | NO TRADE | {price:.2f}")
            chart = make_chart(
                m15, ctx_chart["supply"], ctx_chart["demand"],
                bull_ob, bear_ob, title,
                extra_levels=[(ctx_chart["liquidity"]["eqh"], "EQH"),
                              (ctx_chart["liquidity"]["eql"], "EQL"),
                              (ctx_chart.get("pdh"), "PDH"),
                              (ctx_chart.get("pdl"), "PDL")])
            caption = (f"GOLD {trade['direction']} (Plan {trade['plan']}) — "
                       f"Entry {trade['entry']:.2f} | SL {trade['sl']:.2f} | "
                       f"TP1 {trade['tp1']:.2f}" if trade else
                       f"GOLD NO TRADE — Price {price:.2f} | "
                       f"Demand {ctx_chart['demand']:.2f} | "
                       f"Supply {ctx_chart['supply']:.2f}")
            if chart:
                send_chart(chart, caption)
        except Exception as e:
            print(f"Report chart fail ({type(e).__name__})")
    state["telemetry"] = {"updated_at": now.isoformat(),
                          "direction": result["direction"],
                          "reason": result["reason"], "atr": result.get("atr"),
                          "structure": result.get("structure"),
                          "plans": result.get("plans"), "news": news_note,
                          "jaal_map": result.get("jaal_map"),
                          "candle_simt": result.get("candle_simt"),
                          "pre_move": result.get("pre_move"),
                          "wait_for_retest": result.get("wait_for_retest"),
                          "kill_check": result.get("kill_check"),
                          "missed_audit": result.get("missed_audit"),
                          "pdh": result.get("pdh"), "pdl": result.get("pdl"),
                          "send_enabled": SEND_ENABLED,
                          "delivery_missing": delivery_missing(),
                          "last_delivery": dict(LAST_DELIVERY)}
    save_state(state)


if __name__ == "__main__":
    analyze()
