"""Structured definitions, offline typeset math formulas, examples, and reference ranges for KPIs."""

from __future__ import annotations

from dataclasses import asdict, dataclass


def _frac(num: str, den: str) -> str:
    return (
        f"<span class='m-frac'>"
        f"<span class='m-num'>{num}</span>"
        f"<span class='m-den'>{den}</span>"
        f"</span>"
    )


def _sqrt(radicand: str) -> str:
    return (
        "<span class='m-sqrt'>"
        "<svg class='m-sqrt-sym' viewBox='0 0 22 100' preserveAspectRatio='none' aria-hidden='true'>"
        "<polyline points='1,56 8,96 20,2 22,2' fill='none' stroke='currentColor' "
        "stroke-width='6' vector-effect='non-scaling-stroke' stroke-linecap='round' stroke-linejoin='round'/>"
        "</svg>"
        f"<span class='m-sqrt-body'>{radicand}</span>"
        "</span>"
    )


def _bigop(glyph: str, sub: str = "", sup: str = "") -> str:
    sup_html = (
        f"<span class='m-lim-sup'>{sup}</span>" if sup else "<span class='m-lim-empty'></span>"
    )
    sub_html = (
        f"<span class='m-lim-sub'>{sub}</span>" if sub else "<span class='m-lim-empty'></span>"
    )
    return (
        f"<span class='m-bigop'>{sup_html}<span class='m-op-glyph'>{glyph}</span>{sub_html}</span>"
    )


def _under(op: str, sub: str) -> str:
    return (
        f"<span class='m-underop'>"
        f"<span class='m-op-word'>{op}</span>"
        f"<span class='m-lim-sub'>{sub}</span>"
        f"</span>"
    )


def _v(sym: str, sub: str = "", sup: str = "", bar: bool = False) -> str:
    core = f"<span class='m-bar-over'>{sym}</span>" if bar else sym
    tail = ""
    if sub and sup:
        tail = f"<span class='m-scripts'><sup>{sup}</sup><sub>{sub}</sub></span>"
    elif sub:
        tail = f"<sub>{sub}</sub>"
    elif sup:
        tail = f"<sup>{sup}</sup>"
    return f"<span class='m-var'>{core}</span>{tail}"


def _t(label: str, sub: str = "", sup: str = "") -> str:
    tail = ""
    if sub and sup:
        tail = f"<span class='m-scripts'><sup>{sup}</sup><sub>{sub}</sub></span>"
    elif sub:
        tail = f"<sub>{sub}</sub>"
    elif sup:
        tail = f"<sup>{sup}</sup>"
    return f"<span class='m-rm'>{label}</span>{tail}"


def _abs(inner: str) -> str:
    return f"<span class='m-abs'>{inner}</span>"


def _paren(inner: str) -> str:
    return f"<span class='m-delim'>(</span>{inner}<span class='m-delim'>)</span>"


def _eq(lhs: str, rhs: str) -> str:
    return f"<div class='m-expr' role='math'>{lhs}<span class='m-rel'>=</span>{rhs}</div>"


@dataclass(frozen=True)
class MetricRange:
    band: str
    meaning: str
    tone: str = "neutral"  # "pos" | "neutral" | "neg"


@dataclass(frozen=True)
class MetricDefinition:
    key: str
    title: str
    formula: str
    formula_html: str
    explanation: str
    example: str
    ranges: tuple[MetricRange, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "key": self.key,
            "title": self.title,
            "formula": self.formula,
            "formula_html": self.formula_html,
            "explanation": self.explanation,
            "example": self.example,
            "ranges": [asdict(r) for r in self.ranges],
        }


