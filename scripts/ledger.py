import datetime as dt
import json
from pathlib import Path
from typing import Dict, List, Union

import config

DEFAULT_LEDGER = {
    "schema_version": "2.0",
    "open": [],
    "closed": [],
}


def _resolve_path(path: Union[str, Path, None]) -> Path:
    if path is not None:
        return Path(path)
    if hasattr(config, "LEDGER_PATH"):
        return Path(config.LEDGER_PATH)
    return Path(config.LEDGER_FILE)


def load_ledger(path: Union[str, Path, None] = None) -> dict:
    p = _resolve_path(path)
    if not p.exists():
        return {"schema_version": "2.0", "open": [], "closed": []}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("schema_version", "2.0")
            data.setdefault("open", [])
            data.setdefault("closed", [])
            return data
    except Exception:
        pass
    return {"schema_version": "2.0", "open": [], "closed": []}


def save_ledger(path: Union[str, Path, None], ledger: dict) -> None:
    p = _resolve_path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        json.dumps(ledger, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def reconcile_ledger(
    ledger: dict,
    latest_prices: Dict[str, float],
    now_iso: str,
    max_age_hours: int = 72,
) -> dict:
    open_pos: List[dict] = list(ledger.get("open", []))
    closed_pos: List[dict] = list(ledger.get("closed", []))
    still_open: List[dict] = []

    try:
        now_dt = dt.datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
    except Exception:
        now_dt = dt.datetime.now(dt.timezone.utc)

    for pos in open_pos:
        aid = pos.get("id")
        side = pos.get("side")
        entry = pos.get("entry")
        sl = pos.get("sl")
        tp1 = pos.get("tp1")
        price = latest_prices.get(aid)

        close_reason = None
        exit_price = price

        if isinstance(price, (int, float)) and isinstance(entry, (int, float)) and entry > 0:
            risk = abs(entry - sl) if isinstance(sl, (int, float)) and sl != entry else entry * 0.02
            if side == "long":
                if isinstance(sl, (int, float)) and price <= sl:
                    close_reason = "sl"
                elif isinstance(tp1, (int, float)) and price >= tp1:
                    close_reason = "tp1"
            elif side == "short":
                if isinstance(sl, (int, float)) and price >= sl:
                    close_reason = "sl"
                elif isinstance(tp1, (int, float)) and price <= tp1:
                    close_reason = "tp1"

            if close_reason is None:
                opened_raw = pos.get("opened_at")
                if isinstance(opened_raw, str):
                    try:
                        opened_dt = dt.datetime.fromisoformat(opened_raw.replace("Z", "+00:00"))
                        if (now_dt - opened_dt).total_seconds() >= max_age_hours * 3600:
                            close_reason = "timeout"
                    except Exception:
                        pass

            if close_reason is not None:
                raw_r = (
                    ((exit_price - entry) / risk)
                    if side == "long"
                    else ((entry - exit_price) / risk)
                )
                pnl_r = round(max(-2.0, min(5.0, raw_r)), 3)
                closed_pos.append({
                    **pos,
                    "status": "closed",
                    "close_reason": close_reason,
                    "exit_price": round(float(exit_price), 4),
                    "pnl_r": pnl_r,
                    "closed_at": now_iso,
                })
                continue

        still_open.append(pos)

    ledger["open"] = still_open
    ledger["closed"] = closed_pos[-500:]
    return ledger


def upsert_open_signals(ledger: dict, assets_out: List[dict], now_iso: str) -> dict:
    open_pos: List[dict] = list(ledger.get("open", []))
    open_ids = {p.get("id") for p in open_pos}

    for a in assets_out:
        if a.get("signal_status") != "trade":
            continue
        aid = a.get("id")
        if not aid or aid in open_ids:
            continue
        entry = a.get("suggested_entry")
        if not isinstance(entry, (int, float)):
            continue
        open_pos.append({
            "id": aid,
            "symbol": a.get("symbol"),
            "side": a.get("suggested_side"),
            "entry": float(entry),
            "sl": a.get("suggested_sl"),
            "tp1": a.get("suggested_tp1"),
            "tp2": a.get("suggested_tp2"),
            "edge_score": a.get("edge_score"),
            "confidence": a.get("prediction_confidence"),
            "status": "open",
            "opened_at": now_iso,
        })
        open_ids.add(aid)

    ledger["open"] = open_pos
    return ledger
