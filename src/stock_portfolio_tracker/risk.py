"""Risk statistics computed on time-weighted (TWR) daily returns.

TWR returns neutralize deposits, so these statistics describe the behaviour of
the investments themselves and are directly comparable with benchmark indices.
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass

import numpy as np
import pandas as pd

from stock_portfolio_tracker.paths import app_writable_root

TRADING_DAYS = 252
RISK_FREE_CACHE_TTL_SECONDS = 60 * 60 * 12  # 12 hours

# Currency-matched short-term risk-free reference rates (annualized decimals).
# Portfolio TWR returns are measured in the report currency, so the hurdle rate
# r_f must match that same currency (NBP for PLN, US 3M T-Bill for USD, ECB for EUR).
DEFAULT_RISK_FREE_RATES: dict[str, float] = {
    "PLN": 0.0375,  # NBP reference rate (3.75%)
    "USD": 0.0435,  # US 3-Month Treasury Bill fallback (4.35%)
    "EUR": 0.0275,  # ECB deposit facility rate (2.75%)
}

DEFAULT_RISK_FREE_SOURCES: dict[str, str] = {
    "PLN": "NBP reference rate",
    "USD": "US 3M T-Bill",
    "EUR": "ECB deposit rate",
}


def resolve_risk_free_rate(
    currency: str = "PLN",
    *,
    use_live: bool = False,
    use_cache: bool = True,
) -> tuple[float, str]:
    """Return ``(annual_rate_decimal, source_label)`` matched to ``currency``.

    In offline/demo mode (``use_live=False``) returns deterministic reference rates
    without making network requests. When ``use_live=True`` and ``currency == "USD"``,
    attempts a cached Yahoo Finance ``^IRX`` (13-week US T-Bill) lookup with a safe
    fallback to ``DEFAULT_RISK_FREE_RATES["USD"]``.
    """
    curr = str(currency or "PLN").strip().upper()
    default_rate = DEFAULT_RISK_FREE_RATES.get(curr, DEFAULT_RISK_FREE_RATES["PLN"])
    default_source = DEFAULT_RISK_FREE_SOURCES.get(curr, DEFAULT_RISK_FREE_SOURCES["PLN"])

    if use_live and curr == "USD":
        cache_dir = app_writable_root() / "cache"
        cache_file = cache_dir / "rf_us3m_irx.json"
        if use_cache and cache_file.is_file():
            try:
                if (time.time() - cache_file.stat().st_mtime) < RISK_FREE_CACHE_TTL_SECONDS:
                    payload = json.loads(cache_file.read_text(encoding="utf-8"))
                    cached_pct = float(payload.get("rate_pct"))
                    if math.isfinite(cached_pct) and 0.0 <= cached_pct <= 15.0:
                        return round(cached_pct / 100.0, 6), "US 3M T-Bill (^IRX)"
            except Exception:
                pass
        try:
            import yfinance as yf

            hist = yf.Ticker("^IRX").history(period="5d")
            if isinstance(hist, pd.DataFrame) and not hist.empty and "Close" in hist.columns:
                close_vals = hist["Close"].dropna()
                if not close_vals.empty:
                    live_pct = float(close_vals.iloc[-1])
                    if math.isfinite(live_pct) and 0.0 <= live_pct <= 15.0:
                        live_pct = round(live_pct, 2)
                        if use_cache:
                            try:
                                cache_dir.mkdir(parents=True, exist_ok=True)
                                cache_file.write_text(
                                    json.dumps({"rate_pct": live_pct}), encoding="utf-8"
                                )
                            except OSError:
                                pass
                        return round(live_pct / 100.0, 6), "US 3M T-Bill (^IRX)"
        except Exception:
            pass

    return default_rate, default_source


@dataclass
class BenchmarkRelation:
    name: str
    beta: float | None
    alpha_annual: float | None
    correlation: float | None
    benchmark_return: float | None
    mean_portfolio: float | None = None
    mean_benchmark: float | None = None
    observations: int | None = None


@dataclass
class RiskStats:
    volatility_annual: float
    sharpe: float
    sortino: float
    max_drawdown: float
    max_drawdown_start: str | None
    max_drawdown_end: str | None
    calmar: float | None
    var_95_daily: float
    best_day: float
    worst_day: float
    best_month: float | None
    worst_month: float | None
    positive_months_pct: float | None
    skewness: float | None
    benchmarks: list[BenchmarkRelation]
    risk_free_annual: float = 0.0
    risk_free_source: str = ""


def monthly_returns(daily_returns: pd.Series) -> pd.Series:
    if daily_returns.empty:
        return pd.Series(dtype=float)
    return (1 + daily_returns).resample("ME").prod() - 1


def drawdown_from_returns(daily_returns: pd.Series) -> pd.Series:
    """Drawdown of the TWR wealth index (0 at peaks, negative below)."""
    if daily_returns.empty:
        return pd.Series(dtype=float)
    wealth = (1 + daily_returns).cumprod()
    return wealth / wealth.cummax().clip(lower=1.0) - 1


def _max_drawdown_details(
    daily_returns: pd.Series,
) -> tuple[float, pd.Timestamp | None, pd.Timestamp | None, float | None, float | None, bool]:
    """Return ``(mdd, start, end, peak_wealth, trough_wealth, peak_is_initial)``.

    When the portfolio declines from its initial baseline (wealth = 1.0) without
    ever exceeding 1.0 before the trough, the peak wealth is 1.0 (initial baseline)
    so that ``trough_wealth / peak_wealth - 1`` always matches ``mdd`` exactly.
    """
    drawdown = drawdown_from_returns(daily_returns)
    if drawdown.empty or drawdown.min() >= 0:
        return 0.0, None, None, None, None, False
    end = drawdown.idxmin()
    wealth = (1 + daily_returns).cumprod()
    trough_wealth = float(wealth.loc[end])
    prior = wealth.loc[:end]
    best_prior_val = float(prior.max())
    if best_prior_val < 1.0:
        return float(drawdown.min()), daily_returns.index[0], end, 1.0, trough_wealth, True
    start = prior.idxmax()
    return float(drawdown.min()), start, end, best_prior_val, trough_wealth, False


def _max_drawdown(
    daily_returns: pd.Series,
) -> tuple[float, pd.Timestamp | None, pd.Timestamp | None]:
    mdd, start, end, _peak, _trough, _is_init = _max_drawdown_details(daily_returns)
    return mdd, start, end


def _annualized_return(daily_returns: pd.Series) -> float | None:
    if daily_returns.empty:
        return None
    total = float((1 + daily_returns).prod())
    days = (daily_returns.index[-1] - daily_returns.index[0]).days
    if days < 30 or total <= 0:
        return None
    return total ** (365.25 / days) - 1


def _sharpe(returns: pd.Series, risk_free_annual: float = 0.0) -> float:
    if len(returns) < 2 or returns.std() == 0:
        return float("nan")
    excess = returns - risk_free_annual / TRADING_DAYS
    return float(np.sqrt(TRADING_DAYS) * excess.mean() / excess.std())


def _sortino(returns: pd.Series, risk_free_annual: float = 0.0) -> float:
    if returns.empty:
        return float("nan")
    excess = returns - risk_free_annual / TRADING_DAYS
    downside_deviation = float(np.sqrt(np.minimum(excess, 0).pow(2).mean()))
    if downside_deviation == 0:
        return float("nan")
    return float(np.sqrt(TRADING_DAYS) * excess.mean() / downside_deviation)


def _benchmark_relation(
    name: str,
    portfolio_returns: pd.Series,
    benchmark_series: pd.Series,
    risk_free_annual: float = 0.0,
) -> BenchmarkRelation:
    if benchmark_series.empty:
        return BenchmarkRelation(name, None, None, None, None)

    aligned_bench = benchmark_series.reindex(portfolio_returns.index, method="ffill").dropna()
    bench_returns = aligned_bench.pct_change().dropna()
    joined = pd.concat([portfolio_returns, bench_returns], axis=1, join="inner").dropna()
    benchmark_return = (
        float(aligned_bench.iloc[-1] / aligned_bench.iloc[0] - 1)
        if len(aligned_bench) > 1
        else None
    )

    if len(joined) < 5:
        return BenchmarkRelation(name, None, None, None, benchmark_return)

    cov = np.cov(joined.iloc[:, 0], joined.iloc[:, 1])
    if cov[1, 1] == 0:
        return BenchmarkRelation(name, None, None, None, benchmark_return)
    beta = float(cov[0, 1] / cov[1, 1])
    mean_portfolio = float(joined.iloc[:, 0].mean())
    mean_benchmark = float(joined.iloc[:, 1].mean())
    rf_daily = risk_free_annual / TRADING_DAYS
    # True CAPM Jensen's Alpha: [(r_p - r_f/252) - beta * (r_b - r_f/252)] * 252
    alpha = float(((mean_portfolio - rf_daily) - beta * (mean_benchmark - rf_daily)) * TRADING_DAYS)
    correlation = float(joined.iloc[:, 0].corr(joined.iloc[:, 1]))
    return BenchmarkRelation(
        name,
        beta,
        alpha,
        correlation,
        benchmark_return,
        mean_portfolio=mean_portfolio,
        mean_benchmark=mean_benchmark,
        observations=int(len(joined)),
    )


def compute_risk_stats(
    daily_returns: pd.Series,
    benchmarks: dict[str, pd.Series] | None = None,
    risk_free_annual: float = 0.0,
    risk_free_source: str = "",
) -> RiskStats:
    """Compute risk statistics from TWR daily returns.

    ``benchmarks`` maps display names to benchmark *price level* series.
    ``risk_free_annual`` is the annualized risk-free rate in the same currency
    as ``daily_returns`` (used in Sharpe, Sortino, and CAPM Jensen's Alpha).
    """
    daily_returns = daily_returns.replace([np.inf, -np.inf], np.nan).dropna()
    mdd, mdd_start, mdd_end = _max_drawdown(daily_returns)
    annual_return = _annualized_return(daily_returns)
    monthly = monthly_returns(daily_returns)

    relations = [
        _benchmark_relation(name, daily_returns, series, risk_free_annual=risk_free_annual)
        for name, series in (benchmarks or {}).items()
    ]

    return RiskStats(
        volatility_annual=float(daily_returns.std() * np.sqrt(TRADING_DAYS))
        if len(daily_returns) > 1
        else 0.0,
        sharpe=_sharpe(daily_returns, risk_free_annual),
        sortino=_sortino(daily_returns, risk_free_annual),
        max_drawdown=mdd,
        max_drawdown_start=mdd_start.date().isoformat() if mdd_start is not None else None,
        max_drawdown_end=mdd_end.date().isoformat() if mdd_end is not None else None,
        calmar=annual_return / abs(mdd) if annual_return is not None and mdd < 0 else None,
        var_95_daily=float(np.percentile(daily_returns, 5)) if not daily_returns.empty else 0.0,
        best_day=float(daily_returns.max()) if not daily_returns.empty else 0.0,
        worst_day=float(daily_returns.min()) if not daily_returns.empty else 0.0,
        best_month=float(monthly.max()) if not monthly.empty else None,
        worst_month=float(monthly.min()) if not monthly.empty else None,
        positive_months_pct=float((monthly > 0).mean()) if not monthly.empty else None,
        skewness=float(daily_returns.skew()) if len(daily_returns) > 2 else None,
        benchmarks=relations,
        risk_free_annual=float(risk_free_annual),
        risk_free_source=str(risk_free_source or ""),
    )
