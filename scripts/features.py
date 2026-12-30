import math
from typing import Dict, List, Optional


def _to_float(val) -> Optional[float]:
    try:
        f = float(val)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def compute_rsi(closes: List[float], period: int = 14) -> Optional[float]:
    if len(closes) <= period:
        return None
    gains, losses = [], []
    for i in range(1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    if avg_loss == 0.0:
        return 100.0
    rs = avg_gain / avg_loss
    return round(100.0 - (100.0 / (1.0 + rs)), 2)


def compute_atr(rows: List[dict], period: int = 14) -> Optional[float]:
    if len(rows) <= period:
        return None
    trs = []
    prev_close = _to_float(rows[0].get("close"))
    if prev_close is None:
        return None
    for r in rows[1:]:
        h = _to_float(r.get("high"))
        l = _to_float(r.get("low"))
        c = _to_float(r.get("close"))
        if None in (h, l, c):
            continue
        tr = max(h - l, abs(h - prev_close), abs(l - prev_close))
        trs.append(tr)
        prev_close = c
    if len(trs) < period:
        return None
    atr = sum(trs[:period]) / period
    for tr in trs[period:]:
        atr = (atr * (period - 1) + tr) / period
    return atr


def detect_regime_1d(rows_1d: List[dict]) -> str:
    closes = [_to_float(r.get("close")) for r in rows_1d]
    closes = [c for c in closes if c is not None]
    if len(closes) < 50:
        return "neutral"
    sma_20 = sum(closes[-20:]) / 20.0
    sma_50 = sum(closes[-50:]) / 50.0
    last = closes[-1]
    if last > sma_20 > sma_50:
        return "trend_up"
    if last < sma_20 < sma_50:
        return "trend_down"
    return "range"


def compute_rel_strength_pct(rows_1d: List[dict], bench_1d: List[dict], lookback: int = 20) -> Optional[float]:
    c_asset = [_to_float(r.get("close")) for r in rows_1d]
    c_bench = [_to_float(r.get("close")) for r in bench_1d]
    c_asset = [c for c in c_asset if c is not None]
    c_bench = [c for c in c_bench if c is not None]
    if len(c_asset) <= lookback or len(c_bench) <= lookback:
        return None
    ret_asset = (c_asset[-1] / c_asset[-1 - lookback]) - 1.0
    ret_bench = (c_bench[-1] / c_bench[-1 - lookback]) - 1.0
    return round((ret_asset - ret_bench) * 100.0, 2)


def extract_features(
    rows_1h: List[dict],
    rows_1d: List[dict],
    bench_1d: Optional[List[dict]] = None,
) -> Dict[str, Optional[float | str]]:
    closes_1h = [_to_float(r.get("close")) for r in rows_1h]
    closes_1h = [c for c in closes_1h if c is not None]
    last_close = closes_1h[-1] if closes_1h else None
    atr_1h = compute_atr(rows_1h, 14)
    atr_pct_1h = round((atr_1h / last_close) * 100.0, 2) if (atr_1h and last_close) else None

    vols_1d = [_to_float(r.get("volume")) for r in rows_1d]
    vols_1d = [v for v in vols_1d if v is not None]
    vol_ratio_1d = None
    if len(vols_1d) >= 21:
        avg_vol = sum(vols_1d[-21:-1]) / 20.0
        if avg_vol > 0:
            vol_ratio_1d = round(vols_1d[-1] / avg_vol, 2)

    return {
        "last_price": round(last_close, 4) if last_close is not None else None,
        "atr_1h": round(atr_1h, 4) if atr_1h is not None else None,
        "atr_pct_1h": atr_pct_1h,
        "rsi_14_1h": compute_rsi(closes_1h, 14),
        "regime_1d": detect_regime_1d(rows_1d),
        "vol_ratio_1d": vol_ratio_1d,
        "rel_strength_20d_pct": compute_rel_strength_pct(rows_1d, bench_1d, 20) if bench_1d else None,
        "bars_1h_count": len(rows_1h),
        "bars_1d_count": len(rows_1d),
    }
