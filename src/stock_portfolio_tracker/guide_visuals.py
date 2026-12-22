"""Compact, theme-aware inline SVG micro-visualizations for indicator guides.

Each visual illustrates the geometry or decomposition of a financial indicator
using this portfolio's real numbers, without external dependencies or clutter.
Colors rely on CSS custom properties (``--gv-*``) so Light and Dark themes
update instantaneously.
"""

from __future__ import annotations

import html as html_lib
import math
from typing import Any

import numpy as np
import pandas as pd

_W = 560
_H = 148


def _esc(text: Any) -> str:
    return html_lib.escape(str(text or ""), quote=True)


def _finite(val: Any) -> float | None:
    if val is None:
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _fmt_pct(val: float | None, decimals: int = 2, sign: bool = True) -> str:
    if val is None or not math.isfinite(val):
        return "—"
    pat = f"{{:+.{decimals}f}}%" if sign else f"{{:.{decimals}f}}%"
    return pat.format(val * 100.0)


def _fmt_money_short(val: float, currency: str) -> str:
    av = abs(val)
    sign = "-" if val < 0 else ""
    if av >= 1_000_000:
        return f"{sign}{av / 1_000_000:.2f}M {currency}"
    if av >= 10_000:
        return f"{sign}{av / 1_000:.1f}k {currency}"
    return f"{val:,.0f} {currency}"


def _wrap_svg(body: str, *, label: str, height: int = _H) -> str:
    return (
        f"<svg class='gv-svg' viewBox='0 0 {_W} {height}' role='img' "
        f"aria-label='{_esc(label)}' xmlns='http://www.w3.org/2000/svg'>"
        f"{body}</svg>"
    )


def _visual_sharpe(
    *,
    ann_return: float | None,
    rf_annual: float,
    vol_annual: float,
    sharpe: float | None,
    is_pl: bool,
) -> str:
    if ann_return is None or vol_annual <= 0 or sharpe is None:
        return ""
    excess = ann_return - rf_annual
    max_abs = max(abs(ann_return), abs(rf_annual), vol_annual, 0.08) * 1.25
    x_min, x_max = 128.0, 520.0
    x_zero = x_min + (x_max - x_min) * (0.28 if ann_return >= -0.02 else 0.50)

    def sx(v: float) -> float:
        span = (x_max - x_zero) if v >= 0 else (x_zero - x_min)
        frac = max(-1.0, min(1.0, v / max_abs))
        return x_zero + frac * span

    x0 = sx(0.0)
    x_rf = sx(rf_annual)
    x_rp = sx(ann_return)
    ex_x1, ex_x2 = min(x_rf, x_rp), max(x_rf, x_rp)
    rp_x1, rp_x2 = min(x0, x_rp), max(x0, x_rp)
    rp_col = "var(--gv-pos)" if ann_return >= 0 else "var(--gv-neg)"
    ex_col = "var(--gv-pos)" if excess >= 0 else "var(--gv-neg)"
    lbl_ret = "Zwrot roczny" if is_pl else "Annual return"
    lbl_rf = "Stopa wolna (rf)" if is_pl else "Risk-free hurdle"
    lbl_ex = "Nadwyżka ponad rf" if is_pl else "Excess return"
    lbl_vol = "Zmienność (σ)" if is_pl else "Volatility (σ)"
    vol_w = max(8.0, min(x_max - x0, (vol_annual / max_abs) * (x_max - x0)))

    rp_lbl_x = (rp_x2 + 6) if ann_return >= 0 else max(128.0, rp_x1 - 6)
    rp_lbl_anc = "start" if ann_return >= 0 else "end"
    ex_lbl_x = (ex_x2 + 6) if excess >= 0 else max(128.0, ex_x1 - 6)
    ex_lbl_anc = "start" if excess >= 0 else "end"

    body = (
        # Zero baseline
        f"<line x1='{x0:.1f}' y1='18' x2='{x0:.1f}' y2='122' stroke='var(--gv-grid)' stroke-width='1.5'/>"
        f"<text x='{x0:.1f}' y='136' text-anchor='middle' class='gv-tick'>0%</text>"
        # Row 1: Portfolio annual return from 0% to r_p
        f"<text x='118' y='40' text-anchor='end' class='gv-lbl'>{_esc(lbl_ret)}</text>"
        f"<rect x='{rp_x1:.1f}' y='26' width='{max(4.0, rp_x2 - rp_x1):.1f}' height='20' rx='4' fill='{rp_col}' fill-opacity='0.82'/>"
        f"<text x='{rp_lbl_x:.1f}' y='40' text-anchor='{rp_lbl_anc}' class='gv-val'>{_esc(_fmt_pct(ann_return, 1))}</text>"
        # rf vertical dashed marker
        f"<line x1='{x_rf:.1f}' y1='16' x2='{x_rf:.1f}' y2='86' stroke='var(--gv-warn)' stroke-width='1.6' stroke-dasharray='4 3'/>"
        f"<text x='{x_rf:.1f}' y='13' text-anchor='middle' class='gv-tag-warn'>{_esc(lbl_rf)} {_esc(_fmt_pct(rf_annual, 2, sign=False))}</text>"
        # Row 2: Excess return span from rf to r_p
        f"<text x='118' y='74' text-anchor='end' class='gv-lbl'>{_esc(lbl_ex)}</text>"
        f"<rect x='{ex_x1:.1f}' y='60' width='{max(4.0, ex_x2 - ex_x1):.1f}' height='18' rx='4' fill='{ex_col}'/>"
        f"<text x='{ex_lbl_x:.1f}' y='73' text-anchor='{ex_lbl_anc}' class='gv-val' fill='{ex_col}'>{_esc(_fmt_pct(excess, 1))}</text>"
        # Row 3: Volatility bar (denominator)
        f"<text x='118' y='108' text-anchor='end' class='gv-lbl'>{_esc(lbl_vol)}</text>"
        f"<rect x='{x0:.1f}' y='94' width='{vol_w:.1f}' height='18' rx='4' fill='var(--gv-accent)' fill-opacity='0.78'/>"
        f"<text x='{min(x_max + 2, x0 + vol_w + 6):.1f}' y='107' class='gv-val'>{_esc(_fmt_pct(vol_annual, 1, sign=False))}</text>"
    )
    return _wrap_svg(body, label="Sharpe excess return vs volatility")