METRIC_DEFINITIONS: dict[str, MetricDefinition] = {
    "nav": MetricDefinition(
        key="nav",
        title="Portfolio Net Asset Value (NAV)",
        formula="NAV = Cash + sum_i (Shares_i * Price_i * FX_i)",
        formula_html=_eq(
            _t("NAV"),
            f"{_t('Cash')} <span class='m-bin'>+</span> "
            f"{_bigop('&sum;', 'i=1', 'M')} "
            f"{_paren(_t('Shares', 'i') + ' &middot; ' + _t('Price', 'i') + ' &middot; ' + _t('FX', 'i'))}",
        ),
        explanation=(
            "Measures the total liquidation value of all cash and open holdings across your "
            "accounts on the valuation date, translated into the selected report currency."
        ),
        example=(
            "If you hold 10 shares of MSFT at $400 ($4,000) plus $500 uninvested cash ($4,500 "
            "total) and USD/PLN is 4.00, your PLN Portfolio NAV is 18,000.00 PLN."
        ),
        ranges=(
            MetricRange(
                "NAV > Net Deposits", "Portfolio has generated a cumulative net gain", "pos"
            ),
            MetricRange(
                "NAV < Net Deposits", "Market value is below net contributed capital", "neg"
            ),
        ),
    ),
    "contributions": MetricDefinition(
        key="contributions",
        title="Gross Contributions",
        formula="Gross Contributions = sum_{k in inbound} Deposit_k",
        formula_html=_eq(
            _t("Contributions", "gross"),
            f"{_bigop('&sum;', 'k &isin; inbound')} {_t('Deposit', 'k')}",
        ),
        explanation=(
            "Tracks the total external cash funded into your brokerage accounts from outside "
            "sources. Internal currency transfers between your own XTB sub-accounts are excluded "
            "so capital is never double-counted."
        ),
        example=(
            "Depositing 10,000 PLN in January and converting 4,000 PLN into your USD sub-account "
            "in March still records 10,000 PLN in gross contributions (not 14,000 PLN)."
        ),
        ranges=(
            MetricRange(
                "Steady monthly inflows", "Supports dollar-cost averaging across cycles", "pos"
            ),
            MetricRange(
                "Single lump-sum inflow", "Performance depends more on entry valuation", "neutral"
            ),
        ),
    ),
    "profit_loss": MetricDefinition(
        key="profit_loss",
        title="Total Profit / Loss",
        formula="Profit / Loss = NAV + Withdrawals - Gross Contributions",
        formula_html=_eq(
            _t("P&amp;L"),
            f"{_t('NAV')} <span class='m-bin'>+</span> {_t('Withdrawals')} "
            f"<span class='m-bin'>&minus;</span> {_t('Contributions', 'gross')}",
        ),
        explanation=(
            "Shows how much total wealth your portfolio has added or lost in monetary terms after "
            "accounting for every deposit and withdrawal, including realized trades, unrealized "
            "positions, dividends, interest, fees, and currency movements."
        ),
        example=(
            "If you deposited 50,000 PLN, withdrew 5,000 PLN to your bank, and your account is "
            "currently worth 58,000 PLN, your total profit is 58,000 + 5,000 − 50,000 = +13,000 PLN."
        ),
        ranges=(
            MetricRange("> 0", "Net wealth creation above contributed capital", "pos"),
            MetricRange("= 0", "Break-even relative to cash funded", "neutral"),
            MetricRange("< 0", "Cumulative capital loss across open and closed assets", "neg"),
        ),
    ),
    "roi": MetricDefinition(
        key="roi",
        title="Return on Contributed Capital (ROI)",
        formula="ROI = (NAV + Withdrawals - Gross Contributions) / Gross Contributions",
        formula_html=_eq(
            _t("ROI"),
            _frac(
                f"{_t('NAV')} <span class='m-bin'>+</span> {_t('Withdrawals')} "
                f"<span class='m-bin'>&minus;</span> {_t('Contributions', 'gross')}",
                _t("Contributions", "gross"),
            ),
        ),
        explanation=(
            "Measures total monetary profit as a percentage of all capital you ever deposited. "
            "Easy to interpret, though it treats money deposited last week the same as money "
            "invested five years ago."
        ),
        example=(
            "Depositing 40,000 PLN in total and earning +10,000 PLN of net profit produces an "
            "ROI of +10,000 / 40,000 = +25.00%."
        ),
        ranges=(
            MetricRange(
                "> +20%", "Strong cumulative capital growth over multi-year horizons", "pos"
            ),
            MetricRange("0% to +20%", "Positive cumulative gain on funded capital", "neutral"),
            MetricRange("< 0%", "Portfolio value plus withdrawals trails total deposits", "neg"),
        ),
    ),
    "mwr_xirr": MetricDefinition(
        key="mwr_xirr",
        title="Money-Weighted Return (MWR / XIRR)",
        formula="sum_{i=1..N} CF_i / (1 + XIRR)^(d_i / 365.25) = 0",
        formula_html=(
            "<div class='m-expr' role='math'>"
            f"{_bigop('&sum;', 'i=1', 'N')} "
            f"{_frac(_t('CF', 'i'), _paren('1 + ' + _t('XIRR')) + '<sup>' + _v('d', 'i') + ' / 365.25</sup>')}"
            "<span class='m-rel'>=</span>0"
            "</div>"
        ),
        explanation=(
            "Captures your personal return by weighting each deposit and withdrawal by the exact "
            "number of days that money worked in the market. XIRR is the annualized compound rate; "
            "period MWR compounds XIRR over your actual holding horizon."
        ),
        example=(
            "Investing 10,000 PLN on Jan 1, 2024, adding 10,000 PLN on Dec 1, 2025, and ending at "
            "22,500 PLN on Jan 1, 2026 yields +11.38% annualized XIRR and +24.08% 2-year MWR "
            "(versus +12.50% simple ROI, because the second 10,000 PLN worked for only 1 month)."
        ),
        ranges=(
            MetricRange("> 10% annualized", "Outpaces historical nominal equity averages", "pos"),
            MetricRange(
                "4% – 10% annualized", "Typical balanced or inflation-beating return", "neutral"
            ),
            MetricRange(
                "< 0% annualized", "Negative compound return on deployed cash flows", "neg"
            ),
        ),
    ),
    "twr": MetricDefinition(
        key="twr",
        title="Time-Weighted Return (TWR & Annualized CAGR)",
        formula="TWR = prod_{t=1..T} [NAV_t / (NAV_{t-1} + F_t)] - 1",
        formula_html=_eq(
            _t("TWR"),
            f"{_bigop('&prod;', 't=1', 'T')} "
            f"{_paren(_frac(_t('NAV', 't'), _t('NAV', 't&minus;1') + ' + ' + _v('F', 't')))} "
            f"<span class='m-bin'>&minus;</span> 1",
        ),
        explanation=(
            "Measures the pure performance of your investment selections by neutralizing the "
            "timing and size of deposits or withdrawals. Because external cash flows are stripped "
            "out, TWR (and its annualized rate) is the standard metric for comparing against "
            "market indices like the S&P 500."
        ),
        example=(
            "Your portfolio rises +10% in H1 (from 10,000 to 11,000 PLN), you deposit 39,000 PLN "
            "(to 50,000 PLN), and it rises +5% in H2 (to 52,500 PLN). TWR is (1.10 × 1.05) − 1 = +15.50%."
        ),
        ranges=(
            MetricRange(
                "TWR > Benchmark", "Asset selection beat a passive index over the period", "pos"
            ),
            MetricRange(
                "0% < TWR < Benchmark", "Positive growth, but trailed passive indexing", "neutral"
            ),
            MetricRange("TWR < 0%", "Underlying holdings declined on a time-weighted basis", "neg"),
        ),
    ),
    "volatility": MetricDefinition(
        key="volatility",
        title="Annualized Volatility",
        formula="sigma_ann = sqrt(252) * sqrt((1 / (N - 1)) * sum_{t=1..N} (r_t - mean(r))^2)",
        formula_html=_eq(
            _v("&sigma;", "ann"),
            f"{_sqrt('252')} &middot; "
            f"{_sqrt(_frac('1', _v('N') + ' &minus; 1') + ' ' + _bigop('&sum;', 't=1', 'N') + ' ' + _paren(_v('r', 't') + ' &minus; ' + _v('r', bar=True)) + '<sup>2</sup>')}",
        ),
        explanation=(
            "Quantifies how widely your daily portfolio returns swing around their average, scaled "
            "to one trading year (252 days). Lower volatility means a smoother equity curve; higher "
            "volatility signals wider day-to-day price swings."
        ),
        example=(
            "If daily time-weighted returns have a sample standard deviation of 1.15%, annualized "
            "volatility is 1.15% × √252 = 18.26%."
        ),
        ranges=(
            MetricRange("< 12%", "Low — typical of bond-heavy or conservative portfolios", "pos"),
            MetricRange(
                "12% – 22%",
                "Moderate — typical of diversified global or S&P 500 equities",
                "neutral",
            ),
            MetricRange(
                "> 25%", "High — concentrated growth stocks, tech, or single-sector risk", "neg"
            ),
        ),
    ),
    "sharpe": MetricDefinition(
        key="sharpe",
        title="Sharpe Ratio",
        formula="Sharpe = sqrt(252) * (mean(r_p) - r_f / 252) / sigma_p",
        formula_html=_eq(
            _t("Sharpe"),
            f"{_sqrt('252')} &middot; "
            f"{_frac(_v('r', 'p', bar=True) + ' &minus; ' + _v('r', 'f') + ' / 252', _v('&sigma;', 'p'))}",
        ),
        explanation=(
            "Measures how much annualized excess return above the currency-matched risk-free rate "
            r"\(r_f\) (NBP reference rate for PLN, US 3M T-Bill for USD, ECB deposit rate for EUR) "
            "you earn for each unit of total volatility (both upside surges and downside drops). "
            "Higher values indicate more efficient compensation for the risk taken."
        ),
        example=(
            r"A PLN portfolio delivering a +15% annualized return with 12% annualized volatility "
            r"above \(r_f\) = 3.75% achieves a Sharpe ratio of (15% − 3.75%) / 12% = 0.94."
        ),
        ranges=(
            MetricRange(
                "< 0.0",
                "Negative — portfolio trailed the risk-free rate on a time-weighted basis",
                "neg",
            ),
            MetricRange(
                "0.0 – 1.0", "Sub-optimal to modest excess return per unit of volatility", "neutral"
            ),
            MetricRange("1.0 – 2.0", "Good — strong risk-adjusted performance", "pos"),
            MetricRange("> 2.0", "Excellent — exceptional return relative to volatility", "pos"),
        ),
    ),
    "sortino": MetricDefinition(
        key="sortino",
        title="Sortino Ratio",
        formula="Sortino = sqrt(252) * (mean(r_p) - r_f / 252) / sqrt((1 / N) * sum_{t=1..N} min(r_t - r_f / 252, 0)^2)",
        formula_html=_eq(
            _t("Sortino"),
            f"{_sqrt('252')} &middot; "
            + _frac(
                f"{_v('r', 'p', bar=True)} &minus; {_v('r', 'f')} / 252",
                _sqrt(
                    f"{_frac('1', _v('N'))} {_bigop('&sum;', 't=1', 'N')} "
                    f"{_t('min')}{_paren(_v('r', 't') + ' &minus; ' + _v('r', 'f') + ' / 252, 0')}<sup>2</sup>"
                ),
            ),
        ),
        explanation=(
            "Refines the Sharpe ratio by penalizing only harmful downside deviations below the daily "
            r"risk-free hurdle \(r_f / 252\) across all trading days, rather than upside rallies. "
            "Ideal for growth portfolios that experience sharp positive breakouts without frequent losses."
        ),
        example=(
            r"If annualized return is +16%, \(r_f\) = 3.75%, and annualized target downside deviation "
            r"is 9% (even though total volatility is 15%), the Sortino ratio is (16% − 3.75%) / 9% = 1.36."
        ),
        ranges=(
            MetricRange("< 0.0", "Average daily return trailed the risk-free hurdle", "neg"),
            MetricRange("0.0 – 1.0", "Modest compensation for downside risk", "neutral"),
            MetricRange("1.0 – 2.0", "Good — downside swings are well-compensated", "pos"),
            MetricRange("> 2.0", "Very strong — limited downside relative to gains", "pos"),
        ),
    ),
    "alpha": MetricDefinition(
        key="alpha",
        title="Annualized Alpha (Jensen's Alpha)",
        formula="alpha = [(mean(r_p) - r_f / 252) - beta * (mean(r_b) - r_f / 252)] * 252",
        formula_html=_eq(
            _v("&alpha;"),
            f"<span class='m-delim'>[</span>{_paren(_v('r', 'p', bar=True) + ' &minus; ' + _v('r', 'f') + '/252')} "
            f"<span class='m-bin'>&minus;</span> {_v('&beta;')} &middot; "
            f"{_paren(_v('r', 'b', bar=True) + ' &minus; ' + _v('r', 'f') + '/252')}"
            f"<span class='m-delim'>]</span> <span class='m-bin'>&times;</span> 252",
        ),
        explanation=(
            "Measures the excess annualized CAPM return your portfolio generated above (or below) what "
            r"the currency-matched risk-free rate \(r_f\) plus its market sensitivity (\(\beta\)) to the "
            "primary benchmark would predict. Positive alpha indicates value added through stock picking "
            "or sector allocation."
        ),
        example=(
            r"With \(r_f\) = 3.75%, benchmark return +10%, and \(\beta\) = 1.20, CAPM expects "
            r"3.75% + 1.20 × (10% − 3.75%) = 11.25%. If your portfolio delivers +15.0%, "
            r"Jensen's Alpha is +3.75%."
        ),
        ranges=(
            MetricRange("> +2.0%", "Strong outperformance after adjusting for market Beta", "pos"),
            MetricRange(
                "-2.0% to +2.0%", "Broadly in line with benchmark risk exposure", "neutral"
            ),
            MetricRange("< -2.0%", "Underperformed a Beta-equivalent passive position", "neg"),
        ),
    ),
    "beta": MetricDefinition(
        key="beta",
        title="Portfolio Beta",
        formula="beta = Cov(r_p, r_b) / Var(r_b)",
        formula_html=_eq(
            _v("&beta;"),
            _frac(
                f"{_t('Cov')}{_paren(_v('r', 'p') + ', ' + _v('r', 'b'))}",
                f"{_t('Var')}{_paren(_v('r', 'b'))}",
            ),
        ),
        explanation=(
            "Measures how sensitively your portfolio moves when the benchmark index moves by 1%, "
            "both expressed in the report currency. A Beta of 1.00 moves in lockstep with the index."
        ),
        example=(
            "With a Beta of 1.25 vs the S&P 500, a +2.0% rally in the benchmark corresponds on "
            "average to a +2.5% move in your portfolio (and a −2.5% move on a −2.0% market drop)."
        ),
        ranges=(
            MetricRange(
                "< 0.85", "Defensive — lower sensitivity to broad equity swings", "neutral"
            ),
            MetricRange("0.85 – 1.15", "Market-like sensitivity close to the benchmark", "pos"),
            MetricRange(
                "> 1.15", "High-beta — amplifies both market rallies and drawdowns", "neutral"
            ),
        ),
    ),
    "max_drawdown": MetricDefinition(
        key="max_drawdown",
        title="Maximum Drawdown (MDD)",
        formula="MDD = min_t [(W_t - max_{s<=t} W_s) / max_{s<=t} W_s]",
        formula_html=_eq(
            _t("MDD"),
            f"{_under('min', 't')} "
            f"{_paren(_frac(_v('W', 't') + ' &minus; ' + _under('max', 's &le; t') + ' ' + _v('W', 's'), _under('max', 's &le; t') + ' ' + _v('W', 's')))}",
        ),
        explanation=(
            "Captures the worst peak-to-trough percentage drop in the portfolio's time-weighted "
            "wealth index before a new peak was reached. Represents the deepest historical decline "
            "an investor had to sit through."
        ),
        example=(
            "If your TWR wealth index climbed from 1.00 to 1.50, fell to 1.20 during a bear market, "
            "and later recovered to 1.65, the Maximum Drawdown is (1.20 − 1.50) / 1.50 = −20.00%."
        ),
        ranges=(
            MetricRange("0% to -15%", "Shallow drawdown — resilient capital preservation", "pos"),
            MetricRange(
                "-15% to -30%", "Moderate — normal equity market correction territory", "neutral"
            ),
            MetricRange(
                "Deeper than -30%", "Severe drawdown — requires > +43% gain to recover", "neg"
            ),
        ),
    ),
    "calmar": MetricDefinition(
        key="calmar",
        title="Calmar Ratio",
        formula="Calmar = TWR_ann / |MDD|",
        formula_html=_eq(_t("Calmar"), _frac(_t("TWR", "ann"), _abs(_t("MDD")))),
        explanation=(
            "Compares compound annualized time-weighted growth directly against the magnitude of "
            "the worst historical drawdown. Answers how much annual return you earned per unit of "
            "peak-to-trough pain."
        ),
        example=(
            "An annualized TWR of +14.0% paired with a Maximum Drawdown of −20.0% gives a Calmar "
            "ratio of 14.0% / 20.0% = 0.70."
        ),
        ranges=(
            MetricRange("< 0.0", "Negative compound return over the holding window", "neg"),
            MetricRange("0.0 – 0.5", "Positive growth, but high drawdown cost", "neutral"),
            MetricRange("0.5 – 1.0", "Healthy balance for long-only equity portfolios", "neutral"),
            MetricRange("> 1.0", "Strong — annual compound return exceeds worst drawdown", "pos"),
        ),
    ),
    "var_95": MetricDefinition(
        key="var_95",
        title="Daily Value at Risk (Historical 95% VaR)",
        formula="VaR_95 = Percentile_5(r_1, r_2, ..., r_T)",
        formula_html=_eq(
            _t("VaR", "95%"),
            f"{_t('Q', '0.05')}{_paren(_v('r', '1') + ', ' + _v('r', '2') + ', &hellip;, ' + _v('r', 'T'))}",
        ),
        explanation=(
            "Shows the empirical threshold loss exceeded on only the worst 5% of trading days "
            "(roughly 1 day per trading month) based on your actual historical daily TWR returns."
        ),
        example=(
            "A Daily VaR (95%) of −1.85% on a 100,000 PLN portfolio means that on 95% of days "
            "daily losses stayed milder than −1,850 PLN, while 1 in 20 days lost 1.85% or more."
        ),
        ranges=(
            MetricRange("0% to -1.2%", "Contained single-day tail risk", "pos"),
            MetricRange("-1.2% to -2.5%", "Typical diversified equity daily risk", "neutral"),
            MetricRange("Worse than -2.5%", "Elevated single-day tail swings", "neg"),
        ),
    ),
    "win_rate": MetricDefinition(
        key="win_rate",
        title="Closed-Lot Win Rate",
        formula="Win Rate = N_winning_lots / N_closed_lots",
        formula_html=_eq(_t("Win Rate"), _frac(_v("N", "wins"), _v("N", "closed"))),
        explanation=(
            "Percentage of closed FIFO stock lots that were sold for a net PLN profit (after FX "
            "and commissions). High win rates feel comfortable, though trend-following portfolios "
            "can also thrive with a ~45% win rate if winners are much larger than losers."
        ),
        example=(
            "Closing 12 FIFO lots where 8 realized a net PLN profit and 4 realized a loss gives a "
            "Win Rate of 8 / 12 = 66.67%."
        ),
        ranges=(
            MetricRange("> 60%", "High consistency across closed trades", "pos"),
            MetricRange(
                "45% – 60%", "Balanced — profitability depends on average win/loss size", "neutral"
            ),
            MetricRange(
                "< 45%", "Low hit rate — requires large outlier winners to stay profitable", "neg"
            ),
        ),
    ),
    "profit_factor": MetricDefinition(
        key="profit_factor",
        title="Profit Factor",
        formula="Profit Factor = sum_{i in wins} Gain_i / |sum_{j in losses} Loss_j|",
        formula_html=_eq(
            _t("Profit Factor"),
            _frac(
                f"{_bigop('&sum;', 'i &isin; wins')} {_v('G', 'i')}",
                _abs(f"{_bigop('&sum;', 'j &isin; losses')} {_v('L', 'j')}"),
            ),
        ),
        explanation=(
            "Measures how many PLN of realized gross profit were earned for every 1 PLN of "
            "realized gross loss across closed FIFO lot slices. Combines hit rate and payoff ratio "
            "into a single effectiveness metric."
        ),
        example=(
            "If profitable sales summed to +9,000 PLN and losing sales summed to −4,000 PLN, the "
            "Profit Factor is 9,000 / 4,000 = 2.25 (+5,000 PLN net realized gain)."
        ),
        ranges=(
            MetricRange("< 1.00", "Unprofitable closed trades — losses exceed gains", "neg"),
            MetricRange("1.00 – 1.50", "Positive edge with modest margin over losses", "neutral"),
            MetricRange("1.50 – 2.50", "Solid — healthy realized profit-to-loss ratio", "pos"),
            MetricRange("> 2.50", "Strong — realized gains substantially outweigh losses", "pos"),
        ),
    ),
    "best_month": MetricDefinition(
        key="best_month",
        title="Best Monthly Return",
        formula="Best Month = max_m [prod_{t in m} (1 + r_t) - 1]",
        formula_html=_eq(
            _t("Best Month"),
            f"{_under('max', 'm')} "
            f"<span class='m-delim'>[</span>{_bigop('&prod;', 't &isin; m')} "
            f"{_paren('1 + ' + _v('r', 't'))} <span class='m-bin'>&minus;</span> 1<span class='m-delim'>]</span>",
        ),
        explanation=(
            "The highest calendar-month time-weighted return achieved by the portfolio across its "
            "entire history, unaffected by deposits made during that month."
        ),
        example=(
            "If daily TWR returns during November compounded from 1.000 to 1.094, your Best Month "
            "is +9.40%."
        ),
        ranges=(
            MetricRange("> +8%", "Strong upside participation during market rallies", "pos"),
            MetricRange("0% to +8%", "Moderate monthly peak", "neutral"),
        ),
    ),
    "worst_month": MetricDefinition(
        key="worst_month",
        title="Worst Monthly Return",
        formula="Worst Month = min_m [prod_{t in m} (1 + r_t) - 1]",
        formula_html=_eq(
            _t("Worst Month"),
            f"{_under('min', 'm')} "
            f"<span class='m-delim'>[</span>{_bigop('&prod;', 't &isin; m')} "
            f"{_paren('1 + ' + _v('r', 't'))} <span class='m-bin'>&minus;</span> 1<span class='m-delim'>]</span>",
        ),
        explanation=(
            "The sharpest single calendar-month percentage decline in time-weighted value across "
            "the portfolio's history."
        ),
        example=(
            "If daily TWR returns during September compounded from 1.000 down to 0.924, your Worst "
            "Month is −7.60%."
        ),
        ranges=(
            MetricRange("0% to -5%", "Mild worst-case monthly pullback", "pos"),
            MetricRange("-5% to -10%", "Typical equity market correction month", "neutral"),
            MetricRange("Worse than -10%", "Sharp monthly sell-off", "neg"),
        ),
    ),
    "fx_conversion_cost": MetricDefinition(
        key="fx_conversion_cost",
        title="Estimated FX Conversion Cost (0.5%)",
        formula="Fee_est = 0.005 * sum_k PLN_converted,k",
        formula_html=_eq(
            _t("Fee", "est"),
            f"0.005 &middot; {_bigop('&sum;', 'k')} {_t('PLN', 'converted,k')}",
        ),
        explanation=(
            "Estimates the implicit currency conversion spread paid when funding USD or EUR "
            "accounts from PLN at XTB's standard 0.5% conversion markup. Because cash operations "
            "already record net converted units, this cost is already inside NAV and not deducted twice."
        ),
        example=(
            "Converting 20,000 PLN into USD across several deposits incurs an estimated 20,000 × "
            "0.005 = 100.00 PLN conversion cost."
        ),
    ),
    "investment_gain": MetricDefinition(
        key="investment_gain",
        title="Pure Investment Gain (PLN)",
        formula="G_inv = sum_c (V_c - D_c) * FX_c",
        formula_html=_eq(
            _v("G", "inv"),
            f"{_bigop('&sum;', 'c')} {_paren(_v('V', 'c') + ' &minus; ' + _v('D', 'c'))} &middot; {_t('FX', 'c')}",
        ),
        explanation=(
            "Isolates how much PLN profit came strictly from stock prices, dividends, and interest "
            "inside each currency bucket, evaluated at current exchange rates."
        ),
        example=(
            "Funding $10,000 that grows to $12,000 (+$2,000 local gain) when USD/PLN is 4.00 "
            "contributes +$2,000 × 4.00 = +8,000.00 PLN of pure investment gain."
        ),
    ),
    "fx_gain": MetricDefinition(
        key="fx_gain",
        title="Currency (FX) Gain / Loss (PLN)",
        formula="G_fx = sum_c (D_c * FX_c - P_c)",
        formula_html=_eq(
            _v("G", "FX"),
            f"{_bigop('&sum;', 'c')} {_paren(_v('D', 'c') + ' &middot; ' + _t('FX', 'c') + ' &minus; ' + _v('P', 'c'))}",
        ),
        explanation=(
            "Isolates how much PLN profit or loss came from PLN strengthening or weakening against "
            "your foreign-currency capital base (including initial conversion spreads)."
        ),
        example=(
            "Buying $10,000 for 38,000 PLN (3.80 PLN/USD) and holding while USD/PLN rises to 4.05 "
            "adds $10,000 × 4.05 − 38,000 = +2,500.00 PLN of FX gain."
        ),
    ),
    "pit38_revenue": MetricDefinition(
        key="pit38_revenue",
        title="PIT-38 Section C Revenue (Przychód)",
        formula="Revenue = sum_k Proceeds_k * NBP_{D_sell,k - 1}",
        formula_html=_eq(
            _t("Revenue", "PLN"),
            f"{_bigop('&sum;', 'k')} {_t('Proceeds', 'k')} &middot; {_t('NBP', 'D_sell &minus; 1')}",
        ),
        explanation=(
            "Total gross proceeds from selling stocks/ETFs during the selected tax year, converted "
            "to PLN using the official NBP Table A mid rate from the last business day preceding "
            "each sale date (Art. 30b & Art. 11a PIT)."
        ),
        example=(
            "Selling 10 shares at $150 ($1,500 gross) on Monday May 4 when the last prior NBP Table A "
            "rate (Thursday Apr 30 before May 1 holiday) was 4.0200 yields 6,030.00 PLN of revenue."
        ),
    ),
    "pit38_costs": MetricDefinition(
        key="pit38_costs",
        title="PIT-38 Deductible Costs (Koszty uzyskania przychodu)",
        formula="Costs = sum_k (Cost_FIFO,k * NBP_{D_buy,k - 1} + Comm_PLN,k)",
        formula_html=_eq(
            _t("Costs", "PLN"),
            f"{_bigop('&sum;', 'k')} {_paren(_t('Cost', 'FIFO,k') + ' &middot; ' + _t('NBP', 'D_buy &minus; 1') + ' + ' + _t('Comm', 'PLN,k'))}",
        ),
        explanation=(
            "Original acquisition cost of the exact shares sold under First-In, First-Out (FIFO) "
            "lot matching—each lot translated at the D−1 NBP rate from its own purchase date—plus "
            "proportional buy and sell brokerage commissions."
        ),
        example=(
            "Selling 5 shares out of a 10-share lot bought for $1,000 when D−1 USD/PLN was 3.9000 "
            "assigns (5 / 10) × $1,000 × 3.9000 = 1,950.00 PLN of deductible acquisition cost."
        ),
    ),
    "pit38_income": MetricDefinition(
        key="pit38_income",
        title="PIT-38 Section C Profit / Loss (Dochód / Strata)",
        formula="Net_C = Revenue_PLN - Costs_PLN",
        formula_html=_eq(
            _t("Net", "Section C"),
            f"{_t('Revenue', 'PLN')} <span class='m-bin'>&minus;</span> {_t('Costs', 'PLN')}",
        ),
        explanation=(
            "Taxable capital gain (Dochód) or tax loss (Strata) on closed equity positions in the "
            "selected calendar year. Notice that FX movements can create a PLN taxable profit even "
            "when the foreign-currency trade broke even, or vice versa."
        ),
        example=(
            "With 12,400.00 PLN in Section C revenue and 9,400.00 PLN in FIFO deductible costs, "
            "taxable income is +3,000.00 PLN (generating 3,000 × 19% = 570 PLN tax)."
        ),
        ranges=(
            MetricRange(
                "Profit > 0 PLN", "Taxed at Poland's 19% flat capital-gains rate", "neutral"
            ),
            MetricRange(
                "Loss < 0 PLN",
                "0 PLN Section C tax; loss can offset future Section C gains (up to 5 yrs)",
                "pos",
            ),
        ),
    ),
    "pit38_wht_credit": MetricDefinition(
        key="pit38_wht_credit",
        title="Foreign Withholding Tax Credit (Podatek u źródła)",
        formula="Credit = sum_j min(WHT_PLN,j, UPO_cap_j * Div_gross,PLN,j)",
        formula_html=_eq(
            _t("Credit", "WHT"),
            f"{_bigop('&sum;', 'j')} {_t('min')}{_paren(_t('WHT', 'PLN,j') + ', ' + _t('UPO', 'j') + ' &middot; ' + _t('Div', 'PLN,j'))}",
        ),
        explanation=(
            "Foreign tax withheld at source on foreign dividends (converted at D−1 NBP rate) can be "
            "credited against Poland's 19% dividend tax, capped at the applicable double-taxation "
            "treaty (UPO) rate — 15% for US/DE/FR/NL/etc., 10% for UK/JP (Art. 30a ust. 9 PIT). "
            "Domestic Polish GPW dividends are already taxed at source by the Polish payer and excluded."
        ),
        example=(
            "On a $100 US dividend (400 PLN) with 15% US W-8BEN tax ($15 = 60 PLN): Polish 19% tax "
            "is 76 PLN, WHT credit is 60 PLN, leaving 16 PLN (4%) to pay in Poland. On a €100 German "
            "dividend with 26.375% WHT, treaty credit caps at 15% (UPO PL–DE), leaving 4% due in Poland."
        ),
    ),
    "pit38_total_tax": MetricDefinition(
        key="pit38_total_tax",
        title="Total Polish PIT-38 Tax Payable",
        formula="Tax_total = round(0.19 * round(max(Net_C - Loss_prior, 0))) + max(0, round(Tax_div,19%) - round(Credit_WHT))",
        formula_html=_eq(
            _t("Tax", "total"),
            f"round(0.19 &middot; {_t('Base', 'C')}) "
            f"<span class='m-bin'>+</span> {_t('max')}{_paren('0, round(' + _t('Tax', '19%') + ') &minus; round(' + _t('Credit', 'UPO') + ')')}",
        ),
        explanation=(
            "Combined estimated Polish PIT-38 obligation rounded to full PLN (Art. 63 § 1 Ordynacja "
            "podatkowa): 19% tax on closed equity/CFD gains (Section C, after T+1/T+2 settlement NBP D−1 "
            "rates and 5-year prior-loss carryforward) plus foreign dividend top-up (Section G, Poz. 47 − 48 "
            "with UPO treaty cap). IKE/IKZE accounts and domestic Polish dividends are excluded."
        ),
        example=(
            "If Section C capital-gains tax is 570 PLN and net foreign dividend top-up (Poz. 47 − 48) "
            "is 48 PLN, total PIT-38 tax payable to Urząd Skarbowy is 618 PLN."
        ),
    ),
}


