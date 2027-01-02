"""Leakage-aware historical validation for the F.R.I.D.A.Y. regime heuristic.

Predictions use only each decision candle's closed-candle prefix. Future bars
are isolated to outcome labels and never enter the classifier. Results are
research diagnostics, not calibrated probabilities or trade/PnL performance.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime
import math

from friday2_core import Candle
from friday2_regime import classify_market_regime


def _stamp(candle):
    if not isinstance(candle.time, str):
        raise ValueError("Candle time must be a string.")
    return datetime.fromisoformat(candle.time.replace("Z", "+00:00"))


def _finite(value):
    try:
        return math.isfinite(value)
    except (TypeError, ValueError, OverflowError):
        return False


def _valid_archive(candles, max_gap_seconds=None):
    if not isinstance(candles, list) or len(candles) < 61:
        return False, "At least 61 candles are required."
    previous = None
    for candle in candles:
        if not isinstance(candle, Candle):
            return False, "Archive contains a non-Candle item."
        try:
            stamp = _stamp(candle)
            if stamp.tzinfo is None or stamp.utcoffset() is None:
                return False, "Naive candle timestamp."
            values = (candle.open, candle.high, candle.low, candle.close)
            if any(isinstance(v, bool) or not isinstance(v, (int, float))
                   or not _finite(v) or v <= 0 for v in values):
                return False, "Invalid OHLC numeric value."
            if candle.low > min(candle.open, candle.close) or candle.high < max(candle.open, candle.close) or candle.low > candle.high:
                return False, "Inconsistent OHLC candle."
            if previous is not None:
                delta = (stamp - previous).total_seconds()
                if delta <= 0:
                    return False, "Candles are not strictly chronological."
                if max_gap_seconds is not None and delta > max_gap_seconds:
                    return False, "Candle gap exceeds configured maximum."
            previous = stamp
        except (AttributeError, TypeError, ValueError, OverflowError):
            return False, "Malformed candle timestamp or values."
    return True, ""


def _forward_labels(prefix, future):
    """Create outcome labels using future only; prefix supplies baseline ATR/range."""
    prior = prefix[-29:]
    prior_tr = []
    for i in range(1, len(prior)):
        prior_tr.append(max(
            prior[i].high - prior[i].low,
            abs(prior[i].high - prior[i - 1].close),
            abs(prior[i].low - prior[i - 1].close)))
    baseline_atr = sum(prior_tr[-14:]) / 14.0
    if not math.isfinite(baseline_atr) or baseline_atr <= 0:
        return None
    closes = [prefix[-1].close] + [c.close for c in future]
    path = sum(abs(closes[i] - closes[i - 1]) for i in range(1, len(closes)))
    net = closes[-1] - closes[0]
    efficiency = abs(net) / path if path > 0 else 0.0
    displacement = abs(net) / baseline_atr
    if not all(_finite(value) for value in (path, net, efficiency, displacement)):
        return None
    if displacement >= 1.0 and efficiency >= 0.55:
        direction_label = "BULLISH" if net > 0 else "BEARISH"
        regime_label = "TRENDING_UP" if net > 0 else "TRENDING_DOWN"
    elif displacement <= 0.5 and efficiency <= 0.30:
        direction_label, regime_label = "NEUTRAL", "RANGING"
    else:
        direction_label, regime_label = "NEUTRAL", "MIXED"

    future_tr = []
    previous_close = prefix[-1].close
    for candle in future:
        future_tr.append(max(candle.high - candle.low,
                             abs(candle.high - previous_close),
                             abs(candle.low - previous_close)))
        previous_close = candle.close
    realized_ratio = (sum(future_tr) / len(future_tr)) / baseline_atr
    if not _finite(realized_ratio):
        return None
    volatility_label = ("HIGH" if realized_ratio >= 1.5 else
                        "LOW" if realized_ratio <= 0.7 else "NORMAL")

    prior_high = max(c.high for c in prefix[-21:-1])
    prior_low = min(c.low for c in prefix[-21:-1])
    transition_label = any(c.close > prior_high or c.close < prior_low for c in future)
    if not transition_label and realized_ratio >= 1.5 and efficiency >= 0.40:
        transition_label = True
    prior_range = max(c.high for c in prefix[-30:-10]) - min(c.low for c in prefix[-30:-10])
    future_range = max(c.high for c in future) - min(c.low for c in future)
    compression_persisted = (
        prior_range > 0 and future_range <= prior_range * 0.55
        and realized_ratio <= 0.85
    )
    return {
        "regime": regime_label,
        "direction": direction_label,
        "volatility": volatility_label,
        "transition": transition_label,
        "compression": compression_persisted,
        "realized_atr_ratio": realized_ratio,
        "efficiency": efficiency,
    }


def _ratio(numerator, denominator):
    return round(numerator / denominator, 6) if denominator else None


def validate_market_regime(candles, timeframe, horizon=12, warmup=60,
                           step=1, max_gap_seconds=None, start_after=None,
                           end_before=None):
    """Walk forward through one timeframe and compare causal predictions to labels."""
    if (isinstance(horizon, bool) or not isinstance(horizon, int) or horizon < 1
            or isinstance(warmup, bool) or not isinstance(warmup, int) or warmup < 60
            or isinstance(step, bool) or not isinstance(step, int) or step < 1):
        raise ValueError("horizon/step must be positive integers; warmup must be >= 60")
    if max_gap_seconds is not None:
        if (isinstance(max_gap_seconds, bool)
                or not isinstance(max_gap_seconds, (int, float))
                or not _finite(max_gap_seconds) or max_gap_seconds <= 0):
            raise ValueError("max_gap_seconds must be finite and positive")
    try:
        start_bound = datetime.fromisoformat(start_after.replace("Z", "+00:00")) if start_after is not None else None
        end_bound = datetime.fromisoformat(end_before.replace("Z", "+00:00")) if end_before is not None else None
        if any(bound is not None and (bound.tzinfo is None or bound.utcoffset() is None)
               for bound in (start_bound, end_bound)):
            raise ValueError("Validation date bounds must be timezone-aware.")
        if start_bound is not None and end_bound is not None and start_bound >= end_bound:
            raise ValueError("start_after must be earlier than end_before.")
    except (AttributeError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Invalid timezone-aware validation date bounds.") from exc
    valid, reason = _valid_archive(candles, max_gap_seconds)
    if not valid:
        return {"status": "UNAVAILABLE", "reason": reason, "samples": [],
                "summary": {}, "research_only": True,
                "probabilities_available": False, "trade_metrics_available": False}
    if len(candles) < warmup + horizon:
        return {"status": "INSUFFICIENT_HISTORY", "reason": "No complete forward-label window.",
                "samples": [], "summary": {}, "research_only": True,
                "probabilities_available": False, "trade_metrics_available": False}
    samples = []
    for end in range(warmup, len(candles) - horizon + 1, step):
        prefix = candles[:end]
        decision_stamp = _stamp(prefix[-1])
        if start_bound is not None and decision_stamp < start_bound:
            continue
        if end_bound is not None and decision_stamp >= end_bound:
            break
        future = candles[end:end + horizon]
        prediction = classify_market_regime(prefix[-60:], timeframe)
        labels = _forward_labels(prefix, future)
        if prediction.status != "READY" or labels is None:
            continue
        samples.append({
            "decision_time": prefix[-1].time,
            "label_start_time": future[0].time,
            "label_end_time": future[-1].time,
            "predicted_regime": prediction.regime,
            "forward_regime_label": labels["regime"],
            "predicted_direction": prediction.direction,
            "forward_direction_label": labels["direction"],
            "predicted_volatility": prediction.volatility,
            "forward_volatility_label": labels["volatility"],
            "predicted_transition": prediction.transition,
            "forward_transition_label": labels["transition"],
            "predicted_compression": prediction.compression,
            "forward_compression_persisted": labels["compression"],
            "realized_atr_ratio": round(labels["realized_atr_ratio"], 6),
            "forward_efficiency": round(labels["efficiency"], 6),
        })
    if not samples:
        return {"status": "UNAVAILABLE", "reason": "No valid prediction/label pairs.",
                "samples": [], "summary": {}, "research_only": True,
                "probabilities_available": False, "trade_metrics_available": False}

    regime_pairs = [(s["predicted_regime"], s["forward_regime_label"]) for s in samples]
    regime_correct = sum(a == b for a, b in regime_pairs)
    directional = [s for s in samples if s["predicted_direction"] in ("BULLISH", "BEARISH")]
    direction_correct = sum(s["predicted_direction"] == s["forward_direction_label"]
                            for s in directional)
    volatility_correct = sum(s["predicted_volatility"] == s["forward_volatility_label"]
                             for s in samples)
    transition_tp = sum(s["predicted_transition"] and s["forward_transition_label"] for s in samples)
    transition_fp = sum(s["predicted_transition"] and not s["forward_transition_label"] for s in samples)
    transition_fn = sum(not s["predicted_transition"] and s["forward_transition_label"] for s in samples)
    compression_tp = sum(s["predicted_compression"] and s["forward_compression_persisted"] for s in samples)
    compression_fp = sum(s["predicted_compression"] and not s["forward_compression_persisted"] for s in samples)
    compression_fn = sum(not s["predicted_compression"] and s["forward_compression_persisted"] for s in samples)
    matrix = {}
    for predicted, actual in regime_pairs:
        matrix.setdefault(predicted, {})
        matrix[predicted][actual] = matrix[predicted].get(actual, 0) + 1
    return {
        "status": "READY",
        "timeframe": timeframe,
        "horizon_bars": horizon,
        "warmup_bars": warmup,
        "step_bars": step,
        "sample_count": len(samples),
        "summary": {
            "regime_agreement": _ratio(regime_correct, len(samples)),
            "directional_accuracy": _ratio(direction_correct, len(directional)),
            "directional_prediction_count": len(directional),
            "volatility_accuracy": _ratio(volatility_correct, len(samples)),
            "transition_precision": _ratio(transition_tp, transition_tp + transition_fp),
            "transition_recall": _ratio(transition_tp, transition_tp + transition_fn),
            "transition_predicted_count": transition_tp + transition_fp,
            "transition_label_count": transition_tp + transition_fn,
            "compression_precision": _ratio(compression_tp, compression_tp + compression_fp),
            "compression_recall": _ratio(compression_tp, compression_tp + compression_fn),
            "compression_predicted_count": compression_tp + compression_fp,
            "compression_label_count": compression_tp + compression_fn,
            "regime_confusion_counts": matrix,
        },
        "samples": samples,
        "research_only": True,
        "probabilities_available": False,
        "trade_metrics_available": False,
        "methodology": [
            "Every prediction is calculated from its decision-time closed-candle prefix only.",
            "Forward candles are used only for outcome labels and never enter the prediction.",
            "Trend/range labels use forward displacement and path efficiency against prior ATR.",
            "Transition and compression scores measure forward event/persistence, not guaranteed prediction.",
            "Overlapping forward windows are dependent; sample count is not independent sample size.",
            "Thresholds are transparent heuristic labels, not ground truth or calibrated probabilities.",
            "No spread, slippage, fills, stops, targets, or PnL are simulated.",
        ],
    }