def _visual_sortino(
    *,
    daily: pd.Series,
    rf_annual: float,
    downside_daily: float | None,
    std_daily: float | None,
    is_pl: bool,
) -> str:
    if daily.empty or downside_daily is None:
        return ""
    rf_d = rf_annual / 252.0
    xs = np.linspace(-3.0, 3.0, 96)
    ys = np.exp(-0.5 * xs * xs)
    x0, x1 = 44.0, 516.0
    y_base, y_top = 112.0, 26.0
    # Position rf cutoff slightly right of center or left depending on mean
    mean_d = float(daily.mean())
    sigma = float(std_daily) if (std_daily and std_daily > 0) else 0.01
    z_rf = max(-1.6, min(1.6, (rf_d - mean_d) / sigma))

    def px(z: float) -> float:
        return x0 + (z + 3.0) / 6.0 * (x1 - x0)

    def py(h: float) -> float:
        return y_base - h * (y_base - y_top)

    left_pts = [f"{px(xs[0]):.1f},{y_base:.1f}"]
    right_pts = []
    full_pts = []
    for z, h in zip(xs, ys, strict=False):
        pt = f"{px(z):.1f},{py(h):.1f}"
        full_pts.append(pt)
        if z <= z_rf:
            left_pts.append(pt)
        if z >= z_rf:
            right_pts.append(pt)
    cut_x = px(z_rf)
    cut_y = py(math.exp(-0.5 * z_rf * z_rf))
    left_pts.extend([f"{cut_x:.1f},{cut_y:.1f}", f"{cut_x:.1f},{y_base:.1f}"])
    right_poly = (
        [f"{cut_x:.1f},{y_base:.1f}", f"{cut_x:.1f},{cut_y:.1f}"]
        + right_pts
        + [f"{px(xs[-1]):.1f},{y_base:.1f}"]
    )

    lbl_down = "Karane spadki (< rf/252)" if is_pl else "Penalized downside (< rf/252)"
    lbl_up = "Wzrosty (niekarane)" if is_pl else "Upside rallies (not penalized)"
    lbl_rf = f"Próg rf = {rf_annual * 100:.2f}%" if is_pl else f"Hurdle rf = {rf_annual * 100:.2f}%"
    dd_ann = downside_daily * math.sqrt(252.0)

    body = (
        f"<polygon points='{' '.join(left_pts)}' fill='var(--gv-neg)' fill-opacity='0.28'/>"
        f"<polygon points='{' '.join(right_poly)}' fill='var(--gv-pos)' fill-opacity='0.18'/>"
        f"<polyline points='{' '.join(full_pts)}' fill='none' stroke='var(--gv-accent)' stroke-width='2.2'/>"
        f"<line x1='{x0:.1f}' y1='{y_base:.1f}' x2='{x1:.1f}' y2='{y_base:.1f}' stroke='var(--gv-grid)' stroke-width='1.2'/>"
        f"<line x1='{cut_x:.1f}' y1='20' x2='{cut_x:.1f}' y2='{y_base + 4:.1f}' stroke='var(--gv-warn)' stroke-width='1.8' stroke-dasharray='4 3'/>"
        f"<text x='{cut_x:.1f}' y='15' text-anchor='middle' class='gv-tag-warn'>{_esc(lbl_rf)}</text>"
        f"<text x='{max(x0 + 6, (x0 + cut_x) / 2):.1f}' y='132' text-anchor='middle' class='gv-tag-neg'>{_esc(lbl_down)} · {_esc(_fmt_pct(dd_ann, 1, sign=False))}</text>"
        f"<text x='{min(x1 - 6, (cut_x + x1) / 2):.1f}' y='132' text-anchor='middle' class='gv-tag-pos'>{_esc(lbl_up)}</text>"
    )
    return _wrap_svg(body, label="Sortino downside-only risk distribution")