FORMULA_TEX: dict[str, str] = {
    "nav": (
        r"\mathrm{NAV}=\mathrm{Cash}+\sum_{i=1}^{M}"
        r"\left(\mathrm{Shares}_{i}\cdot\mathrm{Price}_{i}\cdot\mathrm{FX}_{i}\right)"
    ),
    "contributions": (
        r"\mathrm{Contributions}_{\mathrm{gross}}"
        r"=\sum_{k\in\mathrm{inbound}}\mathrm{Deposit}_{k}"
    ),
    "profit_loss": (
        r"\mathrm{P\&L}=\mathrm{NAV}+\mathrm{Withdrawals}"
        r"-\mathrm{Contributions}_{\mathrm{gross}}"
    ),
    "roi": (
        r"\mathrm{ROI}=\frac{\mathrm{NAV}+\mathrm{Withdrawals}"
        r"-\mathrm{Contributions}_{\mathrm{gross}}}{\mathrm{Contributions}_{\mathrm{gross}}}"
    ),
    "mwr_xirr": (r"\sum_{i=1}^{N}\frac{\mathrm{CF}_{i}}{(1+\mathrm{XIRR})^{d_{i}/365.25}}=0"),
    "twr": (
        r"\mathrm{TWR}=\prod_{t=1}^{T}"
        r"\left(\frac{\mathrm{NAV}_{t}}{\mathrm{NAV}_{t-1}+F_{t}}\right)-1"
    ),
    "volatility": (
        r"\sigma_{\mathrm{ann}}=\sqrt{252}\cdot"
        r"\sqrt{\frac{1}{N-1}\sum_{t=1}^{N}\left(r_{t}-\bar{r}\right)^{2}}"
    ),
    "sharpe": (
        r"\mathrm{Sharpe}=\sqrt{252}\cdot"
        r"\frac{\bar{r}_{p}-r_{f}/252}{\sigma_{p}}"
    ),
    "sortino": (
        r"\mathrm{Sortino}=\sqrt{252}\cdot"
        r"\frac{\bar{r}_{p}-r_{f}/252}"
        r"{\sqrt{\displaystyle\frac{1}{N}\sum_{t=1}^{N}\min\!\left(r_{t}-r_{f}/252,\,0\right)^{2}}}"
    ),
    "alpha": (
        r"\alpha=\left[\left(\bar{r}_{p}-\tfrac{r_{f}}{252}\right)"
        r"-\beta\cdot\left(\bar{r}_{b}-\tfrac{r_{f}}{252}\right)\right]\times 252"
    ),
    "beta": (r"\beta=\frac{\mathrm{Cov}(r_{p},r_{b})}{\mathrm{Var}(r_{b})}"),
    "max_drawdown": (
        r"\mathrm{MDD}=\min_{t}"
        r"\left(\frac{W_{t}-\displaystyle\max_{s\le t}W_{s}}{\displaystyle\max_{s\le t}W_{s}}\right)"
    ),
    "calmar": (r"\mathrm{Calmar}=\frac{\mathrm{TWR}_{\mathrm{ann}}}{\left|\mathrm{MDD}\right|}"),
    "var_95": (r"\mathrm{VaR}_{95\%}=Q_{0.05}(r_{1},r_{2},\ldots,r_{T})"),
    "win_rate": (r"\mathrm{Win\ Rate}=\frac{N_{\mathrm{wins}}}{N_{\mathrm{closed}}}"),
    "profit_factor": (
        r"\mathrm{Profit\ Factor}="
        r"\frac{\displaystyle\sum_{i\in\mathrm{wins}}G_{i}}"
        r"{\left|\displaystyle\sum_{j\in\mathrm{losses}}L_{j}\right|}"
    ),
    "best_month": (
        r"\mathrm{Best\ Month}=\max_{m}"
        r"\left[\prod_{t\in m}(1+r_{t})-1\right]"
    ),
    "worst_month": (
        r"\mathrm{Worst\ Month}=\min_{m}"
        r"\left[\prod_{t\in m}(1+r_{t})-1\right]"
    ),
    "fx_conversion_cost": (
        r"\mathrm{Fee}_{\mathrm{est}}=0.005\cdot\sum_{k}\mathrm{PLN}_{\mathrm{converted},k}"
    ),
    "investment_gain": (r"G_{\mathrm{inv}}=\sum_{c}(V_{c}-D_{c})\cdot\mathrm{FX}_{c}"),
    "fx_gain": (r"G_{\mathrm{FX}}=\sum_{c}(D_{c}\cdot\mathrm{FX}_{c}-P_{c})"),
    "pit38_revenue": (
        r"\mathrm{Revenue}_{\mathrm{PLN}}=\sum_{k}\mathrm{Proceeds}_{k}"
        r"\cdot\mathrm{NBP}_{D_{\mathrm{sell}}-1}"
    ),
    "pit38_costs": (
        r"\mathrm{Costs}_{\mathrm{PLN}}=\sum_{k}\left(\mathrm{Cost}_{\mathrm{FIFO},k}"
        r"\cdot\mathrm{NBP}_{D_{\mathrm{buy}}-1}+\mathrm{Comm}_{\mathrm{PLN},k}\right)"
    ),
    "pit38_income": (
        r"\mathrm{Net}_{\mathrm{C}}=\mathrm{Revenue}_{\mathrm{PLN}}-\mathrm{Costs}_{\mathrm{PLN}}"
    ),
    "pit38_wht_credit": (
        r"\mathrm{Credit}_{\mathrm{WHT}}=\sum_{j}\min\left(\mathrm{WHT}_{\mathrm{PLN},j},"
        r"\,\mathrm{UPO}_{j}\cdot\mathrm{Div}_{\mathrm{PLN},j}\right)"
    ),
    "pit38_total_tax": (
        r"\begin{aligned}"
        r"\mathrm{Tax}_{\mathrm{total}} &= \mathrm{round}\!\left(0.19\cdot\mathrm{Base}_{\mathrm{C}}\right) \\"
        r"&\quad + \max\!\left(0,\,\mathrm{round}(\mathrm{Poz.\,47})-\mathrm{round}(\mathrm{Poz.\,48})\right)"
        r"\end{aligned}"
    ),
}

