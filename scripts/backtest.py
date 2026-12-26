import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

API_KEY = os.environ.get("TWELVEDATA_API_KEY", "").strip()
OUT_PATH = Path("stats.json")

# 18 actions de ta watchlist (USDEUR et EURUSD restent en repères visuels dans TradingView)
TICKERS = [
    "RIVN", "SNAP", "PATH", "SOFI", "AAL", "INTC",
    "NU", "SMCI", "PLTR", "SOUN", "IONQ", "HOOD",
    "MARA", "NIO", "TTE", "KO", "PG", "JNJ",
]

R_TARGET = 1.5
ATR_PERIOD = 14
ATR_MULT_SL = 1.5
LOOKAHEAD_BARS = 40
SLEEP_SECONDS = 9


def fetch_series(symbol: str, interval: str = "1h", outputsize: int = 500):
    if not API_KEY:
        return None
    params = urlencode({
        "symbol": symbol,
        "interval": interval,
        "outputsize": outputsize,
        "apikey": API_KEY,
    })
    url = f"https://api.twelvedata.com/time_series?{params}"
    with urlopen(url, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if data.get("status") != "ok" or "values" not in data:
        return None
    rows = list(reversed(data["values"]))
    cleaned = []
    for r in rows:
        try:
            cleaned.append({
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"]),
            })
        except (KeyError, ValueError):
            continue
    min_bars = max(ATR_PERIOD, 20) + LOOKAHEAD_BARS + 5
    return cleaned if len(cleaned) >= min_bars else None


def compute_atr(bars, idx: int, period: int = ATR_PERIOD):
    trs = []
    for j in range(idx - period + 1, idx + 1):
        high = bars[j]["high"]
        low = bars[j]["low"]
        prev_close = bars[j - 1]["close"]
        tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
        trs.append(tr)
    return sum(trs) / len(trs) if trs else 0.0


def estimate_tp1_prob(bars):
    wins = 0
    total = 0
    closes = [b["close"] for b in bars]
    start_idx = max(ATR_PERIOD, 20)

    for i in range(start_idx, len(bars) - LOOKAHEAD_BARS):
        ema20 = sum(closes[i - 20:i]) / 20.0
        entry = closes[i]
        if entry <= ema20:
            continue

        atr = compute_atr(bars, i, ATR_PERIOD)
        sl_dist = atr * ATR_MULT_SL
        # Garde-fou anti-bruit (entre 1.2 % et 8 % du prix)
        sl_dist = max(entry * 0.012, min(sl_dist, entry * 0.08))
        if sl_dist <= 0:
            continue

        sl = entry - sl_dist
        tp1 = entry + sl_dist * R_TARGET

        outcome = None
        for b in bars[i + 1:i + 1 + LOOKAHEAD_BARS]:
            hit_sl = b["low"] <= sl
            hit_tp = b["high"] >= tp1
            if hit_sl and hit_tp:
                outcome = "loss"
                break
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

    if total == 0:
        return None

    prob = (4.0 + wins) / (10.0 + total)
    return {
        "n": total,
        "wins": wins,
        "prob_tp1": round(prob, 4),
    }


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

    for idx, sym in enumerate(TICKERS):
        try:
            bars = fetch_series(sym, interval="1h", outputsize=500)
            res = estimate_tp1_prob(bars) if bars else None
            if res:
                tickers_out[sym] = res
                print(f"[OK] {sym}: prob_tp1={res['prob_tp1']} (n={res['n']})")
            else:
                print(f"[SKIP] {sym}: pas de données exploitables (ancien score conservé)")
        except Exception as exc:
            print(f"[ERR] {sym}: {exc} (ancien score conservé)")

        if idx < len(TICKERS) - 1:
            time.sleep(SLEEP_SECONDS)

    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "baseline_r": R_TARGET,
        "model": "atr_1h_v1",
        "tickers": tickers_out,
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
