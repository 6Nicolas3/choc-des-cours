import math
from typing import Dict, List, Tuple

from config import (
    MIN_EXPECTANCY_R_TRADE,
    MIN_OOS_PROB_TRADE,
    MIN_TRADES_FOR_SIGNAL,
    MIN_WILSON_LB_TRADE,
    PRIOR_STRENGTH,
    PRIOR_WIN_RATE,
    SLIPPAGE_R,
)
from features import _to_float


def wilson_lower_bound(wins: float, total: float, z: float = 1.64485) -> float:
    if total <= 0:
        return 0.0
    p = max(0.0, min(1.0, wins / total))
    denom = 1.0 + (z * z) / total
    center = p + (z * z) / (2.0 * total)
    margin = z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)
    return max(0.0, (center - margin) / denom)


def _simulate_side(
    rows_1h: List[dict],
    side: str,
    atr_mult_sl: float = 1.5,
    rr_tp1: float = 1.5,
    rr_tp2: float = 3.0,
    horizon_bars: int = 24,
) -> Tuple[int, int, float, float, float]:
    """Backtest sans fuite temporelle sur un côté ('long' ou 'short')."""
    closes = [_to_float(r.get("close")) for r in rows_1h]
    highs = [_to_float(r.get("high")) for r in rows_1h]
    lows = [_to_float(r.get("low")) for r in rows_1h]
    n = len(rows_1h)
    if n < 120:
        return 0, 0, 0.0, 0.0, 0.0

    trs = [0.0] * n
    for i in range(1, n):
        if None in (closes[i - 1], highs[i], lows[i]):
            continue
        trs[i] = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )

    outcomes_r: List[float] = []
    hits_tp1 = 0
    step = 4

    for i in range(60, n - horizon_bars - 1, step):
        entry = closes[i]
        if entry is None or entry <= 0:
            continue
        atr_slice = [x for x in trs[i - 14 : i + 1] if x > 0]
        if len(atr_slice) < 5:
            continue
        atr = sum(atr_slice) / len(atr_slice)
        risk = atr * atr_mult_sl
        if risk <= 0:
            continue

        tp1 = entry + risk * rr_tp1 if side == "long" else entry - risk * rr_tp1
        sl = entry - risk if side == "long" else entry + risk

        realized_r = None
        for j in range(i + 1, i + 1 + horizon_bars):
            h, l = highs[j], lows[j]
            if h is None or l is None:
                continue
            if side == "long":
                if l <= sl:
                    realized_r = -1.0
                    break
                if h >= tp1:
                    realized_r = rr_tp1
                    hits_tp1 += 1
                    break
            else:
                if h >= sl:
                    realized_r = -1.0
                    break
                if l <= tp1:
                    realized_r = rr_tp1
                    hits_tp1 += 1
                    break

        if realized_r is not None:
            outcomes_r.append(realized_r - SLIPPAGE_R)

    total = len(outcomes_r)
    if total == 0:
        return 0, 0, 0.0, 0.0, 0.0

    split_idx = int(total * 0.7)
    oos = outcomes_r[split_idx:]
    oos_wins = sum(1 for r in oos if r > 0)
    oos_prob = (oos_wins / len(oos)) if oos else 0.0

    exp_r = sum(outcomes_r) / total
    return total, hits_tp1, exp_r, oos_prob, rr_tp2


def evaluate_signal(
    rows_1h: List[dict],
    features: Dict[str, object],
    market_regime_1d: str,
) -> dict:
    n_l, w_l, exp_l, oos_l, _ = _simulate_side(rows_1h, "long")
    n_s, w_s, exp_s, oos_s, _ = _simulate_side(rows_1h, "short")

    prob_l_adj = (
        (w_l + PRIOR_STRENGTH * PRIOR_WIN_RATE) / (n_l + PRIOR_STRENGTH)
        if (n_l + PRIOR_STRENGTH) > 0
        else PRIOR_WIN_RATE
    )
    prob_s_adj = (
        (w_s + PRIOR_STRENGTH * PRIOR_WIN_RATE) / (n_s + PRIOR_STRENGTH)
        if (n_s + PRIOR_STRENGTH) > 0
        else PRIOR_WIN_RATE
    )

    wilson_l = wilson_lower_bound(w_l, n_l)
    wilson_s = wilson_lower_bound(w_s, n_s)

    score_l = exp_l + 0.15 * (wilson_l - 0.45) + (
        0.08 if market_regime_1d == "risk_on" else -0.08 if market_regime_1d == "risk_off" else 0.0
    )
    score_s = exp_s + 0.15 * (wilson_s - 0.45) + (
        0.08 if market_regime_1d == "risk_off" else -0.08 if market_regime_1d == "risk_on" else 0.0
    )

    if score_l >= score_s:
        side, n_trades, exp_r, oos_prob, wilson_lb = "long", n_l, exp_l, oos_l, wilson_l
    else:
        side, n_trades, exp_r, oos_prob, wilson_lb = "short", n_s, exp_s, oos_s, wilson_s

    entry = features.get("last_price")
    atr = features.get("atr_1h")
    if isinstance(entry, (int, float)) and isinstance(atr, (int, float)) and atr > 0:
        risk = atr * 1.5
        if side == "long":
            sl = round(entry - risk, 4)
            tp1 = round(entry + risk * 1.5, 4)
            tp2 = round(entry + risk * 3.0, 4)
        else:
            sl = round(entry + risk, 4)
            tp1 = round(entry - risk * 1.5, 4)
            tp2 = round(entry - risk * 3.0, 4)
    else:
        sl = tp1 = tp2 = None

    if (
        n_trades >= MIN_TRADES_FOR_SIGNAL
        and wilson_lb >= MIN_WILSON_LB_TRADE
        and exp_r >= MIN_EXPECTANCY_R_TRADE
        and oos_prob >= MIN_OOS_PROB_TRADE
    ):
        status = "trade"
        conf = "eleve" if oos_prob >= 0.55 and exp_r >= 0.30 else "moyen"
    elif n_trades >= 8 and exp_r > 0.0:
        status = "watch"
        conf = "faible"
    else:
        status = "no_trade"
        conf = "faible"
        side = "none"

    edge_score = round(max(0.0, min(1.0, 0.5 + exp_r + (wilson_lb - 0.45))), 2)

    return {
        "signal_status": status,
        "suggested_side": side,
        "prediction_confidence": conf,
        "edge_score": edge_score,
        "suggested_entry": entry,
        "suggested_sl": sl,
        "suggested_tp1": tp1,
        "suggested_tp2": tp2,
        "breakeven_prob_tp1": 0.40,
        "n_long": n_l,
        "n_short": n_s,
        "prob_tp1_long_adj": round(prob_l_adj, 3),
        "prob_tp1_short_adj": round(prob_s_adj, 3),
        "wilson_lb_long": round(wilson_l, 3),
        "wilson_lb_short": round(wilson_s, 3),
        "expectancy_r_long": round(exp_l, 3),
        "expectancy_r_short": round(exp_s, 3),
        "oos_prob_tp1": round(oos_prob, 3),
    }
