import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

API_KEY = os.environ.get("TWELVEDATA_API_KEY", "").strip()
OUT_PATH = Path("stats.json")

TICKERS = [
    "RIVN", "SNAP", "PATH", "SOFI", "AAL", "INTC",
    "NU", "SMCI", "PLTR", "SOUN", "IONQ", "HOOD",
    "MARA", "NIO", "TTE", "KO", "PG", "JNJ",
    "GOOGL", "META", "MSFT", "AAPL", "AMZN", "TSLA", "NVDA",
]

R_TARGET = 1.5
ATR_PERIOD = 14
ATR_MULT_SL = 1.5
RSI_PERIOD = 14
EMA_PERIOD = 20
LOOKAHEAD_BARS = 40
SLEEP_SECONDS = 10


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


def estimate_tp1_prob(bars):
    wins = 0
    total = 0
    closes = [b["close"] for b in bars]
    start_idx = max(ATR_PERIOD, EMA_PERIOD)

    for i in range(start_idx, len(bars) - LOOKAHEAD_BARS):
        ema20 = compute_ema(closes[:i], EMA_PERIOD)
        entry = closes[i]
        if ema20 is None or entry <= ema20:
            continue

        atr = compute_atr(bars, i, ATR_PERIOD)
        sl_dist = max(entry * 0.012, min(atr * ATR_MULT_SL, entry * 0.08))
        if sl_dist <= 0:
            continue

        sl = entry - sl_dist
        tp1 = entry + sl_dist * R_TARGET

        outcome = None
        for b in bars[i + 1:i + 1 + LOOKAHEAD_BARS]:
            hit_sl = b["low"] <= sl
            hit_tp = b["high"] >= tp1
            if hit_sl or (hit_sl and hit_tp):
                outcome = "loss"
                break
            if hit_tp:
                outcome = "win"
                break

        if outcome is not None:
            total += 1
            if outcome == "win":
                wins += 1

    if total == 0:
        return None

    prob = (4.0 + wins) / (10.0 + total)
    return {
        "n": total,
        "wins": wins,
        "prob_tp1": round(prob, 4),
    }


def compute_1h_snapshot(bars):
    closes = [b["close"] for b in bars]
    last_close = closes[-1]
    atr_pct = (compute_atr(bars, len(bars) - 1, ATR_PERIOD) / last_close) * 100.0 if last_close else 0.0
    return {
        "last_close_1h": round(last_close, 4),
        "atr_pct_1h": round(atr_pct, 2),
        "rsi_14_1h": compute_rsi(closes, RSI_PERIOD),
    }


def compute_1d_snapshot(bars_1d):
    closes = [b["close"] for b in bars_1d]
    vols = [b["volume"] for b in bars_1d]
    last_close = closes[-1]
    ema20_1d = compute_ema(closes, EMA_PERIOD)
    ema20_prev = compute_ema(closes[:-5], EMA_PERIOD) if len(closes) > EMA_PERIOD + 5 else ema20_1d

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

    avg_vol_20 = sum(vols[-21:-1]) / 20.0 if len(vols) >= 21 else 0.0
    vol_ratio_1d = round(vols[-1] / avg_vol_20, 2) if avg_vol_20 > 0 else None

    return {
        "last_close_1d": round(last_close, 4),
        "ema20_1d": round(ema20_1d, 4) if ema20_1d is not None else None,
        "ema_ext_pct_1d": ema_ext_pct_1d,
        "rsi_14_1d": compute_rsi(closes, RSI_PERIOD),
        "regime_1d": regime_1d,
        "vol_ratio_1d": vol_ratio_1d,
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
            res = estimate_tp1_prob(bars_1h) if bars_1h else None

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

                tickers_out[sym] = entry
                ok_count += 1
                print(
                    f"[OK] {sym}: prob={entry['prob_tp1']} (n={entry['n']}) "
                    f"1D_EMA20={entry.get('ema20_1d')} ext={entry.get('ema_ext_pct_1d')}% "
                    f"RSI1D={entry.get('rsi_14_1d')} reg={entry.get('regime_1d')}"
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

    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "baseline_r": R_TARGET,
        "model": "atr_1h_v1",
        "fx_usd_eur": fx_usd_eur if fx_usd_eur is not None else existing.get("fx_usd_eur"),
        "summary": {"ok": ok_count, "skip": skip_count, "err": err_count},
        "tickers": tickers_out,
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
