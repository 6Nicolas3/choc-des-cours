from typing import Any, Dict, List

REQUIRED_TOP_KEYS = (
    "schema_version",
    "generated_at",
    "run_mode",
    "provider",
    "api_credits_used",
    "api_credits_budget",
    "market_regime_1d",
    "benchmark_symbol",
    "summary",
    "alerts",
    "assets",
    "fetch_statuses",
)

REQUIRED_SUMMARY_KEYS = (
    "assets_total",
    "signals_trade",
    "signals_watch",
    "signals_no_trade",
    "open_positions",
    "closed_trades",
    "win_rate_pct",
    "expectancy_r",
)


def validate_stats_payload(payload: Dict[str, Any]) -> List[str]:
    errors: List[str] = []

    if not isinstance(payload, dict):
        return ["payload must be a dict"]

    for key in REQUIRED_TOP_KEYS:
        if key not in payload:
            errors.append(f"missing top-level key: {key}")

    summary = payload.get("summary")
    if not isinstance(summary, dict):
        errors.append("summary must be a dict")
    else:
        for key in REQUIRED_SUMMARY_KEYS:
            if key not in summary:
                errors.append(f"missing summary key: {key}")

    if not isinstance(payload.get("alerts"), list):
        errors.append("alerts must be a list")

    assets = payload.get("assets")
    if not isinstance(assets, list) or not assets:
        errors.append("assets must be a non-empty list")
    else:
        for idx, asset in enumerate(assets):
            if not isinstance(asset, dict):
                errors.append(f"assets[{idx}] must be a dict")
                continue
            for key in ("id", "symbol", "signal_status"):
                if not asset.get(key):
                    errors.append(f"assets[{idx}] missing {key}")

    if not isinstance(payload.get("fetch_statuses"), dict):
        errors.append("fetch_statuses must be a dict")

    return errors
