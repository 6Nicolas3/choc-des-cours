import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen
from zoneinfo import ZoneInfo

API_KEY = os.environ.get("TWELVEDATA_API_KEY", "").strip()
OUT_PATH = Path("stats.json")

TICKERS = [
    "RIVN", "SNAP", "PATH", "SOFI", "AAL", "INTC",
    "NU", "SMCI", "PLTR", "SOUN", "IONQ", "HOOD",
    "MARA", "NIO", "TTE", "KO", "PG", "JNJ",
    "GOOGL", "META", "MSFT", "AAPL", "AMZN", "TSLA", "NVDA",
]

R_TARGET = 1.5
R_TARGET_2 = 3.0
ATR_PERIOD = 14
ATR_MULT_SL = 1.5
RSI_PERIOD = 14
EMA_PERIOD = 20
LOOKAHEAD_BARS = 40
STEP_BARS = 5
SLEEP_SECONDS = 10
PARIS_TZ = ZoneInfo("Europe/Paris")


def fetch_json(url: str):
    with urlopen(url, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_series(symbol: str, interval: str, outputsize: int, min_bars: int):
    params = urlencode({
        "symbol": symbol,
        "interval": interval,
        "outputsize": outputsize,
        "apikey": API_KEY,
    })
    data = fetch_json(f"https://api.twelvedata.com/time_series?{params}")
    if data.get("status") != "ok" or "values" not in data:
        msg = data.get("message", "réponse invalide")
        raise RuntimeError(f"Twelve Data ({interval}): {msg}")

    rows = list(reversed(data["values"]))
    cleaned = []
    for r in rows:
        try:
            vol_raw = r.get("volume", 0)
            volume = float(vol_raw) if vol_raw not in (None, "") else 0.0
            cleaned.append({
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"]),
                "volume": volume,
            })
        except (KeyError, ValueError):
            continue

    return cleaned if len(cleaned) >= min_bars else None


def compute_ema(values, period: int = EMA_PERIOD):
    if len(values) < period:
        return None
    k = 2.0 / (period + 1.0)
    ema = sum(values[:period]) / period
    for v in values[period:]:
        ema = (v - ema) * k + ema
    return ema


def compute_atr(bars, idx: int, period: int = ATR_PERIOD):
    if idx < period:
        return 0.0
    trs = []
    for j in range(idx - period + 1, idx + 1):
        high = bars[j]["high"]
        low = bars[j]["low"]
        prev_close = bars[j - 1]["close"]
        tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
        trs.append(tr)
    return sum(trs) / len(trs) if trs else 0.0


def compute_rsi(closes, period: int = RSI_PERIOD):
    if len(closes) <= period:
        return None
    gains = []
    losses = []
    for i in range(len(closes) - period, len(closes)):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return round(100.0 - (100.0 / (1.0 + rs)), 2)


def simulate_side(bars, side: str):
    wins = 0
    total = 0
    closes = [b["close"] for b in bars]
    start_idx = max(ATR_PERIOD, EMA_PERIOD)

    i = start_idx
    while i < len(bars) - LOOKAHEAD_BARS:
        ema20 = compute_ema(closes[:i], EMA_PERIOD)
        entry = closes[i]
        if ema20 is None:
            i += 1
            continue

        if side == "long" and entry <= ema20:
            i += 1
            continue
        if side == "short" and entry >= ema20:
            i += 1
            continue

        atr = compute_atr(bars, i, ATR_PERIOD)
        sl_dist = max(entry * 0.012, min(atr * ATR_MULT_SL, entry * 0.08))
        if sl_dist <= 0:
            i += 1
            continue

        if side == "long":
            sl = entry - sl_dist
            tp1 = entry + sl_dist * R_TARGET
        else:
            sl = entry + sl_dist
            tp1 = entry - sl_dist * R_TARGET

        outcome = None
        for b in bars[i + 1:i + 1 + LOOKAHEAD_BARS]:
            if side == "long":
                hit_sl = b["low"] <= sl
                hit_tp = b["high"] >= tp1
            else:
                hit_sl = b["high"] >= sl
                hit_tp = b["low"] <= tp1

            if hit_sl:
                outcome = "loss"
                break
            if hit_tp:
                outcome = "win"
                break

        if outcome is not None:
            total += 1
            if outcome == "win":
                wins += 1
            i += STEP_BARS
        else:
            i += 1

    if total == 0:
        return None
    return {
        "n": total,
        "wins": wins,
        "prob_tp1": round(wins / total, 4),
    }


def estimate_tp1_probs(bars):
    long_res = simulate_side(bars, "long")
    short_res = simulate_side(bars, "short")
    if not long_res and not short_res:
        return None

    payload = {
        "sample_mode": "long_short_step5",
        "n_long": long_res["n"] if long_res else 0,
        "wins_long": long_res["wins"] if long_res else 0,
        "prob_tp1_long": long_res["prob_tp1"] if long_res else None,
        "n_short": short_res["n"] if short_res else 0,
        "wins_short": short_res["wins"] if short_res else 0,
        "prob_tp1_short": short_res["prob_tp1"] if short_res else None,
    }
    if long_res:
        payload["n"] = long_res["n"]
        payload["wins"] = long_res["wins"]
        payload["prob_tp1"] = long_res["prob_tp1"]
    else:
        payload["n"] = short_res["n"]
        payload["wins"] = short_res["wins"]
        payload["prob_tp1"] = short_res["prob_tp1"]
    return payload


def compute_1h_snapshot(bars):
    closes = [b["close"] for b in bars]
    last_close = closes[-1]
    atr_1h = compute_atr(bars, len(bars) - 1, ATR_PERIOD)
    atr_pct = (atr_1h / last_close) * 100.0 if last_close else 0.0
    return {
        "last_close_1h": round(last_close, 4),
        "atr_14_1h": round(atr_1h, 4),
        "atr_pct_1h": round(atr_pct, 2),
        "rsi_14_1h": compute_rsi(closes, RSI_PERIOD),
    }


def compute_1d_snapshot(bars_1d):
    closes = [b["close"] for b in bars_1d]
    vols = [b["volume"] for b in bars_1d]
    last_close = closes[-1]
    ema20_1d = compute_ema(closes, EMA_PERIOD)
    ema20_prev = compute_ema(closes[:-5], EMA_PERIOD) if len(closes) > EMA_PERIOD + 5 else ema20_1d
    atr_1d = compute_atr(bars_1d, len(bars_1d) - 1, ATR_PERIOD)

    window_20 = bars_1d[-20:] if len(bars_1d) >= 20 else bars_1d
    support_1d = min(b["low"] for b in window_20)
    resistance_1d = max(b["high"] for b in window_20)

    ema_ext_pct_1d = None
    regime_1d = "neutre"
    if ema20_1d:
        ema_ext_pct_1d = round(((last_close - ema20_1d) / ema20_1d) * 100.0, 2)
        slope_up = ema20_prev is not None and ema20_1d > ema20_prev
        slope_down = ema20_prev is not None and ema20_1d < ema20_prev
        if last_close > ema20_1d and slope_up:
            regime_1d = "hausse"
        elif last_close < ema20_1d and slope_down:
            regime_1d = "baisse"

    vol_ratio_1d = None
    vol_is_closed_bar = False
    if len(vols) >= 22:
        avg_vol_20 = sum(vols[-22:-2]) / 20.0
        if avg_vol_20 > 0:
            vol_ratio_1d = round(vols[-2] / avg_vol_20, 2)
            vol_is_closed_bar = True

    return {
        "last_close_1d": round(last_close, 4),
        "ema20_1d": round(ema20_1d, 4) if ema20_1d is not None else None,
        "ema_ext_pct_1d": ema_ext_pct_1d,
        "atr_14_1d": round(atr_1d, 4),
        "support_1d": round(support_1d, 4),
        "resistance_1d": round(resistance_1d, 4),
        "rsi_14_1d": compute_rsi(closes, RSI_PERIOD),
        "regime_1d": regime_1d,
        "vol_ratio_1d": vol_ratio_1d,
        "vol_is_closed_bar": vol_is_closed_bar,
    }


def build_prediction_levels(entry: dict):
    ref_price = entry.get("last_close_1h") or entry.get("last_close_1d")
    if not ref_price or ref_price <= 0:
        return {}

    p_long = entry.get("prob_tp1_long")
    p_short = entry.get("prob_tp1_short")
    regime = entry.get("regime_1d", "neutre")

    score_long = (p_long * 100 if isinstance(p_long, (int, float)) else 35) + (12 if regime == "hausse" else 0)
    score_short = (p_short * 100 if isinstance(p_short, (int, float)) else 35) + (12 if regime == "baisse" else 0)

    if abs(score_long - score_short) < 5:
        side = "short" if regime == "baisse" else "long"
    else:
        side = "long" if score_long >= score_short else "short"

    atr = entry.get("atr_14_1h") or entry.get("atr_14_1d") or (ref_price * 0.025)
    sl_dist = max(ref_price * 0.012, min(atr * ATR_MULT_SL, ref_price * 0.08))

    if side == "long":
        sl = ref_price - sl_dist
        tp1 = ref_price + sl_dist * R_TARGET
        tp2 = ref_price + sl_dist * R_TARGET_2
    else:
        sl = ref_price + sl_dist
        tp1 = ref_price - sl_dist * R_TARGET
        tp2 = ref_price - sl_dist * R_TARGET_2

    chosen_prob = p_short if side == "short" else p_long
    confidence = "faible"
    if isinstance(chosen_prob, (int, float)):
        if chosen_prob >= 0.45:
            confidence = "eleve"
        elif chosen_prob >= 0.36:
            confidence = "moyen"

    return {
        "suggested_side": side,
        "suggested_entry": round(ref_price, 4),
        "suggested_sl": round(max(0.01, sl), 4),
        "suggested_tp1": round(max(0.01, tp1), 4),
        "suggested_tp2": round(max(0.01, tp2), 4),
        "prediction_confidence": confidence,
    }


def fetch_fx_usd_eur():
    params = urlencode({"symbol": "USD/EUR", "apikey": API_KEY})
    data = fetch_json(f"https://api.twelvedata.com/price?{params}")
    try:
        return round(float(data["price"]), 4)
    except (KeyError, TypeError, ValueError):
        return None


def main():
    if not API_KEY:
        raise RuntimeError("TWELVEDATA_API_KEY manquante : arrêt avant d'écraser stats.json")

    existing = {}
    if OUT_PATH.exists():
        try:
            existing = json.loads(OUT_PATH.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    tickers_out = dict(existing.get("tickers", {}))
    ok_count = skip_count = err_count = 0

    for idx, sym in enumerate(TICKERS):
        try:
            min_1h = max(ATR_PERIOD, EMA_PERIOD, RSI_PERIOD + 1) + LOOKAHEAD_BARS + 5
            bars_1h = fetch_series(sym, "1h", 500, min_1h)
            res = estimate_tp1_probs(bars_1h) if bars_1h else None

            if not res:
                skip_count += 1
                print(f"[SKIP] {sym}: données 1h insuffisantes")
            else:
                entry = dict(tickers_out.get(sym, {}))
                entry.update(res)
                entry.update(compute_1h_snapshot(bars_1h))

                time.sleep(SLEEP_SECONDS)
                bars_1d = fetch_series(sym, "1day", 120, EMA_PERIOD + 10)
                if bars_1d:
                    entry.update(compute_1d_snapshot(bars_1d))

                entry.update(build_prediction_levels(entry))
                tickers_out[sym] = entry
                ok_count += 1
                print(
                    f"[OK] {sym}: side={entry.get('suggested_side')} "
                    f"L={entry.get('prob_tp1_long')}(n={entry.get('n_long')}) "
                    f"S={entry.get('prob_tp1_short')}(n={entry.get('n_short')}) "
                    f"reg={entry.get('regime_1d')}"
                )
        except Exception as exc:
            err_count += 1
            print(f"[ERR] {sym}: {exc} (ancien score conservé)")

        if idx < len(TICKERS) - 1:
            time.sleep(SLEEP_SECONDS)

    fx_usd_eur = None
    try:
        fx_usd_eur = fetch_fx_usd_eur()
    except Exception as exc:
        print(f"[WARN] FX USD/EUR indisponible: {exc}")

    now_utc = datetime.now(timezone.utc)
    now_paris = now_utc.astimezone(PARIS_TZ)

    payload = {
        "updated_at": now_utc.isoformat(),
        "updated_at_cet": now_paris.strftime("%d/%m/%Y %H:%M %Z"),
        "baseline_r": R_TARGET,
        "model": "atr_1h_v2_raw_ls",
        "fx_usd_eur": fx_usd_eur if fx_usd_eur is not None else existing.get("fx_usd_eur"),
        "summary": {"ok": ok_count, "skip": skip_count, "err": err_count},
        "tickers": tickers_out,
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