INDICATOR_SUMMARY: dict[str, str] = {
    "nav": "Cash plus the market value of open holdings, in the report currency.",
    "contributions": "External cash paid in, ignoring transfers between your own XTB accounts.",
    "profit_loss": "Change in wealth after every deposit and withdrawal.",
    "roi": "Total profit as a percentage of all cash you deposited.",
    "mwr_xirr": "Return that weights each deposit by how long that cash was invested.",
    "twr": "Investment performance with deposit and withdrawal timing removed.",
    "volatility": "How widely daily returns move around their average, scaled to a trading year.",
    "sharpe": "Annualized excess return earned for each unit of total volatility.",
    "sortino": "Annualized excess return earned for each unit of downside volatility.",
    "alpha": "Annualized return above or below what this portfolio's beta would predict.",
    "beta": "How much the portfolio moves when the benchmark moves.",
    "max_drawdown": "Deepest peak-to-trough decline in the time-weighted wealth index.",
    "calmar": "Annualized time-weighted return divided by the worst drawdown.",
    "var_95": "Daily loss threshold breached on only the worst 5% of days.",
    "win_rate": "Share of closed FIFO lots that were sold at a profit.",
    "profit_factor": "Realized gross profit for each unit of realized gross loss.",
    "best_month": "Strongest calendar-month time-weighted return.",
    "worst_month": "Weakest calendar-month time-weighted return.",
    "fx_conversion_cost": "Estimated 0.5% cost of converting PLN into foreign currency.",
    "investment_gain": "PLN profit from prices, dividends, and interest, excluding currency moves.",
    "fx_gain": "PLN profit or loss from exchange-rate moves on foreign capital.",
    "pit38_revenue": "PLN sale proceeds for the selected tax year at each sale's prior-day NBP rate.",
    "pit38_costs": "FIFO purchase cost of the shares sold, plus brokerage commissions, in PLN.",
    "pit38_income": "Section C revenue minus deductible costs for the selected tax year.",
    "pit38_wht_credit": "Foreign dividend tax credited against Polish dividend tax, capped at the UPO treaty rate (typically 15%).",
    "pit38_total_tax": "Estimated Polish tax on equity sales plus the net dividend surcharge.",
}