def _visual_max_drawdown(
    *,
    daily: pd.Series,
    mdd: float,
    mdd_start: pd.Timestamp | None,
    mdd_end: pd.Timestamp | None,
    peak: float | None,
    trough: float | None,
    is_pl: bool,
) -> str:
    if daily.empty or peak is None or trough is None or mdd >= 0:
        return ""
    wealth = (1.0 + daily).cumprod()
    # Downsample to <= 64 points while always keeping peak & trough indices
    idx_list = list(wealth.index)
    n = len(idx_list)
    step = max(1, n // 60)
    keep = set(range(0, n, step))
    keep.add(n - 1)
    if mdd_start in wealth.index:
        keep.add(idx_list.index(mdd_start))
    if mdd_end in wealth.index:
        keep.add(idx_list.index(mdd_end))
    ordered = sorted(keep)
    vals = [float(wealth.iloc[i]) for i in ordered]
    # Prepend 1.0 baseline if peak was initial 1.0
    xs_idx = list(range(len(vals)))
    y_min = min(min(vals), trough) * 0.97
    y_max = max(max(vals), peak, 1.0) * 1.03
    if y_max <= y_min:
        y_max = y_min + 0.1
    x0, x1 = 38.0, 524.0
    y_top, y_bot = 24.0, 114.0

    def sx(pos: int) -> float:
        return x0 + (pos / max(1, len(vals) - 1)) * (x1 - x0)

    def sy(v: float) -> float:
        return y_bot - ((v - y_min) / (y_max - y_min)) * (y_bot - y_top)

    pts = [f"{sx(i):.1f},{sy(v):.1f}" for i, v in zip(xs_idx, vals, strict=False)]
    # Find peak & trough positions in downsampled array
    p_pos = 0
    t_pos = len(vals) - 1
    if mdd_start in wealth.index:
        orig_p = idx_list.index(mdd_start)
        if orig_p in ordered:
            p_pos = ordered.index(orig_p)
    if mdd_end in wealth.index:
        orig_t = idx_list.index(mdd_end)
        if orig_t in ordered:
            t_pos = ordered.index(orig_t)
    px_p, py_p = sx(p_pos), sy(peak)
    px_t, py_t = sx(t_pos), sy(trough)

    # Shaded drop area between peak and trough
    drop_poly = [f"{px_p:.1f},{py_p:.1f}"]
    for i in range(p_pos, t_pos + 1):
        drop_poly.append(f"{sx(i):.1f},{sy(vals[i]):.1f}")
    drop_poly.append(f"{px_t:.1f},{py_p:.1f}")

    lbl_peak = "Szczyt" if is_pl else "Peak"
    lbl_trough = "Dołek" if is_pl else "Trough"

    body = (
        f"<line x1='{x0:.1f}' y1='{y_bot:.1f}' x2='{x1:.1f}' y2='{y_bot:.1f}' stroke='var(--gv-grid)' stroke-width='1.1'/>"
        f"<polygon points='{' '.join(drop_poly)}' fill='var(--gv-neg)' fill-opacity='0.22'/>"
        f"<line x1='{px_p:.1f}' y1='{py_p:.1f}' x2='{px_t:.1f}' y2='{py_p:.1f}' stroke='var(--gv-neg)' stroke-width='1.3' stroke-dasharray='4 3'/>"
        f"<line x1='{px_t:.1f}' y1='{py_p:.1f}' x2='{px_t:.1f}' y2='{py_t:.1f}' stroke='var(--gv-neg)' stroke-width='2.0'/>"
        f"<polyline points='{' '.join(pts)}' fill='none' stroke='var(--gv-accent)' stroke-width='2.2'/>"
        f"<circle cx='{px_p:.1f}' cy='{py_p:.1f}' r='4.2' fill='var(--gv-pos)' stroke='var(--gv-card)' stroke-width='1.5'/>"
        f"<circle cx='{px_t:.1f}' cy='{py_t:.1f}' r='4.2' fill='var(--gv-neg)' stroke='var(--gv-card)' stroke-width='1.5'/>"
        f"<text x='{max(x0 + 28, min(x1 - 36, px_p)):.1f}' y='{max(14.0, py_p - 8):.1f}' text-anchor='middle' class='gv-tag-pos'>{_esc(lbl_peak)} {peak:.3f}</text>"
        f"<text x='{max(x0 + 40, min(x1 - 44, px_t)):.1f}' y='{min(134.0, py_t + 16):.1f}' text-anchor='middle' class='gv-tag-neg'>{_esc(lbl_trough)} {trough:.3f} ({_esc(_fmt_pct(mdd, 1))})</text>"
    )
    return _wrap_svg(body, label="Max drawdown peak to trough wealth curve")


def _visual_var95(*, daily: pd.Series, var_95: float, is_pl: bool) -> str:
    if len(daily) < 5:
        return ""
    arr = daily.to_numpy(dtype=float)
    lo = float(np.percentile(arr, 1))
    hi = float(np.percentile(arr, 99))
    span = max(hi - lo, 0.01)
    lo -= span * 0.1
    hi += span * 0.1
    bins = 26
    counts, edges = np.histogram(arr, bins=bins, range=(lo, hi))
    max_c = max(int(counts.max()), 1)
    x0, x1 = 36.0, 524.0
    y_top, y_bot = 26.0, 110.0
    bw = (x1 - x0) / bins

    def sx(v: float) -> float:
        return x0 + max(0.0, min(1.0, (v - lo) / (hi - lo))) * (x1 - x0)

    bars = []
    for i, cnt in enumerate(counts):
        if cnt <= 0:
            continue
        mid = 0.5 * (edges[i] + edges[i + 1])
        bh = (cnt / max_c) * (y_bot - y_top)
        bx = x0 + i * bw + 1.0
        col = "var(--gv-neg)" if mid <= var_95 else "var(--gv-accent)"
        op = "0.88" if mid <= var_95 else "0.52"
        bars.append(
            f"<rect x='{bx:.1f}' y='{y_bot - bh:.1f}' width='{max(2.0, bw - 2.0):.1f}' "
            f"height='{bh:.1f}' rx='2.5' fill='{col}' fill-opacity='{op}'/>"
        )
    vx = sx(var_95)
    zx = sx(0.0)
    lbl_tail = "Najgorsze 5%" if is_pl else "Worst 5% tail"
    lbl_body = "95% sesji powyżej VaR" if is_pl else "95% of days above VaR"
    body = (
        f"<line x1='{x0:.1f}' y1='{y_bot:.1f}' x2='{x1:.1f}' y2='{y_bot:.1f}' stroke='var(--gv-grid)' stroke-width='1.2'/>"
        f"<line x1='{zx:.1f}' y1='{y_top:.1f}' x2='{zx:.1f}' y2='{y_bot + 4:.1f}' stroke='var(--gv-grid)' stroke-width='1.1' stroke-dasharray='3 3'/>"
        + "".join(bars)
        + f"<line x1='{vx:.1f}' y1='18' x2='{vx:.1f}' y2='{y_bot + 5:.1f}' stroke='var(--gv-neg)' stroke-width='2.0' stroke-dasharray='4 3'/>"
        f"<text x='{max(x0 + 52, min(x1 - 52, vx)):.1f}' y='14' text-anchor='middle' class='gv-tag-neg'>VaR 95% = {_esc(_fmt_pct(var_95, 2))}</text>"
        f"<text x='{max(x0 + 38, (x0 + vx) / 2):.1f}' y='132' text-anchor='middle' class='gv-tag-neg'>{_esc(lbl_tail)}</text>"
        f"<text x='{min(x1 - 68, (vx + x1) / 2):.1f}' y='132' text-anchor='middle' class='gv-tick'>{_esc(lbl_body)}</text>"
    )
    return _wrap_svg(body, label="Empirical daily return distribution and 5% VaR cutoff")


def _visual_volatility(*, vol_annual: float, is_pl: bool) -> str:
    if not math.isfinite(vol_annual) or vol_annual <= 0:
        return ""
    cx = _W / 2.0
    max_s = max(vol_annual, 0.25) * 1.25
    half_w = 210.0
    band_w = min(half_w, (vol_annual / max_s) * half_w)
    ref_w = min(half_w, (0.16 / max_s) * half_w)
    lbl_port = "Twój portfel (±1σ rocznie)" if is_pl else "Your portfolio (±1σ annual)"
    lbl_ref = "Typowy indeks akcji (~16%)" if is_pl else "Typical equity index (~16%)"
    body = (
        f"<line x1='{cx - half_w:.1f}' y1='74' x2='{cx + half_w:.1f}' y2='74' stroke='var(--gv-grid)' stroke-width='1.5'/>"
        f"<line x1='{cx:.1f}' y1='26' x2='{cx:.1f}' y2='116' stroke='var(--gv-grid)' stroke-width='1.4' stroke-dasharray='3 3'/>"
        # Portfolio band
        f"<rect x='{cx - band_w:.1f}' y='42' width='{band_w * 2:.1f}' height='24' rx='6' fill='var(--gv-accent)' fill-opacity='0.24' stroke='var(--gv-accent)' stroke-width='1.6'/>"
        f"<text x='{cx:.1f}' y='34' text-anchor='middle' class='gv-val'>{_esc(lbl_port)}: ±{_esc(_fmt_pct(vol_annual, 1, sign=False))}</text>"
        f"<text x='{cx - band_w:.1f}' y='58' text-anchor='end' dx='-6' class='gv-tag-neg'>−{_esc(_fmt_pct(vol_annual, 1, sign=False))}</text>"
        f"<text x='{cx + band_w:.1f}' y='58' text-anchor='start' dx='6' class='gv-tag-pos'>+{_esc(_fmt_pct(vol_annual, 1, sign=False))}</text>"
        # Reference index band
        f"<rect x='{cx - ref_w:.1f}' y='84' width='{ref_w * 2:.1f}' height='14' rx='4' fill='var(--gv-muted-bar)'/>"
        f"<text x='{cx:.1f}' y='118' text-anchor='middle' class='gv-tick'>{_esc(lbl_ref)}</text>"
    )
    return _wrap_svg(body, label="Annual volatility dispersion band")


def _visual_alpha_beta(
    *,
    beta: float | None,
    alpha: float | None,
    bench_name: str,
    mode: str,
    is_pl: bool,
) -> str:
    if beta is None:
        return ""
    cx, cy = 200.0, 76.0
    x0, x1 = 64.0, 336.0
    y0, y1 = 22.0, 128.0
    # Draw benchmark slope=1 dashed, portfolio slope=beta solid, plus alpha intercept shift
    alpha_px = max(-24.0, min(24.0, (alpha or 0.0) * 140.0)) if mode == "alpha" else 0.0
    clamped_b = max(-0.5, min(2.2, beta))
    scale_x = 108.0
    scale_y = 32.0

    def pt(mx: float, b_slope: float, a_shift: float = 0.0) -> tuple[float, float]:
        x = cx + mx * scale_x
        y = cy - mx * b_slope * scale_y - a_shift
        return x, max(y0 + 4, min(y1 - 4, y))

    bx1, by1 = pt(-1.0, 1.0)
    bx2, by2 = pt(1.0, 1.0)
    px1, py1 = pt(-1.0, clamped_b, alpha_px)
    px2, py2 = pt(1.0, clamped_b, alpha_px)

    alpha_arrow = ""
    if mode == "alpha" and alpha is not None:
        col = "var(--gv-pos)" if alpha >= 0 else "var(--gv-neg)"
        alpha_arrow = (
            f"<line x1='{cx:.1f}' y1='{cy:.1f}' x2='{cx:.1f}' y2='{cy - alpha_px:.1f}' stroke='{col}' stroke-width='3'/>"
            f"<circle cx='{cx:.1f}' cy='{cy - alpha_px:.1f}' r='4' fill='{col}'/>"
            f"<text x='{cx + 8:.1f}' y='{cy - alpha_px / 2 + 4:.1f}' class='gv-val' fill='{col}'>α = {_esc(_fmt_pct(alpha, 2))}</text>"
        )

    short_bench = bench_name if len(bench_name) <= 16 else f"{bench_name[:15]}…"
    lbl_bench = f"{short_bench} (β = 1.0)"
    lbl_port = f"Portfel (β = {beta:.2f})" if is_pl else f"Portfolio (β = {beta:.2f})"
    lbl_x = "Ruch rynku" if is_pl else "Benchmark move"
    lbl_y = "Ruch portfela" if is_pl else "Portfolio move"

    body = (
        # Axes
        f"<line x1='{x0:.1f}' y1='{cy:.1f}' x2='{x1:.1f}' y2='{cy:.1f}' stroke='var(--gv-grid)' stroke-width='1.2'/>"
        f"<line x1='{cx:.1f}' y1='{y0:.1f}' x2='{cx:.1f}' y2='{y1:.1f}' stroke='var(--gv-grid)' stroke-width='1.2'/>"
        # Reference slope = 1
        f"<line x1='{bx1:.1f}' y1='{by1:.1f}' x2='{bx2:.1f}' y2='{by2:.1f}' stroke='var(--gv-muted-stroke)' stroke-width='1.8' stroke-dasharray='5 4'/>"
        # Portfolio line
        f"<line x1='{px1:.1f}' y1='{py1:.1f}' x2='{px2:.1f}' y2='{py2:.1f}' stroke='var(--gv-accent)' stroke-width='2.6'/>"
        f"{alpha_arrow}"
        f"<text x='{x1:.1f}' y='{cy + 15:.1f}' text-anchor='end' class='gv-tick'>{_esc(lbl_x)}</text>"
        f"<text x='{cx:.1f}' y='14' text-anchor='middle' class='gv-tick'>{_esc(lbl_y)}</text>"
        # Legend on right (generous room so benchmark name never clips)
        f"<line x1='364' y1='48' x2='382' y2='48' stroke='var(--gv-accent)' stroke-width='2.6'/>"
        f"<text x='388' y='52' class='gv-lbl'>{_esc(lbl_port)}</text>"
        f"<line x1='364' y1='72' x2='382' y2='72' stroke='var(--gv-muted-stroke)' stroke-width='1.8' stroke-dasharray='4 3'/>"
        f"<text x='388' y='76' class='gv-tick'>{_esc(lbl_bench)}</text>"
    )
    return _wrap_svg(body, label="CAPM beta slope and alpha intercept")


def _visual_two_bars(
    *,
    label_a: str,
    val_a: float,
    text_a: str,
    col_a: str,
    label_b: str,
    val_b: float,
    text_b: str,
    col_b: str,
    footer: str = "",
    aria: str = "Comparison bars",
) -> str:
    mx = max(abs(val_a), abs(val_b), 1e-9)
    x0 = 166.0
    max_w = 278.0
    wa = max(6.0, (abs(val_a) / mx) * max_w)
    wb = max(6.0, (abs(val_b) / mx) * max_w)
    body = (
        f"<text x='156' y='45' text-anchor='end' class='gv-lbl'>{_esc(label_a)}</text>"
        f"<rect x='{x0:.1f}' y='28' width='{wa:.1f}' height='24' rx='5' fill='{col_a}' fill-opacity='0.86'/>"
        f"<text x='{x0 + wa + 8:.1f}' y='45' class='gv-val'>{_esc(text_a)}</text>"
        f"<text x='156' y='87' text-anchor='end' class='gv-lbl'>{_esc(label_b)}</text>"
        f"<rect x='{x0:.1f}' y='70' width='{wb:.1f}' height='24' rx='5' fill='{col_b}' fill-opacity='0.86'/>"
        f"<text x='{x0 + wb + 8:.1f}' y='87' class='gv-val'>{_esc(text_b)}</text>"
        + (
            f"<text x='{_W / 2:.1f}' y='124' text-anchor='middle' class='gv-tick'>{_esc(footer)}</text>"
            if footer
            else ""
        )
    )
    return _wrap_svg(body, label=aria, height=136)


def _visual_stacked_split(
    *,
    segments: list[tuple[str, float, str, str]],
    title_right: str,
    aria: str,
) -> str:
    clean = [(lbl, max(0.0, float(v)), txt, col) for lbl, v, txt, col in segments if v > 0]
    total = sum(v for _, v, _, _ in clean)
    if total <= 0:
        return ""
    x0, bar_w = 32.0, 496.0
    y_bar, bar_h = 34.0, 32.0
    cur_x = x0
    rects = []
    legends = []
    for idx, (lbl, val, txt, col) in enumerate(clean):
        w = max(4.0, (val / total) * bar_w)
        if idx == len(clean) - 1:
            w = max(4.0, x0 + bar_w - cur_x)
        pct = val / total * 100.0
        rects.append(
            f"<rect x='{cur_x:.1f}' y='{y_bar:.1f}' width='{w:.1f}' height='{bar_h:.1f}' "
            f"rx='5' fill='{col}' fill-opacity='0.88'/>"
        )
        if w >= 56:
            rects.append(
                f"<text x='{cur_x + w / 2:.1f}' y='{y_bar + 20.5:.1f}' text-anchor='middle' "
                f"class='gv-onbar'>{pct:.1f}%</text>"
            )
        cur_x += w
        lx = x0 + (idx % 3) * 170.0
        ly = 92.0 + (idx // 3) * 22.0
        legends.append(
            f"<rect x='{lx:.1f}' y='{ly - 9:.1f}' width='10' height='10' rx='3' fill='{col}'/>"
            f"<text x='{lx + 15:.1f}' y='{ly:.1f}' class='gv-lbl'>{_esc(lbl)}: {_esc(txt)}</text>"
        )
    body = (
        f"<text x='{x0 + bar_w:.1f}' y='22' text-anchor='end' class='gv-val'>{_esc(title_right)}</text>"
        + "".join(rects)
        + "".join(legends)
    )
    return _wrap_svg(body, label=aria, height=122)


def _visual_monthly_bars(
    *,
    monthly: pd.Series,
    highlight_kind: str,
    is_pl: bool,
) -> str:
    if monthly.empty:
        return ""
    view = monthly.tail(18)
    n = len(view)
    vals = [float(v) for v in view.tolist()]
    labels = [pd.Timestamp(dt).strftime("%b %y") for dt in view.index]
    target_idx = int(np.argmax(vals)) if highlight_kind == "best" else int(np.argmin(vals))
    max_abs = max(max(abs(v) for v in vals), 0.02)
    x0, x1 = 28.0, 532.0
    y_zero = 74.0
    max_h = 46.0
    bw = (x1 - x0) / max(n, 1)
    bars = []
    for i, v in enumerate(vals):
        h = max(2.5, (abs(v) / max_abs) * max_h)
        bx = x0 + i * bw + max(1.0, bw * 0.14)
        rw = max(4.0, bw * 0.72)
        by = y_zero - h if v >= 0 else y_zero
        is_hl = i == target_idx
        col = "var(--gv-pos)" if v >= 0 else "var(--gv-neg)"
        op = "1.0" if is_hl else "0.42"
        stroke = " stroke='var(--gv-ink)' stroke-width='1.2'" if is_hl else ""
        bars.append(
            f"<rect x='{bx:.1f}' y='{by:.1f}' width='{rw:.1f}' height='{h:.1f}' rx='2.5' "
            f"fill='{col}' fill-opacity='{op}'{stroke}/>"
        )
        if is_hl:
            ty = (by - 6) if v >= 0 else (by + h + 13)
            cls = "gv-tag-pos" if v >= 0 else "gv-tag-neg"
            tx = max(x0 + 46, min(x1 - 46, bx + rw / 2))
            bars.append(
                f"<text x='{tx:.1f}' y='{ty:.1f}' text-anchor='middle' class='{cls}'>"
                f"{_esc(labels[i])} · {_esc(_fmt_pct(v, 1))}</text>"
            )
    foot = f"Ostatnie {n} mies. zwrotów TWR" if is_pl else f"Last {n} calendar-month TWR returns"
    body = (
        f"<line x1='{x0:.1f}' y1='{y_zero:.1f}' x2='{x1:.1f}' y2='{y_zero:.1f}' stroke='var(--gv-grid)' stroke-width='1.2'/>"
        + "".join(bars)
        + f"<text x='{_W / 2:.1f}' y='140' text-anchor='middle' class='gv-tick'>{_esc(foot)}</text>"
    )
    return _wrap_svg(body, label="Monthly TWR returns bar chart", height=148)


def _visual_deposits_bars(*, deposit_ops: pd.DataFrame | None, currency: str, is_pl: bool) -> str:
    if deposit_ops is None or deposit_ops.empty or "year_month" not in deposit_ops.columns:
        return ""
    grouped = deposit_ops.groupby("year_month")["amount"].sum().sort_index().tail(18)
    if grouped.empty:
        return ""
    vals = [float(v) for v in grouped.tolist()]
    n = len(vals)
    mx = max(max(vals), 1.0)
    x0, x1 = 30.0, 530.0
    y_bot, y_top = 108.0, 26.0
    bw = (x1 - x0) / max(n, 1)
    bars = []
    for i, v in enumerate(vals):
        h = max(3.0, (v / mx) * (y_bot - y_top))
        bx = x0 + i * bw + max(1.0, bw * 0.14)
        rw = max(4.0, bw * 0.72)
        bars.append(
            f"<rect x='{bx:.1f}' y='{y_bot - h:.1f}' width='{rw:.1f}' height='{h:.1f}' rx='3' "
            f"fill='var(--gv-accent)' fill-opacity='0.78'/>"
        )
    avg = sum(vals) / n
    avg_y = y_bot - (avg / mx) * (y_bot - y_top)
    lbl_avg = (
        f"Średnia mies. {_fmt_money_short(avg, currency)}"
        if is_pl
        else f"Monthly avg {_fmt_money_short(avg, currency)}"
    )
    body = (
        f"<line x1='{x0:.1f}' y1='{y_bot:.1f}' x2='{x1:.1f}' y2='{y_bot:.1f}' stroke='var(--gv-grid)' stroke-width='1.2'/>"
        + "".join(bars)
        + f"<line x1='{x0:.1f}' y1='{avg_y:.1f}' x2='{x1:.1f}' y2='{avg_y:.1f}' stroke='var(--gv-warn)' stroke-width='1.4' stroke-dasharray='4 3'/>"
        f"<text x='{x1:.1f}' y='{max(14.0, avg_y - 5):.1f}' text-anchor='end' class='gv-tag-warn'>{_esc(lbl_avg)}</text>"
        f"<text x='{_W / 2:.1f}' y='128' text-anchor='middle' class='gv-tick'>"
        f"{_esc('Miesięczne wpłaty zewnętrzne' if is_pl else 'Monthly external deposits')}</text>"
    )
    return _wrap_svg(body, label="Monthly external deposit rhythm", height=136)


def _visual_returns_compare(
    *,
    twr: float,
    mwr: float | None,
    roi: float,
    highlight: str,
    is_pl: bool,
) -> str:
    items = [
        ("TWR", twr, highlight == "twr"),
        ("MWR", mwr if mwr is not None else 0.0, highlight == "mwr"),
        ("ROI", roi, highlight == "roi"),
    ]
    mx = max(max(abs(v) for _, v, _ in items), 0.05) * 1.15
    x_min, x_max = 128.0, 494.0
    has_neg = any(v < 0 for _, v, _ in items)
    x_zero = (x_min + x_max) / 2.0 if has_neg else x_min
    rows = []
    for idx, (lbl, val, is_hl) in enumerate(items):
        y = 22.0 + idx * 34.0
        span = (x_max - x_zero) if val >= 0 else (x_zero - x_min)
        w = max(4.0, (abs(val) / mx) * span)
        bx = x_zero if val >= 0 else (x_zero - w)
        col = (
            "var(--gv-pos)"
            if (is_hl and val >= 0)
            else "var(--gv-neg)"
            if (is_hl and val < 0)
            else "var(--gv-muted-bar)"
        )
        lbl_cls = "gv-val" if is_hl else "gv-lbl"
        tx = (bx + w + 6) if val >= 0 else max(x_min - 6, bx - 6)
        anc = "start" if val >= 0 else "end"
        rows.append(
            f"<text x='116' y='{y + 15:.1f}' text-anchor='end' class='{lbl_cls}'>{_esc(lbl)}</text>"
            f"<rect x='{bx:.1f}' y='{y:.1f}' width='{w:.1f}' height='20' rx='4' fill='{col}' fill-opacity='{'0.92' if is_hl else '0.72'}'/>"
            f"<text x='{tx:.1f}' y='{y + 15:.1f}' text-anchor='{anc}' class='{lbl_cls}'>{_esc(_fmt_pct(val, 2))}</text>"
        )
    foot = (
        "TWR pomija moment wpłat · MWR waży je czasem pracy kapitału"
        if is_pl
        else "TWR removes deposit timing · MWR weights each deposit by time invested"
    )
    body = (
        f"<line x1='{x_zero:.1f}' y1='14' x2='{x_zero:.1f}' y2='116' stroke='var(--gv-grid)' stroke-width='1.4'/>"
        + "".join(rows)
        + f"<text x='{_W / 2:.1f}' y='134' text-anchor='middle' class='gv-tick'>{_esc(foot)}</text>"
    )
    return _wrap_svg(body, label="Comparison of TWR, MWR, and ROI", height=142)


def _visual_signed_pair(
    *,
    label_a: str,
    val_a: float,
    hl_a: bool,
    label_b: str,
    val_b: float,
    hl_b: bool,
    currency: str,
    footer: str,
    aria: str,
) -> str:
    mx = max(abs(val_a), abs(val_b), 1.0) * 1.15
    x_min, x_max = 156.0, 488.0
    x_zero = (x_min + x_max) / 2.0 if (val_a < 0 or val_b < 0) else x_min
    rows = []
    for idx, (lbl, val, hl) in enumerate([(label_a, val_a, hl_a), (label_b, val_b, hl_b)]):
        y = 26.0 + idx * 42.0
        span = (x_max - x_zero) if val >= 0 else (x_zero - x_min)
        w = max(5.0, (abs(val) / mx) * span)
        bx = x_zero if val >= 0 else (x_zero - w)
        col = "var(--gv-pos)" if val >= 0 else "var(--gv-neg)"
        op = "0.92" if hl else "0.35"
        tx = (bx + w + 7) if val >= 0 else (bx - 7)
        anc = "start" if val >= 0 else "end"
        cls = "gv-val" if hl else "gv-lbl"
        rows.append(
            f"<text x='146' y='{y + 16:.1f}' text-anchor='end' class='{cls}'>{_esc(lbl)}</text>"
            f"<rect x='{bx:.1f}' y='{y:.1f}' width='{w:.1f}' height='22' rx='5' fill='{col}' fill-opacity='{op}'/>"
            f"<text x='{tx:.1f}' y='{y + 16:.1f}' text-anchor='{anc}' class='{cls}'>{_esc(_fmt_money_short(val, currency))}</text>"
        )
    body = (
        f"<line x1='{x_zero:.1f}' y1='16' x2='{x_zero:.1f}' y2='102' stroke='var(--gv-grid)' stroke-width='1.4'/>"
        + "".join(rows)
        + f"<text x='{_W / 2:.1f}' y='124' text-anchor='middle' class='gv-tick'>{_esc(footer)}</text>"
    )
    return _wrap_svg(body, label=aria, height=134)


def build_core_visual(
    key: str, data: Any, *, daily: pd.Series, ctx: dict[str, Any], is_pl: bool
) -> str:
    """Return a clean inline SVG string for core portfolio/risk/FX indicators."""
    measures = data.measures
    risk = data.risk
    currency = data.currency
    nav_val = float(measures.final_value)
    invested = float(measures.invested)
    withdrawn = float(measures.withdrawn)
    gain = float(measures.gain)

    if key == "nav":
        cash_col = f"cash_{currency.lower()}"
        cash = float(data.nav[cash_col].iloc[-1]) if cash_col in data.nav.columns else 0.0
        holdings = max(0.0, nav_val - cash)
        return _visual_stacked_split(
            segments=[
                (
                    "Otwarte pozycje" if is_pl else "Holdings",
                    holdings,
                    _fmt_money_short(holdings, currency),
                    "var(--gv-accent)",
                ),
                (
                    "Gotówka" if is_pl else "Cash",
                    max(0.0, cash),
                    _fmt_money_short(cash, currency),
                    "var(--gv-pos)",
                ),
            ],
            title_right=f"NAV = {_fmt_money_short(nav_val, currency)}",
            aria="Portfolio NAV split between holdings and cash",
        )

    if key == "contributions":
        return _visual_deposits_bars(deposit_ops=data.deposit_ops, currency=currency, is_pl=is_pl)

    if key in {"profit_loss", "roi"}:
        total_out = nav_val + withdrawn
        return _visual_two_bars(
            label_a="Wpłaty brutto" if is_pl else "Contributions",
            val_a=invested,
            text_a=_fmt_money_short(invested, currency),
            col_a="var(--gv-muted-bar)",
            label_b="NAV + wypłaty" if is_pl else "NAV + withdrawals",
            val_b=total_out,
            text_b=_fmt_money_short(total_out, currency),
            col_b="var(--gv-pos)" if gain >= 0 else "var(--gv-neg)",
            footer=(
                f"{'Zysk / strata' if is_pl else 'Net P&L'}: "
                f"{'+' if gain > 0 else ''}{_fmt_money_short(gain, currency)} "
                f"({_fmt_pct(float(measures.roi), 2)})"
            ),
            aria="Contributions versus current value plus withdrawals",
        )

    if key in {"mwr_xirr", "twr"}:
        return _visual_returns_compare(
            twr=float(measures.twr),
            mwr=_finite(measures.mwr),
            roi=float(measures.roi),
            highlight="mwr" if key == "mwr_xirr" else "twr",
            is_pl=is_pl,
        )

    if key == "volatility":
        return _visual_volatility(vol_annual=float(risk.volatility_annual), is_pl=is_pl)

    if key == "sharpe":
        ann_ret = float(daily.mean()) * 252.0 if not daily.empty else None
        return _visual_sharpe(
            ann_return=ann_ret,
            rf_annual=float(getattr(risk, "risk_free_annual", 0.0) or 0.0),
            vol_annual=float(risk.volatility_annual),
            sharpe=_finite(risk.sharpe),
            is_pl=is_pl,
        )

    if key == "sortino":
        rf_annual = float(getattr(risk, "risk_free_annual", 0.0) or 0.0)
        excess = daily - rf_annual / 252.0
        dd = float(np.sqrt(np.minimum(excess, 0).pow(2).mean())) if not excess.empty else None
        std_d = float(daily.std()) if len(daily) > 1 else None
        return _visual_sortino(
            daily=daily, rf_annual=rf_annual, downside_daily=dd, std_daily=std_d, is_pl=is_pl
        )

    if key in {"alpha", "beta"}:
        primary = ctx.get("primary_benchmark")
        if primary is None:
            return ""
        return _visual_alpha_beta(
            beta=_finite(primary.beta),
            alpha=_finite(primary.alpha_annual),
            bench_name=str(primary.name or "Benchmark"),
            mode=key,
            is_pl=is_pl,
        )

    if key == "max_drawdown":
        return _visual_max_drawdown(
            daily=daily,
            mdd=float(risk.max_drawdown),
            mdd_start=ctx.get("mdd_start"),
            mdd_end=ctx.get("mdd_end"),
            peak=ctx.get("mdd_peak"),
            trough=ctx.get("mdd_trough"),
            is_pl=is_pl,
        )

    if key == "calmar":
        ann = _finite(ctx.get("calmar_annual"))
        mdd = abs(float(risk.max_drawdown))
        if ann is None or mdd <= 0:
            return ""
        return _visual_two_bars(
            label_a="Roczny TWR" if is_pl else "Annualized TWR",
            val_a=ann,
            text_a=_fmt_pct(ann, 1),
            col_a="var(--gv-pos)" if ann >= 0 else "var(--gv-neg)",
            label_b="|Max Drawdown|",
            val_b=mdd,
            text_b=_fmt_pct(mdd, 1, sign=False),
            col_b="var(--gv-neg)",
            footer=f"Calmar = {_fmt_pct(ann, 1)} / {_fmt_pct(mdd, 1, sign=False)} = {ann / mdd:.2f}",
            aria="Annualized TWR versus maximum drawdown magnitude",
        )

    if key == "var_95":
        return _visual_var95(daily=daily, var_95=float(risk.var_95_daily), is_pl=is_pl)

    if key in {"best_month", "worst_month"}:
        monthly = ctx.get("monthly")
        if monthly is None or monthly.empty:
            return ""
        return _visual_monthly_bars(
            monthly=monthly,
            highlight_kind="best" if key == "best_month" else "worst",
            is_pl=is_pl,
        )

    if key == "win_rate":
        stats = data.trade_stats or {}
        wins = int(stats.get("winning_lots") or 0)
        closed = int(stats.get("closed_lots") or 0)
        losses = max(0, closed - wins)
        if closed <= 0:
            return ""
        return _visual_stacked_split(
            segments=[
                ("Zyskowne" if is_pl else "Winning", wins, str(wins), "var(--gv-pos)"),
                ("Stratne / 0" if is_pl else "Losing / flat", losses, str(losses), "var(--gv-neg)"),
            ],
            title_right=f"{wins} / {closed} ({wins / closed * 100:.1f}%)",
            aria="Winning versus losing closed FIFO lots",
        )

    if key == "profit_factor":
        gp = float(ctx.get("gross_profit") or 0.0)
        gl = abs(float(ctx.get("gross_loss") or 0.0))
        if gp <= 0 and gl <= 0:
            return ""
        pf_txt = f"{gp / gl:.2f}" if gl > 0 else "∞"
        return _visual_two_bars(
            label_a="Zysk brutto" if is_pl else "Gross profit",
            val_a=gp,
            text_a=_fmt_money_short(gp, "PLN"),
            col_a="var(--gv-pos)",
            label_b="|Strata brutto|" if is_pl else "|Gross loss|",
            val_b=gl,
            text_b=_fmt_money_short(gl, "PLN"),
            col_b="var(--gv-neg)",
            footer=f"Profit Factor = {pf_txt}",
            aria="Realized gross profit versus gross loss",
        )

    if key == "fx_conversion_cost":
        converted = float(data.conversion_stats.get("total_pln_converted", 0.0) or 0.0)
        fee = float(data.conversion_stats.get("total_loss_pln", 0.0) or 0.0)
        if converted <= 0:
            return ""
        return _visual_stacked_split(
            segments=[
                (
                    "Kapitał netto (99,5%)" if is_pl else "Net capital (99.5%)",
                    max(0.0, converted - fee),
                    _fmt_money_short(converted - fee, "PLN"),
                    "var(--gv-accent)",
                ),
                (
                    "Koszt 0,5%" if is_pl else "0.5% spread",
                    max(fee, converted * 0.015),
                    _fmt_money_short(fee, "PLN"),
                    "var(--gv-warn)",
                ),
            ],
            title_right=f"{_fmt_money_short(converted, 'PLN')} → {_fmt_money_short(fee, 'PLN')}",
            aria="FX conversion spread share of converted PLN",
        )

    if key in {"investment_gain", "fx_gain"}:
        inv = float(data.attribution.investment_gain_pln)
        fx_g = float(data.attribution.fx_gain_pln)
        return _visual_signed_pair(
            label_a="Zysk inwestycyjny" if is_pl else "Investment gain",
            val_a=inv,
            hl_a=(key == "investment_gain"),
            label_b="Wpływ kursów FX" if is_pl else "FX effect",
            val_b=fx_g,
            hl_b=(key == "fx_gain"),
            currency="PLN",
            footer=f"{'Razem' if is_pl else 'Total'}: {_fmt_money_short(inv + fx_g, 'PLN')}",
            aria="Investment gain versus FX attribution in PLN",
        )

    return ""


def build_pit_visual(key: str, summary: Any, *, is_pl: bool) -> str:
    """Return a clean inline SVG visual for Polish PIT-38 indicators."""
    rev = float(summary.section_c_revenue_pln)
    costs = float(summary.section_c_costs_pln)
    net = float(summary.section_c_net_pln)
    sec_tax = int(summary.section_c_tax_rounded_pln)
    div_19 = int(summary.dividends_polish_tax_19_rounded_pln)
    div_wht = int(summary.dividends_wht_credit_rounded_pln)
    div_due = int(summary.dividends_tax_due_rounded_pln)
    total = int(summary.total_tax_due_rounded_pln)

    if key in {"pit38_revenue", "pit38_costs", "pit38_income"}:
        if rev <= 0 and costs <= 0:
            return ""
        return _visual_two_bars(
            label_a="Przychód (Sekcja C)" if is_pl else "Section C revenue",
            val_a=rev,
            text_a=_fmt_money_short(rev, "PLN"),
            col_a="var(--gv-accent)" if key == "pit38_revenue" else "var(--gv-muted-bar)",
            label_b="Koszty FIFO + prowizje" if is_pl else "FIFO costs + fees",
            val_b=costs,
            text_b=_fmt_money_short(costs, "PLN"),
            col_b="var(--gv-warn)" if key == "pit38_costs" else "var(--gv-muted-bar)",
            footer=(
                f"{'Dochód / strata' if is_pl else 'Section C net'}: "
                f"{'+' if net > 0 else ''}{_fmt_money_short(net, 'PLN')}"
            ),
            aria="PIT-38 Section C revenue versus deductible costs",
        )

    if key == "pit38_wht_credit":
        if div_19 <= 0 and div_wht <= 0:
            return ""
        return _visual_stacked_split(
            segments=[
                (
                    "Odliczenie UPO (poz. 48)" if is_pl else "UPO credit (Poz. 48)",
                    div_wht,
                    f"{div_wht:,} PLN",
                    "var(--gv-pos)",
                ),
                (
                    "Dopłata w PL" if is_pl else "Polish top-up",
                    div_due,
                    f"{div_due:,} PLN",
                    "var(--gv-warn)",
                ),
            ],
            title_right=f"19% (Poz. 47) = {div_19:,} PLN",
            aria="Polish 19% dividend tax split into foreign WHT credit and top-up",
        )

    if key == "pit38_total_tax":
        if total <= 0:
            return ""
        return _visual_stacked_split(
            segments=[
                (
                    "Sekcja C (19%)" if is_pl else "Section C (19%)",
                    sec_tax,
                    f"{sec_tax:,} PLN",
                    "var(--gv-accent)",
                ),
                (
                    "Sekcja G (dywidendy)" if is_pl else "Section G (dividends)",
                    div_due,
                    f"{div_due:,} PLN",
                    "var(--gv-warn)",
                ),
            ],
            title_right=f"PIT-38 = {total:,} PLN",
            aria="Total Polish PIT-38 payable split into Section C and Section G",
        )

    return ""
