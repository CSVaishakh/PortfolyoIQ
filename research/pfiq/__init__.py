"""PortfolioIQ research package: dated generation, temporal evaluation,
federated simulation and portfolio backtesting for rebalancing-necessity
detection. See research/README.md."""

from pathlib import Path

RESEARCH = Path(__file__).resolve().parents[1]
REPO = RESEARCH.parent
MARKET_CSV = REPO / "apps" / "react-client" / "public" / "dataset" / "nifty50-15y.csv"
SPEC_PATH = REPO / "packages" / "model-contract" / "feature-spec.json"
PARITY_PATH = REPO / "packages" / "model-contract" / "parity-fixtures.json"

FEATURES = [
    "num_stocks", "max_stock_weight", "top3_concentration", "total_weight_drift",
    "portfolio_return", "portfolio_volatility", "sector_concentration",
    "days_since_last_rebalance", "market_return_30d", "market_volatility_30d",
    "market_drawdown_90d", "market_trend",
]