METRIC_DEFINITIONS_PL: dict[str, dict[str, object]] = {
    "nav": {
        "title": "Wartość aktywów netto portfela (NAV)",
        "summary": "Gotówka powiększona o wartość rynkową otwartych pozycji w walucie raportu.",
        "explanation": (
            "Mierzy łączną wartość likwidacyjną całej gotówki oraz otwartych pozycji na Twoich "
            "rachunkach w dniu wyceny, przeliczoną na wybraną walutę raportu."
        ),
        "example": (
            "Jeśli posiadasz 10 akcji MSFT po 400 USD (4 000 USD) oraz 500 USD wolnej gotówki "
            "(łącznie 4 500 USD), a kurs USD/PLN wynosi 4,00, to NAV portfela wynosi 18 000,00 PLN."
        ),
        "ranges": [
            ("NAV > Wpłaty netto", "Portfel wypracował skumulowany zysk netto"),
            ("NAV < Wpłaty netto", "Wartość rynkowa jest niższa od wpłaconego kapitału netto"),
        ],
    },
    "contributions": {
        "title": "Wpłaty brutto (Kapitał wpłacony)",
        "summary": "Zewnętrzna gotówka wpłacona na rachunki, z pominięciem transferów wewnętrznych między kontami XTB.",
        "explanation": (
            "Śledzi łączną kwotę środków wpłaconych z zewnątrz na Twoje rachunki maklerskie. "
            "Wewnętrzne przewalutowania między subkontami w XTB są pomijane, aby kapitał nie był liczony podwójnie."
        ),
        "example": (
            "Wpłata 10 000 PLN w styczniu i przewalutowanie 4 000 PLN na subkonto USD w marcu "
            "nadal daje 10 000 PLN wpłat brutto (a nie 14 000 PLN)."
        ),
        "ranges": [
            (
                "Regularne wpłaty miesięczne",
                "Wspierają uśrednianie ceny zakupu (DCA) w cyklu rynkowym",
            ),
            ("Jednorazowa wpłata", "Wynik silniej zależy od wyceny rynkowej w momencie wejścia"),
        ],
    },
    "profit_loss": {
        "title": "Zysk / strata ogółem",
        "summary": "Łączna zmiana wartości majątku po uwzględnieniu wszystkich wpłat i wypłat.",
        "explanation": (
            "Pokazuje, ile łącznie zarobił lub stracił portfel w ujęciu kwotowym po uwzględnieniu "
            "każdej wpłaty i wypłaty — łącznie z zamkniętymi transakcjami, otwartymi pozycjami, "
            "dywidendami, odsetkami, prowizjami i zmianami kursów walut."
        ),
        "example": (
            "Jeśli wpłaciłeś 50 000 PLN, wypłaciłeś 5 000 PLN na konto bankowe, a portfel jest "
            "wart 58 000 PLN, to łączny zysk wynosi 58 000 + 5 000 − 50 000 = +13 000 PLN."
        ),
        "ranges": [
            ("> 0", "Dodatni przyrost majątku ponad wpłacony kapitał"),
            ("= 0", "Wynik na zero względem wpłaconych środków"),
            ("< 0", "Skumulowana strata na otwartych i zamkniętych pozycjach"),
        ],
    },
    "roi": {
        "title": "Zwrot z wpłaconego kapitału (ROI)",
        "summary": "Łączny zysk wyrażony jako procent wszystkich wpłaconych środków.",
        "explanation": (
            "Mierzy całkowity zysk kwotowy w relacji do sumy wszystkich wpłat. Jest bardzo intuicyjny, "
            "choć traktuje pieniądze wpłacone tydzień temu tak samo jak kapitał pracujący od kilku lat."
        ),
        "example": (
            "Wpłata łączna 40 000 PLN i wypracowanie +10 000 PLN zysku netto daje ROI równe "
            "+10 000 / 40 000 = +25,00%."
        ),
        "ranges": [
            ("> +20%", "Silny skumulowany wzrost kapitału w horyzoncie wieloletnim"),
            ("0% do +20%", "Dodatni skumulowany wynik na wpłaconym kapitale"),
            ("< 0%", "Wartość portfela plus wypłaty jest niższa od łącznych wpłat"),
        ],
    },
    "mwr_xirr": {
        "title": "Stopa zwrotu ważona kapitałem (MWR / XIRR)",
        "summary": "Zwrot ważący każdą wpłatę i wypłatę dokładną liczbą dni pracy pieniędzy na rynku.",
        "explanation": (
            "Oddaje Twój osobisty wynik inwestycyjny, ważąc każdą wpłatę i wypłatę czasem, przez jaki "
            "dane środki pracowały na rynku. XIRR to zannualizowana stopa składana, a MWR za okres "
            "składa ją dla faktycznego czasu trwania portfela."
        ),
        "example": (
            "Wpłata 10 000 PLN 1 stycznia 2024, dopłata 10 000 PLN 1 grudnia 2025 i końcowe "
            "22 500 PLN 1 stycznia 2026 dają +11,38% XIRR rocznie (wobec +12,50% prostego ROI, "
            "ponieważ druga wpłata pracowała tylko przez 1 miesiąc)."
        ),
        "ranges": [
            ("> 10% rocznie", "Powyżej historycznej średniej nominalnych stóp zwrotu z akcji"),
            ("4% – 10% rocznie", "Typowy zbalansowany wynik pokonujący inflację"),
            ("< 0% rocznie", "Ujemna składana stopa zwrotu z zaangażowanego kapitału"),
        ],
    },
    "twr": {
        "title": "Stopa zwrotu ważona czasem (TWR i CAGR)",
        "summary": "Czysty wynik doboru inwestycji po wyeliminowaniu wpływu terminów i wielkości wpłat oraz wypłat.",
        "explanation": (
            "Mierzy czystą skuteczność Twoich decyzji inwestycyjnych bez zniekształceń wynikających "
            "z momentu dopłat czy wypłat gotówki. Dzięki temu TWR jest standardową miarą do "
            "porównywania portfela z indeksami rynkowymi (np. S&P 500)."
        ),
        "example": (
            "Portfel rośnie +10% w I półroczu (z 10 000 do 11 000 PLN), dopłacasz 39 000 PLN "
            "(do 50 000 PLN), a w II półroczu rośnie +5% (do 52 500 PLN). TWR wynosi (1,10 × 1,05) − 1 = +15,50%."
        ),
        "ranges": [
            ("TWR > Benchmark", "Dobór spółek pobił pasywny indeks w badanym okresie"),
            ("0% < TWR < Benchmark", "Dodatni wzrost, ale poniżej pasywnego indeksu"),
            ("TWR < 0%", "Spadek wartości portfela w ujęciu ważonym czasem"),
        ],
    },
    "volatility": {
        "title": "Zmienność roczna (Volatility)",
        "summary": "Skala wahań dziennych stóp zwrotu wokół średniej, przeskalowana do roku giełdowego.",
        "explanation": (
            "Określa, jak mocno dzienne stopy zwrotu portfela odchylają się od swojej średniej, "
            "w przeliczeniu na rok (252 sesje). Niższa zmienność oznacza spokojniejszą krzywą kapitału, "
            "a wyższa sygnalizuje większe wahania wyceny."
        ),
        "example": (
            "Jeśli odchylenie standardowe dziennych zwrotów TWR wynosi 1,15%, zmienność roczna "
            "wynosi 1,15% × √252 = 18,26%."
        ),
        "ranges": [
            ("< 12%", "Niska — typowa dla portfeli defensywnych lub obligacyjnych"),
            (
                "12% – 22%",
                "Umiarkowana — typowa dla zdywersyfikowanego portfela akcji (np. S&P 500)",
            ),
            ("> 25%", "Wysoka — skoncentrowane spółki wzrostowe, sektor tech lub wysokie ryzyko"),
        ],
    },
    "sharpe": {
        "title": "Wskaźnik Sharpe'a (Sharpe Ratio)",
        "summary": "Zannualizowana nadwyżka zwrotu ponad stopę wolną od ryzyka przypadająca na jednostkę całkowitej zmienności.",
        "explanation": (
            r"Mierzy, ile rocznego zwrotu ponad walutową stopę wolną od ryzyka \(r_f\) "
            "(stopa referencyjna NBP dla PLN, 3M T-Bill dla USD, stopa depozytowa EBC dla EUR) "
            "uzyskujesz na każdą jednostkę całkowitej zmienności (zarówno wzrostów, jak i spadków). "
            "Wyższy wynik oznacza efektywniejsze wynagrodzenie za podjęte ryzyko."
        ),
        "example": (
            r"Portfel w PLN osiągający +15% rocznego zwrotu przy zmienności rocznej 12% i stopie "
            r"\(r_f\) = 3,75% ma wskaźnik Sharpe'a równy (15% − 3,75%) / 12% = 0,94."
        ),
        "ranges": [
            ("< 0,0", "Ujemny — portfel przegrał ze stopą wolną od ryzyka"),
            ("0,0 – 1,0", "Przeciętna lub umiarkowana premia za zmienność"),
            ("1,0 – 2,0", "Dobry — silny wynik skorygowany o ryzyko"),
            ("> 2,0", "Znakomity — wyjątkowo wysoki zwrot względem zmienności"),
        ],
    },
    "sortino": {
        "title": "Wskaźnik Sortino (Sortino Ratio)",
        "summary": "Zannualizowana nadwyżka zwrotu ponad stopę wolną od ryzyka na jednostkę zmienności spadkowej.",
        "explanation": (
            "Udoskonala wskaźnik Sharpe'a, karząc portfel wyłącznie za niekorzystne odchylenia poniżej "
            r"dziennej stopy wolnej od ryzyka \(r_f / 252\), a nie za silne ruchy w górę. "
            "Szczególnie przydatny dla portfeli wzrostowych."
        ),
        "example": (
            r"Przy rocznym zwrocie +16%, \(r_f\) = 3,75% i rocznym odchyleniu spadkowym 9% "
            r"(mimo całkowitej zmienności 15%) wskaźnik Sortino wynosi (16% − 3,75%) / 9% = 1,36."
        ),
        "ranges": [
            ("< 0,0", "Średni zwrot portfela poniżej stopy wolnej od ryzyka"),
            ("0,0 – 1,0", "Umiarkowana rekompensata ryzyka spadkowego"),
            ("1,0 – 2,0", "Dobry — wahania spadkowe są dobrze wynagradzane"),
            ("> 2,0", "Bardzo silny — ograniczone spadki względem osiąganych zysków"),
        ],
    },
    "alpha": {
        "title": "Roczna Alfa (Alfa Jensena)",
        "summary": "Zannualizowany zwrot ponad wynik oczekiwany przez model CAPM (stopa wolna od ryzyka + Beta).",
        "explanation": (
            r"Mierzy ponadrynkową stopę zwrotu wypracowaną ponad (lub poniżej) poziom wynikający z modelu CAPM: "
            r"walutowej stopy wolnej od ryzyka \(r_f\) oraz wrażliwości portfela (\(\beta\)) na główny benchmark. "
            "Dodatnia Alfa świadczy o wartości dodanej z selekcji spółek lub alokacji."
        ),
        "example": (
            r"Dla \(r_f\) = 3,75%, zwrotu benchmarku +10% i \(\beta\) = 1,20 oczekiwany zwrot CAPM wynosi "
            r"3,75% + 1,20 × (10% − 3,75%) = 11,25%. Przy wyniku portfela +15,0% Alfa Jensena to +3,75%."
        ),
        "ranges": [
            ("> +2,0%", "Silna przewaga nad rynkiem po uwzględnieniu Bety i stopy wolnej"),
            ("-2,0% do +2,0%", "Wynik zbliżony do rynkowej ekspozycji benchmarku"),
            ("< -2,0%", "Wynik słabszy od pasywnej pozycji o tej samej Becie"),
        ],
    },
    "beta": {
        "title": "Beta portfela",
        "summary": "Wrażliwość zmian wartości portfela względem ruchów głównego benchmarku.",
        "explanation": (
            "Pokazuje, o ile procent przeciętnie porusza się Twój portfel, gdy benchmark zmienia się "
            "o 1% (oba wyrażone w walucie raportu). Beta równa 1,00 oznacza ruch zgodny z indeksem."
        ),
        "example": (
            "Przy Becie 1,25 wobec S&P 500 wzrost indeksu o +2,0% odpowiada średnio wzrostowi "
            "portfela o +2,5% (a spadek indeksu o −2,0% spadkowi portfela o −2,5%)."
        ),
        "ranges": [
            ("< 0,85", "Defensywny — mniejsza wrażliwość na szerokie wahania rynku"),
            ("0,85 – 1,15", "Wrażliwość rynkowa zbliżona do benchmarku"),
            ("> 1,15", "Wysoka Beta — wzmacnia zarówno hossy, jak i korekty"),
        ],
    },
    "max_drawdown": {
        "title": "Maksymalne obsunięcie kapitału (Max Drawdown)",
        "summary": "Najgłębszy spadek od szczytu do dołka na indeksie bogactwa TWR.",
        "explanation": (
            "Pokazuje największy historyczny procentowy spadek wartości portfela (ważonej czasem) "
            "od lokalnego maksimum do kolejnego minimum przed wyznaczeniem nowego szczytu."
        ),
        "example": (
            "Jeśli indeks TWR wzrósł z 1,00 do 1,50, spadł w korekcie do 1,20, a potem odrobił do 1,65, "
            "maksymalne obsunięcie wynosi (1,20 − 1,50) / 1,50 = −20,00%."
        ),
        "ranges": [
            ("0% do -15%", "Płytkie obsunięcie — wysoka odporność kapitału"),
            ("-15% do -30%", "Umiarkowane — typowy zakres korekty na rynku akcji"),
            ("Głębsze niż -30%", "Głębokie obsunięcie — wymaga > +43% wzrostu do odrobienia"),
        ],
    },
    "calmar": {
        "title": "Wskaźnik Calmara (Calmar Ratio)",
        "summary": "Zannualizowana stopa zwrotu TWR podzielona przez maksymalne obsunięcie.",
        "explanation": (
            "Porównuje średnioroczne tempo wzrostu TWR bezpośrednio z głębokością najgorszego "
            "historycznego obsunięcia. Pokazuje, ile rocznego zwrotu przypada na jednostkę maksymalnego bólu spadkowego."
        ),
        "example": (
            "Roczny TWR na poziomie +14,0% przy maksymalnym obsunięciu −20,0% daje wskaźnik Calmara "
            "równy 14,0% / 20,0% = 0,70."
        ),
        "ranges": [
            ("< 0,0", "Ujemna składana stopa zwrotu w badanym okresie"),
            ("0,0 – 0,5", "Dodatni wzrost, ale przy wysokim koszcie obsunięć"),
            ("0,5 – 1,0", "Zdrowa równowaga dla portfela akcyjnego"),
            ("> 1,0", "Silny — roczna stopa zwrotu przewyższa najgłębsze obsunięcie"),
        ],
    },
    "var_95": {
        "title": "Dzienny Value at Risk (Historyczny VaR 95%)",
        "summary": "Próg dziennej straty przekraczany tylko w najgorsze 5% sesji.",
        "explanation": (
            "Wyznacza historyczną dzienną stratę, od której gorsze wyniki wystąpiły jedynie w 5% "
            "najgorszych dni giełdowych (średnio ok. 1 sesja w miesiącu) na podstawie dziennych zwrotów TWR."
        ),
        "example": (
            "Dzienny VaR 95% równy −1,85% dla portfela 100 000 PLN oznacza, że w 95% dni "
            "dzienna strata nie przekraczała −1 850 PLN, a średnio 1 na 20 dni była większa."
        ),
        "ranges": [
            ("0% do -1,2%", "Ograniczone jednodniowe ryzyko skrajne"),
            ("-1,2% do -2,5%", "Typowe dzienne ryzyko dla zdywersyfikowanego portfela akcji"),
            ("Gorzej niż -2,5%", "Podwyższone jednodniowe wahania spadkowe"),
        ],
    },
    "win_rate": {
        "title": "Skuteczność zamkniętych transakcji (Win Rate)",
        "summary": "Odsetek zamkniętych partii FIFO sprzedanych z zyskiem netto w PLN.",
        "explanation": (
            "Procent zamkniętych partii akcji (metodą FIFO), które zakończyły się zyskiem netto w PLN "
            "po uwzględnieniu kursów walut i prowizji. Strategia może być bardzo zyskowna nawet przy ~45% "
            "skuteczności, jeśli zyskowne pozycje są znacznie większe od stratnych."
        ),
        "example": (
            "Zamknięcie 12 partii FIFO, z których 8 przyniosło zysk w PLN, a 4 stratę, daje "
            "Win Rate = 8 / 12 = 66,67%."
        ),
        "ranges": [
            ("> 60%", "Wysoka powtarzalność zyskownych transakcji"),
            ("45% – 60%", "Zbalansowana — o wyniku decyduje relacja średniego zysku do straty"),
            ("< 45%", "Niska trafność — wymaga dużych zwycięzców do utrzymania dodatniego wyniku"),
        ],
    },
    "profit_factor": {
        "title": "Współczynnik zyskowności (Profit Factor)",
        "summary": "Zrealizowany zysk brutto przypadający na każdą 1 PLN zrealizowanej straty brutto.",
        "explanation": (
            "Mierzy, ile złotych zrealizowanego zysku brutto przypada na każdą złotówkę zrealizowanej "
            "straty brutto w zamkniętych partiach FIFO. Łączy skuteczność i relację zysku do straty w jedną liczbę."
        ),
        "example": (
            "Jeśli zyskowne sprzedaże dały łącznie +9 000 PLN, a stratne −4 000 PLN, to Profit Factor "
            "wynosi 9 000 / 4 000 = 2,25 (+5 000 PLN zysku netto)."
        ),
        "ranges": [
            ("< 1,00", "Straty przewyższają zyski na zamkniętych transakcjach"),
            ("1,00 – 1,50", "Dodatnia przewaga z umiarkowanym buforem nad stratami"),
            ("1,50 – 2,50", "Solidna — zdrowa relacja zrealizowanych zysków do strat"),
            ("> 2,50", "Bardzo silna — zyski wyraźnie przeważają nad stratami"),
        ],
    },
    "best_month": {
        "title": "Najlepszy miesiąc",
        "summary": "Najwyższa kalendarzowa miesięczna stopa zwrotu ważona czasem (TWR).",
        "explanation": (
            "Najmocniejszy pojedynczy miesiąc kalendarzowy w historii portfela w ujęciu TWR, "
            "niezniekształcony przez wpłaty dokonane w trakcie tego miesiąca."
        ),
        "example": (
            "Jeśli dzienne zwroty TWR w listopadzie złożyły się z 1,000 do 1,094, najlepszy "
            "miesiąc wynosi +9,40%."
        ),
        "ranges": [
            ("> +8%", "Silny udział we wzrostach podczas rynkowych rajdów"),
            ("0% do +8%", "Umiarkowany miesięczny szczyt"),
        ],
    },
    "worst_month": {
        "title": "Najgorszy miesiąc",
        "summary": "Najgłębszy kalendarzowy miesięczny spadek ważony czasem (TWR).",
        "explanation": (
            "Największy jednorazowy procentowy spadek wartości portfela w pojedynczym miesiącu "
            "kalendarzowym w ujęciu ważonym czasem."
        ),
        "example": (
            "Jeśli dzienne zwroty TWR we wrześniu spadły z 1,000 do 0,924, najgorszy miesiąc "
            "wynosi −7,60%."
        ),
        "ranges": [
            ("0% do -5%", "Łagodna najgorsza miesięczna korekta"),
            ("-5% do -10%", "Typowy miesiąc korekty na rynku akcji"),
            ("Gorzej niż -10%", "Gwałtowna miesięczna wyprzedaż"),
        ],
    },
    "fx_conversion_cost": {
        "title": "Szacunkowy koszt przewalutowania (0,5%)",
        "summary": "Szacowany koszt spreadu 0,5% przy wymianie PLN na waluty obce.",
        "explanation": (
            "Szacuje ukryty koszt przewalutowania przy zasilaniu subkont USD lub EUR z PLN przy "
            "standardowej marży XTB 0,5%. Koszt ten jest już zawarty w przeliczonych kwotach i nie jest odejmowany z NAV drugi raz."
        ),
        "example": (
            "Przewalutowanie łącznie 20 000 PLN na USD generuje szacowany koszt 20 000 × 0,005 = 100,00 PLN."
        ),
    },
    "investment_gain": {
        "title": "Czysty zysk inwestycyjny (PLN)",
        "summary": "Zysk w PLN ze zmian cen akcji, dywidend i odsetek, bez wpływu kursów walut.",
        "explanation": (
            "Izoluje część wyniku w PLN wynikającą wyłącznie ze zmian cen instrumentów, dywidend "
            "i odsetek w poszczególnych walutach, wycenioną po bieżących kursach walutowych."
        ),
        "example": (
            "Wpłata 10 000 USD, która rośnie do 12 000 USD (+2 000 USD zysku lokalnego) przy kursie "
            "USD/PLN = 4,00, daje +2 000 × 4,00 = +8 000,00 PLN czystego zysku inwestycyjnego."
        ),
    },
    "fx_gain": {
        "title": "Wynik walutowy FX (PLN)",
        "summary": "Zysk lub strata w PLN wynikająca ze zmian kursów walut na wpłaconym kapitale obcym.",
        "explanation": (
            "Izoluje wpływ umocnienia lub osłabienia złotego wobec walut obcych na bazę kapitałową "
            "portfela (łącznie z początkowym kosztem przewalutowania)."
        ),
        "example": (
            "Zakup 10 000 USD za 38 000 PLN (kurs 3,80) i późniejszy wzrost kursu USD/PLN do 4,05 "
            "dodaje 10 000 × 4,05 − 38 000 = +2 500,00 PLN zysku walutowego."
        ),
    },
    "pit38_revenue": {
        "title": "PIT-38 Sekcja C — Przychód",
        "summary": "Przychód ze sprzedaży akcji/ETF w wybranym roku przeliczony po kursie NBP z dnia D−1.",
        "explanation": (
            "Łączny przychód brutto ze sprzedaży akcji i ETF-ów w wybranym roku podatkowym, przeliczony "
            "na PLN po średnim kursie NBP Tabela A z ostatniego dnia roboczego poprzedzającego dzień sprzedaży."
        ),
        "example": (
            "Sprzedaż 10 akcji po 150 USD (1 500 USD) w poniedziałek 4 maja przy ostatnim kursie "
            "NBP (z 30 kwietnia) równym 4,0200 daje 6 030,00 PLN przychodu."
        ),
    },
    "pit38_costs": {
        "title": "PIT-38 — Koszty uzyskania przychodu",
        "summary": "Koszt zakupu sprzedanych akcji (FIFO) przeliczony po kursie NBP z D−1 zakupu plus prowizje.",
        "explanation": (
            "Historyczny koszt nabycia sprzedanych papierów wartościowych dopasowany metodą FIFO "
            "(każda partia po kursie NBP D−1 z dnia jej zakupu) powiększony o proporcjonalne prowizje."
        ),
        "example": (
            "Sprzedaż 5 akcji z partii 10 akcji kupionej za 1 000 USD przy kursie D−1 = 3,9000 "
            "przypisuje (5 / 10) × 1 000 × 3,9000 = 1 950,00 PLN kosztu podatkowego."
        ),
    },
    "pit38_income": {
        "title": "PIT-38 Sekcja C — Dochód / Strata",
        "summary": "Przychód minus koszty uzyskania przychodu w Sekcji C za wybrany rok.",
        "explanation": (
            "Dochód do opodatkowania albo strata podatkowa z zamkniętych transakcji w wybranym roku "
            "kalendarzowym. Ruchy kursów walut mogą wygenerować dochód w PLN nawet przy neutralnym wyniku w USD."
        ),
        "example": (
            "Przy 12 400,00 PLN przychodu i 9 400,00 PLN kosztów FIFO dochód wynosi +3 000,00 PLN "
            "(podatek 19% = 570 PLN)."
        ),
        "ranges": [
            ("Dochód > 0 PLN", "Opodatkowany zryczałtowaną stawką 19% (podatek Belki)"),
            ("Strata < 0 PLN", "0 PLN podatku w Sekcji C; stratę można rozliczać do 5 lat"),
        ],
    },
    "pit38_wht_credit": {
        "title": "Odliczenie podatku u źródła (WHT)",
        "summary": "Podatek zapłacony za granicą od dywidend podlegający odliczeniu w Polsce (do limitu UPO 15%).",
        "explanation": (
            "Zagraniczny podatek pobrany u źródła od dywidend zagranicznych (po kursie NBP D−1) "
            "pomniejsza polski 19% podatek maksymalnie do stawki z umowy UPO — standardowo 15% "
            "(10% dla UK/JP, art. 30a ust. 9 PIT). Polskie dywidendy z GPW są wyłączone z PIT-38."
        ),
        "example": (
            "Od dywidendy 100 USD (400 PLN) z 15% WHT w USA (60 PLN) lub 26,375% WHT w Niemczech: "
            "odliczenie w PIT-38 wynosi maks. 15% (60 PLN), więc do dopłaty w Polsce zostaje 16 PLN (4%)."
        ),
    },
    "pit38_total_tax": {
        "title": "Łączny podatek PIT-38 do zapłaty",
        "summary": "Szacowana kwota podatku PIT-38 w pełnych złotych (Sekcja C + dopłata od dywidend w Sekcji G).",
        "explanation": (
            "Łączne zobowiązanie PIT-38 zaokrąglone do pełnych złotych (art. 63 § 1 Ordynacji podatkowej): "
            "19% od zysków ze sprzedaży akcji/ETF/CFD (Sekcja C, z rozliczeniem T+1/T+2 i przenoszeniem strat "
            "do 5 lat) plus dopłata od dywidend zagranicznych (Sekcja G, poz. 47 − 48 z limitem UPO). "
            "Konta IKE/IKZE oraz polskie dywidendy są pomijane."
        ),
        "example": (
            "Jeśli zaokrąglony podatek z Sekcji C wynosi 570 PLN, a dopłata z Sekcji G (poz. 47 − 48) "
            "wynosi 48 PLN, kwota do przelewu na mikrorachunek podatkowy to 618 PLN."
        ),
    },
}


