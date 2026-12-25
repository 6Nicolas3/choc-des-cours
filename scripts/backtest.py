import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

API_KEY = os.environ.get("TWELVEDATA_API_KEY", "").strip()
OUT_PATH = Path("stats.json")

# Adapte cette liste selon les symboles acceptés par Twelve Data (ex. "AAPL", "MSFT", "TTE")
TICKERS = [
    "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "PLTR", "RIVN",
]

R_TARGET = 1.5
SL_PCT = 0.03
LOOKAHEAD_BARS = 40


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
    # Ordre chronologique (du plus ancien au plus récent)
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
    return cleaned if len(cleaned) >= LOOKAHEAD_BARS + 25 else None


def estimate_tp1_prob(bars):
    wins = 0
    total = 0
    closes = [b["close"] for b in bars]

    for i in range(20, len(bars) - LOOKAHEAD_BARS):
        ema20 = sum(closes[i - 20:i]) / 20.0
        entry = closes[i]
        if entry <= ema20:
            continue

        sl = entry * (1.0 - SL_PCT)
        tp1 = entry * (1.0 + SL_PCT * R_TARGET)

        outcome = None
        for b in bars[i + 1:i + 1 + LOOKAHEAD_BARS]:
            hit_sl = b["low"] <= sl
            hit_tp = b["high"] >= tp1
            if hit_sl and hit_tp:
                outcome = "loss"  # conservateur si les deux sont touchés sur la même bougie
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
    # Lissage léger (prior neutre 4/10 pour 1.5R)
    prob = (4.0 + wins) / (10.0 + total)
    return {
        "n": total,
        "wins": wins,
        "prob_tp1": round(prob, 4),
    }


def main():
    existing = {}
    if OUT_PATH.exists():
        try:
            existing = json.loads(OUT_PATH.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    tickers_out = dict(existing.get("tickers", {}))

    for sym in TICKERS:
        try:
            bars = fetch_series(sym, interval="1h", outputsize=500)
            res = estimate_tp1_prob(bars) if bars else None
            if res:
                tickers_out[sym] = res
        except Exception:
            # On garde l'ancienne valeur en cas d'erreur réseau/quota
            pass
        time.sleep(9)  # respecte la limite du plan gratuit par minute

    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "baseline_r": R_TARGET,
        "tickers": tickers_out,
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
