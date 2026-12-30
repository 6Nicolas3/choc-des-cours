from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
CACHE_DIR = DATA_DIR / "cache"
LEDGER_FILE = DATA_DIR / "predictions_ledger.json"
LEDGER_PATH = LEDGER_FILE
OUTPUT_FILE = DATA_DIR / "stats.json"

SCHEMA_VERSION = "2.0"
RUN_MODE = "github_actions_free"
BENCHMARK_SYMBOL = "SPY"

MAX_CREDITS_PER_RUN = 53
MIN_REQUEST_INTERVAL_SEC = 8.0

ASSETS = [
    {"id": "eurusd", "symbol": "EUR/USD", "name": "Euro / U.S. Dollar", "category": "forex"},
    {"id": "rivn", "symbol": "RIVN", "name": "Rivian Automotive", "category": "stocks"},
    {"id": "snap", "symbol": "SNAP", "name": "Snap", "category": "stocks"},
    {"id": "path", "symbol": "PATH", "name": "UiPath", "category": "stocks"},
    {"id": "sofi", "symbol": "SOFI", "name": "SoFi Technologies", "category": "stocks"},
    {"id": "aal", "symbol": "AAL", "name": "American Airlines Group", "category": "stocks"},
    {"id": "intc", "symbol": "INTC", "name": "Intel Corporation", "category": "stocks"},
    {"id": "nu", "symbol": "NU", "name": "Nu Holdings", "category": "stocks"},
    {"id": "smci", "symbol": "SMCI", "name": "Super Micro Computer", "category": "stocks"},
    {"id": "pltr", "symbol": "PLTR", "name": "Palantir Technologies", "category": "stocks"},
    {"id": "soun", "symbol": "SOUN", "name": "SoundHound AI", "category": "stocks"},
    {"id": "ionq", "symbol": "IONQ", "name": "IonQ", "category": "stocks"},
    {"id": "hood", "symbol": "HOOD", "name": "Robinhood Markets", "category": "stocks"},
    {"id": "mara", "symbol": "MARA", "name": "MARA Holdings", "category": "stocks"},
    {"id": "nio", "symbol": "NIO", "name": "NIO", "category": "stocks"},
    {"id": "tte", "symbol": "TTE", "name": "TotalEnergies SE", "category": "stocks"},
    {"id": "ko", "symbol": "KO", "name": "Coca-Cola Company", "category": "stocks"},
    {"id": "pg", "symbol": "PG", "name": "Procter & Gamble Company", "category": "stocks"},
    {"id": "jnj", "symbol": "JNJ", "name": "Johnson & Johnson", "category": "stocks"},
    {"id": "googl", "symbol": "GOOGL", "name": "Alphabet", "category": "stocks"},
    {"id": "meta", "symbol": "META", "name": "Meta Platforms", "category": "stocks"},
    {"id": "msft", "symbol": "MSFT", "name": "Microsoft Corporation", "category": "stocks"},
    {"id": "aapl", "symbol": "AAPL", "name": "Apple", "category": "stocks"},
    {"id": "amzn", "symbol": "AMZN", "name": "Amazon.com", "category": "stocks"},
    {"id": "tsla", "symbol": "TSLA", "name": "Tesla", "category": "stocks"},
    {"id": "nvda", "symbol": "NVDA", "name": "NVIDIA Corporation", "category": "stocks"},
]

PRIOR_STRENGTH = 10.0
PRIOR_WIN_RATE = 0.5
SLIPPAGE_R = 0.05

MIN_TRADES_FOR_SIGNAL = 15
MIN_WILSON_LB_TRADE = 0.42
MIN_EXPECTANCY_R_TRADE = 0.10
MIN_OOS_PROB_TRADE = 0.45
