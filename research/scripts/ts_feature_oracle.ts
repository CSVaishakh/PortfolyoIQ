/**
 * TypeScript oracle for the cross-runtime feature tests.
 *
 * Reads a JSON request on stdin and evaluates it with the PRODUCTION client
 * functions (apps/react-client/lib), so the Python research generator is tested
 * against the code users actually run, not against a re-statement of it.
 *
 * Request: { marketIdx: number[], portfolios: {holdings: {...}[]}[] }
 * Response: { market: (number[] | null)[], portfolio: number[][], scaler: {mean, std} }
 */
import { readFileSync } from "node:fs";
import { computeMarketFeatures, parseNiftyCSV } from "../../apps/react-client/lib/marketData";
import { computePortfolioFeatures, SCALER_MEAN, SCALER_STD } from "../../apps/react-client/lib/featureEngineering";

const req = JSON.parse(readFileSync(0, "utf8"));
const csv = readFileSync(new URL("../../apps/react-client/public/dataset/nifty50-15y.csv", import.meta.url), "utf8");
const rows = parseNiftyCSV(csv);

const market = (req.marketIdx as number[]).map((i) => {
  const f = computeMarketFeatures(rows, i);
  return f ? [f.market_return_30d, f.market_volatility_30d, f.market_drawdown_90d, f.market_trend] : null;
});

const portfolio = (req.portfolios as { holdings: any[] }[]).map((p) => {
  const pf = computePortfolioFeatures(p.holdings);
  return [pf.num_stocks, pf.max_stock_weight, pf.top3_concentration, pf.total_weight_drift,
    pf.portfolio_return, pf.portfolio_volatility, pf.sector_concentration];
});

process.stdout.write(JSON.stringify({
  nRows: rows.length,
  firstDate: rows[0]!.date.toISOString(),
  market,
  portfolio,
  scaler: { mean: SCALER_MEAN, std: SCALER_STD },
}));