def get_localized_metric_copy(key: str, language: str = "en") -> dict[str, object]:
    """Return localized title, summary, explanation, example, and ranges for a metric key."""
    definition = METRIC_DEFINITIONS[key]
    base = definition.to_dict()
    base["formula_tex"] = FORMULA_TEX[key]
    base["summary"] = INDICATOR_SUMMARY[key]
    if str(language or "en").lower().startswith("pl") and key in METRIC_DEFINITIONS_PL:
        pl = METRIC_DEFINITIONS_PL[key]
        base["title"] = pl["title"]
        base["summary"] = pl["summary"]
        base["explanation"] = pl["explanation"]
        base["example"] = pl["example"]
        if "ranges" in pl and isinstance(pl["ranges"], list):
            pl_ranges = pl["ranges"]
            localized_ranges = []
            for idx, orig in enumerate(definition.ranges):
                if idx < len(pl_ranges):
                    band_pl, meaning_pl = pl_ranges[idx]
                    localized_ranges.append(
                        {"band": band_pl, "meaning": meaning_pl, "tone": orig.tone}
                    )
                else:
                    localized_ranges.append(asdict(orig))
            base["ranges"] = localized_ranges
    return base


def definitions_json_map(language: str = "en") -> dict[str, dict[str, object]]:
    """Serialize metric definitions, including offline MathJax source, in the requested language."""
    missing_tex = set(METRIC_DEFINITIONS) - set(FORMULA_TEX)
    missing_summary = set(METRIC_DEFINITIONS) - set(INDICATOR_SUMMARY)
    if missing_tex or missing_summary:
        raise KeyError(f"Indicator copy missing: tex={missing_tex} summary={missing_summary}")
    return {key: get_localized_metric_copy(key, language) for key in METRIC_DEFINITIONS}
