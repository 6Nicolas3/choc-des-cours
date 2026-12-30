from __future__ import annotations

from typing import Iterable, Optional


def _extract_closes(bars: Iterable[object]) -> list[float]:
    closes: list[float] = []
    for bar in bars:
        val = None
        if isinstance(bar, dict):
            for key in ("close", "c", "adj_close", "value"):
                if key in bar and bar[key] is not None:
                    val = bar[key]
                    break
        else:
            for attr in ("close", "c"):
                if hasattr(bar, attr):
                    v = getattr(bar, attr)
                    if v is not None:
                        val = v
                        break
        if val is not None:
            try:
                f = float(val)
                if f == f and f > 0:
                    closes.append(f)
            except (TypeError, ValueError):
                continue
    return closes


def compute_ema_1d(bars: Iterable[object], period: int = 20) -> Optional[float]:
    closes = _extract_closes(bars)
    if len(closes) < period:
        return None
    k = 2.0 / (period + 1.0)
    ema = sum(closes[:period]) / period
    for price in closes[period:]:
        ema = price * k + ema * (1.0 - k)
    return round(ema, 4)


def compute_rsi_1d(bars: Iterable[object], period: int = 14) -> Optional[float]:
    closes = _extract_closes(bars)
    if len(closes) <= period:
        return None

    gains: list[float] = []
    losses: list[float] = []
    for i in range(1, period + 1):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))

    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period

    for i in range(period + 1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gain = max(diff, 0.0)
        loss = max(-diff, 0.0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period

    if avg_loss == 0.0:
        return 100.0 if avg_gain > 0.0 else 50.0
    rs = avg_gain / avg_loss
    return round(100.0 - (100.0 / (1.0 + rs)), 2)


def compute_1d_indicators(bars_1d: Iterable[object]) -> dict[str, Optional[float]]:
    bars_list = list(bars_1d) if bars_1d else []
    return {
        "ema20_1d": compute_ema_1d(bars_list, period=20),
        "rsi_14_1d": compute_rsi_1d(bars_list, period=14),
    }
