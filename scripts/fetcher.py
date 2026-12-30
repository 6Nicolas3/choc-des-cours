import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, List, Tuple

from config import (
    CACHE_DIR,
    MAX_CREDITS_PER_RUN,
    MIN_REQUEST_INTERVAL_SEC,
)

API_BASE = "https://api.twelvedata.com/time_series"


class CreditBudgetExceeded(RuntimeError):
    pass


class TwelveDataFetcher:
    def __init__(self, api_key: str | None = None, max_credits: int = MAX_CREDITS_PER_RUN):
        self.api_key = (api_key or os.getenv("TWELVE_DATA_API_KEY", "")).strip()
        if not self.api_key:
            raise ValueError("TWELVE_DATA_API_KEY manquante")
        self.max_credits = max_credits
        self.credits_used = 0
        self._last_req_ts = 0.0
        CACHE_DIR.mkdir(parents=True, exist_ok=True)

    def _cache_path(self, symbol: str, interval: str) -> Path:
        safe_sym = symbol.replace("/", "_").replace(":", "_").upper()
        return CACHE_DIR / f"{safe_sym}_{interval}.json"

    def load_cache(self, symbol: str, interval: str) -> List[dict]:
        p = self._cache_path(symbol, interval)
        if not p.exists():
            return []
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def save_cache(self, symbol: str, interval: str, rows: List[dict]) -> None:
        p = self._cache_path(symbol, interval)
        dedup: Dict[str, dict] = {}
        for r in rows:
            dt = r.get("datetime")
            if dt:
                dedup[dt] = r
        ordered = [dedup[k] for k in sorted(dedup.keys())]
        p.write_text(json.dumps(ordered, ensure_ascii=False), encoding="utf-8")

    def _throttle(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last_req_ts
        if elapsed < MIN_REQUEST_INTERVAL_SEC:
            time.sleep(MIN_REQUEST_INTERVAL_SEC - elapsed)
        self._last_req_ts = time.monotonic()

    def fetch_incremental(
        self,
        symbol: str,
        interval: str,
        initial_outputsize: int = 1200,
        refresh_outputsize: int = 60,
    ) -> Tuple[List[dict], str]:
        cached = self.load_cache(symbol, interval)
        outputsize = refresh_outputsize if cached else initial_outputsize

        if self.credits_used >= self.max_credits:
            if cached:
                return cached, "cache_budget_cap"
            raise CreditBudgetExceeded(f"Budget atteint ({self.max_credits}) avant {symbol} {interval}")

        self._throttle()
        self.credits_used += 1

        params = urllib.parse.urlencode({
            "symbol": symbol,
            "interval": interval,
            "outputsize": outputsize,
            "order": "asc",
            "apikey": self.api_key,
        })
        url = f"{API_BASE}?{params}"

        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ChocDesCoursV2/2.0"})
            with urllib.request.urlopen(req, timeout=25) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            if cached:
                return cached, f"cache_net_err:{type(exc).__name__}"
            return [], f"err_net:{type(exc).__name__}"

        if isinstance(payload, dict) and payload.get("status") == "error":
            code = payload.get("code", "api_err")
            if cached:
                return cached, f"cache_api_{code}"
            return [], f"err_api_{code}"

        values = payload.get("values") if isinstance(payload, dict) else None
        if not isinstance(values, list) or not values:
            if cached:
                return cached, "cache_empty"
            return [], "err_empty"

        merged = cached + values
        self.save_cache(symbol, interval, merged)
        updated = self.load_cache(symbol, interval)
        return updated, "ok_inc" if cached else "ok_init"
