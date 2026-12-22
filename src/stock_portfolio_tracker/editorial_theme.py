"""Editorial Finance design system, components, and client interactions.

Warm Cream & Champagne Sand Light Mode (#F5EFE4 / #ECE3D2 / #FAF6EE / #1B1F24 / #A8844E)
and Warm Espresso Dark Mode (#171411 / #201C17 / #26211B / #F4EDE1 / #D4B27A).
Zero external CDN requests; 100% self-contained offline HTML/CSS/SVG/JS.
"""

from __future__ import annotations

import html as html_lib
import json
import math
from typing import Any

import pandas as pd

from stock_portfolio_tracker.i18n import normalize_language, tr

# Warm Cream, Deep Ink, Champagne Sand & Terracotta data palette
EDITORIAL_PALETTE: tuple[str, ...] = (
    "#1D2631",  # deep espresso-ink charcoal (signature contrast)
    "#C6A470",  # champagne sand / camel
    "#D4874C",  # warm terracotta amber
    "#7B6F5E",  # warm umber taupe
    "#3A6B5C",  # deep forest teal
    "#9A7D56",  # antique bronze
    "#526477",  # muted steel slate
    "#DEC8A4",  # pale cream sand
    "#B36A54",  # burnt clay
    "#6C7A5B",  # warm olive
)

_TX_TYPE_LABELS: dict[str, tuple[str, str, str]] = {
    # type -> (EN label, PL label, category)
    "buy": ("Buy", "Kupno", "buy"),
    "sell": ("Sell", "Sprzedaż", "sell"),
    "transfer_in": ("Deposit", "Wpłata", "deposit"),
    "transfer_out": ("Withdrawal", "Wypłata", "withdrawal"),
    "dividend": ("Dividend", "Dywidenda", "dividend"),
    "withholding_tax": ("WHT Tax", "Podatek WHT", "other"),
    "interest": ("Interest", "Odsetki", "dividend"),
    "interest_tax": ("Interest Tax", "Pod. od odsetek", "other"),
    "close_trade": ("Close Trade", "Zamknięcie", "sell"),
    "other": ("Other", "Inne", "other"),
}


def _fmt_num(value: float | None, decimals: int = 2) -> str:
    if value is None or pd.isna(value) or not math.isfinite(float(value)):
        return "—"
    return f"{float(value):,.{decimals}f}"


def _fmt_pct(value: float | None, decimals: int = 2, sign: bool = True) -> str:
    if value is None or pd.isna(value) or not math.isfinite(float(value)):
        return "—"
    pat = f"{{:+.{decimals}f}}%" if sign else f"{{:.{decimals}f}}%"
    return pat.format(float(value) * 100.0)


def _fmt_shares(value: float | None) -> str:
    if value is None or pd.isna(value) or not math.isfinite(float(value)):
        return "—"
    val = float(value)
    if abs(val - round(val)) < 1e-6:
        return f"{int(round(val)):,}"
    return f"{val:,.4f}".rstrip("0").rstrip(".")


def _collect_all_transactions(data: Any) -> list[dict[str, Any]]:
    """Flatten real broker transactions from ``data.accounts`` sorted newest-first."""
    rows: list[dict[str, Any]] = []
    for acc in getattr(data, "accounts", []) or []:
        acc_id = str(getattr(acc, "account_id", "") or "")
        acc_ccy = str(getattr(acc, "currency", "") or "").upper()
        for tx in getattr(acc, "transactions", []) or []:
            ts = getattr(tx, "timestamp", None)
            date_str = ts.strftime("%Y-%m-%d") if ts is not None else ""
            ts_iso = ts.strftime("%Y-%m-%d %H:%M") if ts is not None else ""
            raw_kind = str(getattr(tx, "type", "other") or "other")
            en_lbl, pl_lbl, cat = _TX_TYPE_LABELS.get(raw_kind, ("Other", "Inne", "other"))
            amt = float(getattr(tx, "amount", 0) or 0)
            sh = getattr(tx, "shares", None)
            pr = getattr(tx, "price", None)
            rows.append(
                {
                    "id": str(getattr(tx, "id", "") or ""),
                    "date": date_str,
                    "timestamp": ts_iso,
                    "sort_key": ts.isoformat() if ts is not None else "",
                    "account_id": acc_id,
                    "currency": str(getattr(tx, "currency", acc_ccy) or acc_ccy).upper(),
                    "symbol": str(getattr(tx, "symbol", "") or ""),
                    "type": raw_kind,
                    "category": cat,
                    "label_en": en_lbl,
                    "label_pl": pl_lbl,
                    "shares": float(sh) if sh is not None else None,
                    "price": float(pr) if pr is not None else None,
                    "amount": amt,
                    "comment": str(getattr(tx, "comment", "") or ""),
                }
            )
    rows.sort(key=lambda r: r["sort_key"], reverse=True)
    return rows


def _activity_icon_svg(category: str) -> str:
    """Minimal monochrome SVG glyph inside circular champagne-sand activity badges."""
    if category == "buy":
        return (
            "<svg width='14' height='14' viewBox='0 0 24 24' fill='none' stroke='currentColor' "
            "stroke-width='2.1' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>"
            "<line x1='7' y1='17' x2='17' y2='7'/><polyline points='7 7 17 7 17 17'/></svg>"
        )
    if category == "sell":
        return (
            "<svg width='14' height='14' viewBox='0 0 24 24' fill='none' stroke='currentColor' "
            "stroke-width='2.1' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>"
            "<line x1='7' y1='7' x2='17' y2='17'/><polyline points='17 7 17 17 7 17'/></svg>"
        )
    if category == "deposit":
        return (
            "<svg width='14' height='14' viewBox='0 0 24 24' fill='none' stroke='currentColor' "
            "stroke-width='2.1' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>"
            "<line x1='12' y1='5' x2='12' y2='19'/><polyline points='19 12 12 19 5 12'/></svg>"
        )
    if category == "withdrawal":
        return (
            "<svg width='14' height='14' viewBox='0 0 24 24' fill='none' stroke='currentColor' "
            "stroke-width='2.1' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>"
            "<line x1='12' y1='19' x2='12' y2='5'/><polyline points='5 12 12 5 19 12'/></svg>"
        )
    if category == "dividend":
        return (
            "<svg width='14' height='14' viewBox='0 0 24 24' fill='none' stroke='currentColor' "
            "stroke-width='2.1' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>"
            "<line x1='19' y1='5' x2='5' y2='19'/><circle cx='6.5' cy='6.5' r='2.5'/>"
            "<circle cx='17.5' cy='17.5' r='2.5'/></svg>"
        )
    return (
        "<svg width='14' height='14' viewBox='0 0 24 24' fill='none' stroke='currentColor' "
        "stroke-width='2.1' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>"
        "<circle cx='12' cy='12' r='4'/></svg>"
    )


def build_nav_sparkline_svg(data: Any) -> str:
    """Render a crisp embedded SVG sparkline from the real portfolio NAV history."""
    nav = getattr(data, "nav", None)
    curr = str(getattr(data, "currency", "pln") or "pln").lower()
    nav_col = f"nav_{curr}"
    dep_col = f"deposits_{curr}"
    if nav is None or nav.empty or nav_col not in nav.columns:
        return ""
    series = nav[nav_col]
    if dep_col in nav.columns:
        gross_col = f"gross_deposits_{curr}"
        active_mask = (nav[gross_col] if gross_col in nav.columns else nav[dep_col]) > 0
        if active_mask.any():
            series = series.loc[nav.index[active_mask][0] :]
    vals = [float(v) for v in series.dropna().tolist() if math.isfinite(float(v))]
    if len(vals) < 2:
        return ""
    # Downsample smoothly to <= 36 points while preserving exact endpoints
    if len(vals) > 36:
        step = (len(vals) - 1) / 35.0
        vals = [vals[round(i * step)] for i in range(36)]
    vmin, vmax = min(vals), max(vals)
    span = max(vmax - vmin, 1e-6)
    w, h = 240.0, 56.0
    pad_x, pad_top, pad_bot = 3.0, 6.0, 6.0
    usable_w = w - 2 * pad_x
    usable_h = h - pad_top - pad_bot
    pts: list[tuple[float, float]] = []
    n = len(vals)
    for i, v in enumerate(vals):
        x = pad_x + (i / (n - 1)) * usable_w
        y = pad_top + (1.0 - (v - vmin) / span) * usable_h
        pts.append((x, y))
    # Smooth quadratic spline through midpoints for refined editorial look
    line_parts = [f"M {pts[0][0]:.1f},{pts[0][1]:.1f}"]
    for i in range(1, len(pts) - 1):
        mx = (pts[i][0] + pts[i + 1][0]) * 0.5
        my = (pts[i][1] + pts[i + 1][1]) * 0.5
        line_parts.append(f"Q {pts[i][0]:.1f},{pts[i][1]:.1f} {mx:.1f},{my:.1f}")
    line_parts.append(f"L {pts[-1][0]:.1f},{pts[-1][1]:.1f}")
    line_d = " ".join(line_parts)
    area_d = f"{line_d} L {pts[-1][0]:.1f},{h:.1f} L {pts[0][0]:.1f},{h:.1f} Z"
    lx, ly = pts[-1]
    return (
        "<div class='ed-hero-spark' aria-hidden='true'>"
        "<svg viewBox='0 0 240 56' preserveAspectRatio='none'>"
        "<defs>"
        "<linearGradient id='edHeroSparkFill' x1='0' y1='0' x2='0' y2='1'>"
        "<stop offset='0%' stop-color='currentColor' stop-opacity='0.20'/>"
        "<stop offset='100%' stop-color='currentColor' stop-opacity='0.00'/>"
        "</linearGradient>"
        "</defs>"
        f"<path d='{area_d}' fill='url(#edHeroSparkFill)'/>"
        f"<path d='{line_d}' fill='none' stroke='currentColor' stroke-width='2.3' "
        "stroke-linecap='round' stroke-linejoin='round'/>"
        f"<circle cx='{lx:.1f}' cy='{ly:.1f}' r='3.1' fill='currentColor'/>"
        "</svg>"
        "</div>"
    )


def _svg_donut(
    items: list[tuple[str, float, float, str]], *, center_top: str, center_sub: str
) -> str:
    """Render a bold Editorial Warm-Sand & Deep-Ink SVG donut ring (zero external libs)."""
    clean = [(n, max(0.0, float(a)), max(0.0, float(p)), c) for n, a, p, c in items if a > 0]
    total = sum(a for _, a, _, _ in clean)
    r = 55.0
    cx, cy = 78.0, 78.0
    circ = 2.0 * math.pi * r
    if total <= 0:
        return (
            "<svg class='ed-donut-svg' viewBox='0 0 156 156' role='img' aria-label='Allocation'>"
            f"<circle cx='{cx}' cy='{cy}' r='{r}' fill='none' stroke='var(--ed-border)' stroke-width='22'/>"
            f"<text x='{cx}' y='{cy + 4}' text-anchor='middle' class='ed-donut-sub'>—</text>"
            "</svg>"
        )
    # Cap visible slices to top 7 + Other so donut stays serene & uncluttered
    if len(clean) > 7:
        top = clean[:6]
        rest_a = sum(x[1] for x in clean[6:])
        rest_p = sum(x[2] for x in clean[6:])
        top.append(("Other", rest_a, rest_p, "#B5A894"))
        clean = top

    arcs = []
    offset = 0.0
    gap = 2.2 if len(clean) > 1 else 0.0
    for name, amt, pct, color in clean:
        seg = max(0.0, (amt / total) * circ - gap)
        arcs.append(
            f"<circle cx='{cx}' cy='{cy}' r='{r}' fill='none' stroke='{html_lib.escape(color)}' "
            f"stroke-width='22' stroke-dasharray='{seg:.2f} {circ:.2f}' "
            f"stroke-dashoffset='{-offset:.2f}' transform='rotate(-90 {cx} {cy})'>"
            f"<title>{html_lib.escape(name)}: {pct:.1f}%</title></circle>"
        )
        offset += (amt / total) * circ

    return (
        "<svg class='ed-donut-svg' viewBox='0 0 156 156' role='img' aria-label='Portfolio allocation'>"
        f"<circle cx='{cx}' cy='{cy}' r='{r}' fill='none' stroke='var(--ed-bg-sec)' stroke-width='22'/>"
        + "".join(arcs)
        + f"<text x='{cx}' y='{cy - 2}' text-anchor='middle' class='ed-donut-top'>{html_lib.escape(center_top)}</text>"
        + f"<text x='{cx}' y='{cy + 14}' text-anchor='middle' class='ed-donut-sub'>{html_lib.escape(center_sub)}</text>"
        + "</svg>"
    )


def build_overview_summary_strip_html(
    data: Any,
    *,
    open_positions_count: int,
    deposits_count: int,
    benchmarks_count: int,
    lang: str = "en",
) -> str:
    """Compact Editorial Finance summary strip below the hero valuation card."""
    lang = normalize_language(lang)
    t = lambda k: html_lib.escape(tr(lang, k))  # noqa: E731
    curr = data.currency.upper()
    nav_col = f"nav_{data.currency.lower()}"
    daily_chg_val: float | None = None
    daily_chg_pct: float | None = None
    if (
        data.nav is not None
        and not data.nav.empty
        and nav_col in data.nav.columns
        and len(data.nav) >= 2
    ):
        last_v = float(data.nav[nav_col].iloc[-1])
        prev_v = float(data.nav[nav_col].iloc[-2])
        if math.isfinite(last_v) and math.isfinite(prev_v) and prev_v > 0:
            daily_chg_val = last_v - prev_v
            if data.twr_returns is not None and not data.twr_returns.empty:
                daily_chg_pct = float(data.twr_returns.iloc[-1])
            else:
                daily_chg_pct = (last_v - prev_v) / prev_v

    daily_html = ""
    if daily_chg_val is not None and daily_chg_pct is not None:
        tone = "pos" if daily_chg_pct >= 0 else "neg"
        sign_prefix = "+" if daily_chg_val > 0 else ""
        daily_html = (
            f"<div class='ed-mini-metric'>"
            f"<span class='ed-mini-label'>{t('ed_daily_chg')}</span>"
            f"<span class='ed-mini-value is-{tone}'>{sign_prefix}{_fmt_num(daily_chg_val)} {curr} "
            f"<small>({_fmt_pct(daily_chg_pct)})</small></span>"
            f"</div>"
        )

    return (
        "<div class='ed-summary-strip'>" + daily_html + f"<div class='ed-mini-metric'>"
        f"<span class='ed-mini-label'>{t('ed_summary_positions')}</span>"
        f"<span class='ed-mini-value'>{open_positions_count}</span>"
        f"</div>"
        f"<div class='ed-mini-metric'>"
        f"<span class='ed-mini-label'>{t('ed_summary_deposits')}</span>"
        f"<span class='ed-mini-value'>{deposits_count}</span>"
        f"</div>"
        f"<div class='ed-mini-metric'>"
        f"<span class='ed-mini-label'>{t('ed_summary_benchmarks')}</span>"
        f"<span class='ed-mini-value'>{benchmarks_count}</span>"
        f"</div>"
        "</div>"
    )


def build_overview_alloc_and_activity_html(
    data: Any,
    holdings_struct: dict[str, Any],
    *,
    lang: str = "en",
) -> str:
    """Overview 2-column Editorial section: Allocation Donut (tabs) + Recent Activity ledger."""
    lang = normalize_language(lang)
    is_pl = lang == "pl"
    t = lambda k: html_lib.escape(tr(lang, k))  # noqa: E731
    curr = str(holdings_struct.get("currency") or data.currency.upper())

    holdings = list(holdings_struct.get("holdings") or [])
    sectors = list(holdings_struct.get("sectors") or [])
    regions = list(holdings_struct.get("regions") or [])

    # Currency exposure computed strictly from real open positions + cash
    ccy_buckets: dict[str, float] = {}
    pos_df = data.positions
    mv_col = f"market_value_{curr.lower()}"
    if pos_df is not None and not pos_df.empty and mv_col in pos_df.columns:
        for _, row in pos_df.iterrows():
            c_code = str(row.get("currency") or curr).upper()
            ccy_buckets[c_code] = ccy_buckets.get(c_code, 0.0) + max(
                0.0, float(row.get(mv_col) or 0.0)
            )
    total_ccy = sum(ccy_buckets.values()) or 1.0
    currencies = [
        {"name": k, "amount": v, "pct_equities": v / total_ccy * 100.0}
        for k, v in sorted(ccy_buckets.items(), key=lambda kv: kv[1], reverse=True)
    ]

    def _build_pane(pane_id: str, raw_items: list[dict[str, Any]], active: bool) -> str:
        mapped: list[tuple[str, float, float, str]] = []
        for idx, it in enumerate(raw_items):
            name = str(it.get("symbol") or it.get("name") or "—")
            amt = float(
                it.get("market_value") if "market_value" in it else (it.get("amount") or 0.0)
            )
            pct = float(
                it.get("weight_of_equities_pct")
                if "weight_of_equities_pct" in it
                else (it.get("pct_equities") or 0.0)
            )
            col = EDITORIAL_PALETTE[idx % len(EDITORIAL_PALETTE)]
            mapped.append((name, amt, pct, col))
        top_lbl = f"{len(mapped)}"
        sub_lbl = (
            ("pozycji" if is_pl else "assets")
            if pane_id == "asset"
            else ("sektorów" if is_pl else "sectors")
            if pane_id == "sector"
            else ("regionów" if is_pl else "regions")
            if pane_id == "region"
            else ("walut" if is_pl else "currencies")
        )
        donut = _svg_donut(mapped, center_top=top_lbl, center_sub=sub_lbl)
        comp_segs = "".join(
            f"<span class='ed-comp-seg' style='width:{max(1.2, pct):.2f}%;background:{col};' "
            f"title='{html_lib.escape(name)}: {pct:.1f}%'></span>"
            for name, _amt, pct, col in mapped[:8]
            if pct > 0
        )
        comp_bar = (
            f"<div class='ed-comp-bar' aria-hidden='true'>{comp_segs}</div>" if comp_segs else ""
        )
        if not mapped:
            rows_html = f"<p class='muted'>{t('hold_no_alloc')}</p>"
        else:
            rows_html = comp_bar + "".join(
                "<div class='ed-alloc-row'>"
                f"<span class='ed-alloc-dot' style='background:{col};'></span>"
                f"<span class='ed-alloc-name'>{html_lib.escape(name)}</span>"
                f"<span class='ed-alloc-amt'>{_fmt_num(amt, 0)} {curr}</span>"
                f"<span class='ed-alloc-pct'>{pct:.1f}%</span>"
                "</div>"
                for name, amt, pct, col in mapped[:8]
            )
        hidden_attr = "" if active else " hidden"
        return (
            f"<div class='ed-alloc-pane' data-ed-alloc-pane='{pane_id}'{hidden_attr}>"
            f"<div class='ed-alloc-donut-col'>{donut}</div>"
            f"<div class='ed-alloc-list-col'>{rows_html}</div>"
            "</div>"
        )

    alloc_card = (
        "<div class='panel-block ed-alloc-card'>"
        "<div class='ed-card-head'>"
        f"<h3>{t('ed_alloc_title')}</h3>"
        "<div class='ed-seg-tabs' role='tablist'>"
        f"<button type='button' class='ed-seg-tab active' data-ed-alloc-tab='asset'>{t('ed_alloc_tab_asset')}</button>"
        f"<button type='button' class='ed-seg-tab' data-ed-alloc-tab='sector'>{t('ed_alloc_tab_sector')}</button>"
        f"<button type='button' class='ed-seg-tab' data-ed-alloc-tab='region'>{t('ed_alloc_tab_region')}</button>"
        f"<button type='button' class='ed-seg-tab' data-ed-alloc-tab='currency'>{t('ed_alloc_tab_currency')}</button>"
        "</div>"
        "</div>"
        + _build_pane("asset", holdings, True)
        + _build_pane("sector", sectors, False)
        + _build_pane("region", regions, False)
        + _build_pane("currency", currencies, False)
        + "</div>"
    )

    txs = _collect_all_transactions(data)[:8]
    if not txs:
        recent_body = f"<p class='muted'>{t('ed_no_tx')}</p>"
    else:
        tr_rows = []
        for r in txs:
            lbl = r["label_pl"] if is_pl else r["label_en"]
            sym = html_lib.escape(r["symbol"] or r["account_id"] or "—")
            cat = str(r["category"] or "other")
            icon_svg = _activity_icon_svg(cat)
            qty_txt = _fmt_shares(r["shares"]) if r["shares"] is not None else "—"
            amt_val = float(r["amount"])
            amt_cls = "val-pos" if amt_val > 0 else ("val-neg" if amt_val < 0 else "")
            sign = "+" if amt_val > 0 else ""
            tr_rows.append(
                "<tr>"
                f"<td><div class='ed-act-cell'>"
                f"<span class='ed-act-icon is-{html_lib.escape(cat)}'>{icon_svg}</span>"
                f"<div class='ed-act-text'><strong class='ed-act-sym'>{sym}</strong>"
                f"<span class='ed-act-date'>{html_lib.escape(r['date'])}</span></div>"
                f"</div></td>"
                f"<td><span class='ed-type-pill is-{html_lib.escape(cat)}'>{html_lib.escape(lbl)}</span></td>"
                f"<td class='ed-td-num'>{qty_txt}</td>"
                f"<td class='ed-td-num ed-td-strong {amt_cls}'>{sign}{_fmt_num(amt_val)} {html_lib.escape(r['currency'])}</td>"
                "</tr>"
            )
        recent_body = (
            "<div class='table-wrap ed-table-wrap ed-recent-wrap' data-no-collapse='1'>"
            "<table class='data ed-ledger-table ed-recent-table'>"
            f"<thead><tr><th>{t('ed_col_asset')}</th>"
            f"<th>{t('ed_col_type')}</th><th class='ed-th-num'>{t('ed_col_qty')}</th>"
            f"<th class='ed-th-num'>{t('ed_col_amount')}</th></tr></thead>"
            f"<tbody>{''.join(tr_rows)}</tbody></table></div>"
        )

    recent_card = (
        "<div class='panel-block ed-recent-card'>"
        "<div class='ed-card-head'>"
        f"<h3>{t('ed_recent_title')}</h3>"
        f"<button type='button' class='ed-link-btn' data-jump-section='transactions'>{t('ed_view_all_tx')}</button>"
        "</div>"
        f"{recent_body}"
        "</div>"
    )

    return f"<div class='ed-two-col'>{alloc_card}{recent_card}</div>"


def build_positions_ledger_html(data: Any, *, lang: str = "en") -> str:
    """Sortable, searchable Editorial Finance Positions Ledger built from real ``data.positions``."""
    lang = normalize_language(lang)
    t = lambda k: html_lib.escape(tr(lang, k))  # noqa: E731
    curr = data.currency.upper()
    mv_col = f"market_value_{curr.lower()}"
    df = data.positions

    if df is None or df.empty:
        return (
            "<div class='panel-block' id='holdings-positions-panel'>"
            f"<div class='ed-card-head'><h2>{t('ed_pos_ledger')}</h2></div>"
            f"<p class='muted'>{t('hold_no_open')}</p>"
            "</div>"
        )

    # Aggregate same symbol across accounts if present, preserving exact values
    total_mv = float(df[mv_col].sum()) if mv_col in df.columns else 0.0
    rows_html: list[str] = []
    sorted_df = df.sort_values(by=mv_col, ascending=False) if mv_col in df.columns else df
    for _, row in sorted_df.iterrows():
        sym = str(row.get("symbol") or "")
        acc = str(row.get("account_id") or "")
        ccy = str(row.get("currency") or curr).upper()
        shares = float(row.get("shares") or 0.0)
        avg_cost = float(row.get("avg_cost") or 0.0)
        mkt_price = float(row.get("market_price") or 0.0)
        cost_basis = float(row.get("cost_basis") or 0.0)
        mkt_val_local = float(row.get("market_value") or 0.0)
        mkt_val_rep = float(row.get(mv_col) if mv_col in row else mkt_val_local)
        unr_pnl = float(row.get("unrealized_pnl") or (mkt_val_local - cost_basis))
        ret_pct = (unr_pnl / cost_basis) if cost_basis > 0 else 0.0
        weight = (mkt_val_rep / total_mv) if total_mv > 0 else float(row.get("weight") or 0.0)
        sector = str(row.get("sector") or "")
        tone_cls = "val-pos" if unr_pnl > 0 else ("val-neg" if unr_pnl < 0 else "")
        sign = "+" if unr_pnl > 0 else ""
        sub_parts = [p for p in (sector, acc) if p]
        sec_sub = (
            f"<span class='ed-sym-sub'>{html_lib.escape(' · '.join(sub_parts))}</span>"
            if sub_parts
            else ""
        )
        rows_html.append(
            f"<tr data-pos-sym='{html_lib.escape(sym.lower())}' "
            f"data-pos-tone='{'gain' if unr_pnl >= 0 else 'loss'}' "
            f"data-sort-sym='{html_lib.escape(sym)}' "
            f"data-sort-shares='{shares:.6f}' "
            f"data-sort-avg='{avg_cost:.6f}' "
            f"data-sort-price='{mkt_price:.6f}' "
            f"data-sort-mv='{mkt_val_rep:.6f}' "
            f"data-sort-pnl='{unr_pnl:.6f}' "
            f"data-sort-ret='{ret_pct:.6f}' "
            f"data-sort-weight='{weight:.6f}'>"
            f"<td><div class='ed-sym-cell'><strong class='ed-sym-code'>{html_lib.escape(sym)}</strong>{sec_sub}</div></td>"
            f"<td class='ed-td-num'>{_fmt_shares(shares)}</td>"
            f"<td class='ed-td-num'>{_fmt_num(avg_cost)} {html_lib.escape(ccy)}</td>"
            f"<td class='ed-td-num'>{_fmt_num(mkt_price)} {html_lib.escape(ccy)}</td>"
            f"<td class='ed-td-num ed-td-strong'>{_fmt_num(mkt_val_rep)} {curr}</td>"
            f"<td class='ed-td-num {tone_cls}'>{sign}{_fmt_num(unr_pnl)} {html_lib.escape(ccy)}</td>"
            f"<td class='ed-td-num {tone_cls}'>{_fmt_pct(ret_pct)}</td>"
            f"<td class='ed-td-num'>{weight * 100:.1f}%</td>"
            f"<td class='ed-td-act'><button type='button' class='ed-row-action' data-open-analysis='{html_lib.escape(sym)}'>{t('ed_analyze_btn')}</button></td>"
            "</tr>"
        )

    return (
        "<div class='panel-block' id='holdings-positions-panel'>"
        "<div class='ed-card-head'>"
        f"<h2>{t('ed_pos_ledger')}</h2>"
        "<div class='ed-toolbar-inline'>"
        f"<input type='search' id='ed-pos-search' class='search-input ed-search-compact' placeholder='{t('search_ticker')}'>"
        "<div class='filter-group' id='ed-pos-filter-group'>"
        f"<button type='button' class='filter-btn active' data-pos-filter='all'>{t('filter_all')}</button>"
        f"<button type='button' class='filter-btn' data-pos-filter='gain'>{t('filter_gain')}</button>"
        f"<button type='button' class='filter-btn' data-pos-filter='loss'>{t('filter_loss')}</button>"
        "</div>"
        "</div>"
        "</div>"
        "<div class='table-wrap ed-table-wrap' data-no-collapse='1'>"
        "<table class='data ed-ledger-table ed-sortable' id='ed-positions-table'>"
        "<thead><tr>"
        f"<th class='ed-th-sort' data-sort-key='sym'>{t('ed_col_asset')}</th>"
        f"<th class='ed-th-num ed-th-sort' data-sort-key='shares'>{t('ed_col_qty')}</th>"
        f"<th class='ed-th-num ed-th-sort' data-sort-key='avg'>{t('ed_col_avg_cost')}</th>"
        f"<th class='ed-th-num ed-th-sort' data-sort-key='price'>{t('ed_col_cur_price')}</th>"
        f"<th class='ed-th-num ed-th-sort is-desc' data-sort-key='mv'>{t('ed_col_mkt_val')} ({curr})</th>"
        f"<th class='ed-th-num ed-th-sort' data-sort-key='pnl'>{t('ed_col_unr_pnl')}</th>"
        f"<th class='ed-th-num ed-th-sort' data-sort-key='ret'>{t('ed_col_ret')}</th>"
        f"<th class='ed-th-num ed-th-sort' data-sort-key='weight'>{t('ed_col_weight')}</th>"
        "<th></th>"
        "</tr></thead>"
        f"<tbody>{''.join(rows_html)}</tbody>"
        "</table></div>"
        "</div>"
    )


def build_transactions_section_html(data: Any, *, lang: str = "en") -> str:
    """Dedicated Editorial Financial Ledger section ``#transactions`` using real broker data."""
    lang = normalize_language(lang)
    is_pl = lang == "pl"
    t = lambda k: html_lib.escape(tr(lang, k))  # noqa: E731
    txs = _collect_all_transactions(data)
    accounts = sorted({r["account_id"] for r in txs if r["account_id"]})
    acc_opts = "".join(
        f"<option value='{html_lib.escape(a)}'>{html_lib.escape(a)}</option>" for a in accounts
    )

    if not txs:
        table_html = f"<p class='muted'>{t('ed_no_tx')}</p>"
    else:
        body_rows: list[str] = []
        for r in txs:
            lbl = r["label_pl"] if is_pl else r["label_en"]
            amt_val = float(r["amount"])
            amt_cls = "val-pos" if amt_val > 0 else ("val-neg" if amt_val < 0 else "")
            sign = "+" if amt_val > 0 else ""
            qty_txt = _fmt_shares(r["shares"]) if r["shares"] is not None else "—"
            price_txt = _fmt_num(r["price"]) if r["price"] is not None else "—"
            search_blob = (
                f"{r['date']} {r['symbol']} {lbl} {r['account_id']} {r['comment']}".lower()
            )
            body_rows.append(
                f"<tr data-tx-cat='{html_lib.escape(r['category'])}' "
                f"data-tx-acc='{html_lib.escape(r['account_id'])}' "
                f"data-tx-search='{html_lib.escape(search_blob)}'>"
                f"<td class='ed-td-muted'>{html_lib.escape(r['date'])}</td>"
                f"<td class='ed-td-muted'>{html_lib.escape(r['account_id'])}</td>"
                f"<td class='ed-td-strong'>{html_lib.escape(r['symbol'] or '—')}</td>"
                f"<td><span class='ed-type-pill is-{html_lib.escape(r['category'])}'>{html_lib.escape(lbl)}</span></td>"
                f"<td class='ed-td-num'>{qty_txt}</td>"
                f"<td class='ed-td-num'>{price_txt}</td>"
                f"<td class='ed-td-num ed-td-strong {amt_cls}'>{sign}{_fmt_num(amt_val)} {html_lib.escape(r['currency'])}</td>"
                "</tr>"
            )
        table_html = (
            "<div class='table-wrap ed-table-wrap' id='ed-tx-table-wrap' data-default-rows='25'>"
            "<table class='data ed-ledger-table' id='ed-transactions-table'>"
            "<thead><tr>"
            f"<th>{t('ed_col_date')}</th><th>{t('ed_col_account')}</th><th>{t('ed_col_asset')}</th>"
            f"<th>{t('ed_col_type')}</th><th class='ed-th-num'>{t('ed_col_qty')}</th>"
            f"<th class='ed-th-num'>{t('ed_col_price')}</th><th class='ed-th-num'>{t('ed_col_amount')}</th>"
            "</tr></thead>"
            f"<tbody>{''.join(body_rows)}</tbody></table></div>"
        )

    return (
        "<section id='transactions' class='tab-panel' role='tabpanel'>"
        "<div class='panel-block' id='transactions-ledger-panel'>"
        "<div class='ed-card-head'>"
        f"<h2>{t('ed_tx_title')} <span class='ed-count-pill' id='ed-tx-count'>{len(txs)}</span></h2>"
        f"<button type='button' class='filter-btn' id='export-tx-csv'>{t('export_csv')}</button>"
        "</div>"
        "<div class='interactive-toolbar ed-tx-toolbar'>"
        f"<input type='search' id='ed-tx-search' class='search-input' placeholder='{t('ed_tx_search')}'>"
        "<div class='filter-group' id='ed-tx-type-group'>"
        f"<button type='button' class='filter-btn active' data-tx-filter='all'>{t('ed_tx_all_types')}</button>"
        f"<button type='button' class='filter-btn' data-tx-filter='buy'>{t('ed_tx_buys')}</button>"
        f"<button type='button' class='filter-btn' data-tx-filter='sell'>{t('ed_tx_sells')}</button>"
        f"<button type='button' class='filter-btn' data-tx-filter='deposit'>{t('ed_tx_deposits')}</button>"
        f"<button type='button' class='filter-btn' data-tx-filter='withdrawal'>{t('ed_tx_withdrawals')}</button>"
        f"<button type='button' class='filter-btn' data-tx-filter='dividend'>{t('ed_tx_dividends')}</button>"
        "</div>"
        + (
            "<select id='ed-tx-acc-select' class='preset-select ed-select-compact'>"
            f"<option value='all'>{t('dep_all')}</option>{acc_opts}</select>"
            if len(accounts) > 1
            else ""
        )
        + "</div>"
        f"{table_html}"
        "</div>"
        "</section>"
    )


def build_section_meta_json(lang: str = "en") -> str:
    """Serialized titles & subtitles for the dynamic Editorial topbar header."""
    lang = normalize_language(lang)
    meta = {
        "overview": {"title": tr(lang, "h_overview"), "sub": tr(lang, "ed_sub_overview")},
        "holdings": {"title": tr(lang, "mod_holdings"), "sub": tr(lang, "ed_sub_holdings")},
        "transactions": {
            "title": tr(lang, "mod_transactions"),
            "sub": tr(lang, "ed_sub_transactions"),
        },
        "deposits": {"title": tr(lang, "mod_deposits"), "sub": tr(lang, "ed_sub_deposits")},
        "benchmarks": {"title": tr(lang, "mod_benchmarks"), "sub": tr(lang, "ed_sub_benchmarks")},
        "analysis": {"title": tr(lang, "mod_analysis"), "sub": tr(lang, "ed_sub_analysis")},
        "pit38": {"title": tr(lang, "h_pit38"), "sub": tr(lang, "ed_sub_pit38")},
        "ai": {"title": tr(lang, "mod_ai"), "sub": tr(lang, "ed_sub_ai")},
    }
    return json.dumps(meta, ensure_ascii=False).replace("<", "\\u003c")


# ---------------------------------------------------------------------------
# EDITORIAL FINANCE — Complete Design System Stylesheet (Light & Dark Paper)
# ---------------------------------------------------------------------------

EDITORIAL_CSS = """
/* ==========================================================================
   EDITORIAL FINANCE DESIGN SYSTEM — Warm Cream, Champagne Sand & Espresso Ink
   ========================================================================== */
:root {
  --ed-bg: #F5EFE4;
  --ed-bg-sec: #ECE3D2;
  --ed-card: #FAF6EE;
  --ed-card-tint: #EFE4D0;
  --ed-hero-grad: linear-gradient(135deg, #E3CCA7 0%, #CEA97A 100%);
  --ed-hero-ink: #191D23;
  --ed-hero-sub: rgba(25, 29, 35, 0.72);
  --ed-text: #1B1F24;
  --ed-text-sec: #6B6153;
  --ed-text-muted: #968A79;
  --ed-border: #E2D8C6;
  --ed-border-strong: #D0C2A8;
  --ed-accent: #A6824B;
  --ed-accent-soft: #D6BE96;
  --ed-accent-tint: rgba(166, 130, 75, 0.15);
  --ed-sb-active-bg: #DEC9A7;
  --ed-sb-active-rail: #96723D;
  --ed-ink-navy: #1D2631;
  --ed-terracotta: #D4874C;
  --ed-pos: #2F7D57;
  --ed-pos-tint: rgba(47, 125, 87, 0.11);
  --ed-neg: #C25648;
  --ed-neg-tint: rgba(194, 86, 72, 0.11);
  --ed-info: #526477;
  --ed-gold: #B99150;
  --ed-gold-tint: rgba(185, 145, 80, 0.16);
  --ed-shadow: 0 2px 6px rgba(74, 56, 30, 0.05), 0 10px 24px -14px rgba(74, 56, 30, 0.14);
  --ed-shadow-hover: 0 8px 22px -10px rgba(74, 56, 30, 0.18);
  --ed-radius: 14px;
  --ed-radius-sm: 9px;
  --ed-font-sans: 'Inter', 'Segoe UI Variable', 'Segoe UI', -apple-system, BlinkMacSystemFont, sans-serif;
  --ed-font-serif: 'Newsreader', 'Lora', 'DM Serif Display', 'Georgia', 'Cambria', serif;
  --ed-sidebar-w: 244px;
  --ed-sidebar-mini-w: 68px;

  /* Map legacy CSS custom properties directly onto Warm Editorial tokens */
  --bg: var(--ed-bg);
  --bg-elevated: var(--ed-bg-sec);
  --card: var(--ed-card);
  --surface: var(--ed-card);
  --surface-subtle: var(--ed-bg-sec);
  --text: var(--ed-text);
  --text-strong: var(--ed-text);
  --muted: var(--ed-text-sec);
  --subtle: var(--ed-text-muted);
  --border: var(--ed-border);
  --border-strong: var(--ed-border-strong);
  --accent: var(--ed-accent);
  --accent-strong: #8B6A37;
  --accent-soft: var(--ed-accent-tint);
  --pos: var(--ed-pos);
  --pos-soft: var(--ed-pos-tint);
  --neg: var(--ed-neg);
  --neg-soft: var(--ed-neg-tint);
  --warn: var(--ed-gold);
  --font-sans: var(--ed-font-sans);
  --font-display: var(--ed-font-serif);
  --shadow-sm: var(--ed-shadow);
  --shadow-md: var(--ed-shadow-hover);
  --radius-card: var(--ed-radius);
  --radius-sm: var(--ed-radius-sm);
}

html[data-theme="dark"] {
  --ed-bg: #171411;
  --ed-bg-sec: #201C17;
  --ed-card: #26211B;
  --ed-card-tint: #2E271F;
  --ed-hero-grad: linear-gradient(135deg, #3D3223 0%, #2C2419 100%);
  --ed-hero-ink: #F4EDE1;
  --ed-hero-sub: rgba(244, 237, 225, 0.72);
  --ed-text: #F4EDE1;
  --ed-text-sec: #B3A795;
  --ed-text-muted: #827665;
  --ed-border: #3B342A;
  --ed-border-strong: #514638;
  --ed-accent: #D4B27A;
  --ed-accent-soft: #A88652;
  --ed-accent-tint: rgba(212, 178, 122, 0.16);
  --ed-sb-active-bg: rgba(212, 178, 122, 0.18);
  --ed-sb-active-rail: #D4B27A;
  --ed-ink-navy: #E5CFA8;
  --ed-terracotta: #E0965C;
  --ed-pos: #6EC494;
  --ed-pos-tint: rgba(110, 196, 148, 0.15);
  --ed-neg: #E07B6D;
  --ed-neg-tint: rgba(224, 123, 109, 0.15);
  --ed-info: #8FA5BC;
  --ed-gold: #DFC086;
  --ed-gold-tint: rgba(223, 192, 134, 0.16);
  --ed-shadow: 0 2px 6px rgba(0, 0, 0, 0.28), 0 12px 28px -14px rgba(0, 0, 0, 0.54);
  --ed-shadow-hover: 0 10px 26px -10px rgba(0, 0, 0, 0.62);

  --bg: var(--ed-bg);
  --bg-elevated: var(--ed-bg-sec);
  --card: var(--ed-card);
  --surface: var(--ed-card);
  --surface-subtle: var(--ed-bg-sec);
  --text: var(--ed-text);
  --text-strong: var(--ed-text);
  --muted: var(--ed-text-sec);
  --subtle: var(--ed-text-muted);
  --border: var(--ed-border);
  --border-strong: var(--ed-border-strong);
  --accent: var(--ed-accent);
  --accent-strong: #E4C896;
  --accent-soft: var(--ed-accent-tint);
  --pos: var(--ed-pos);
  --pos-soft: var(--ed-pos-tint);
  --neg: var(--ed-neg);
  --neg-soft: var(--ed-neg-tint);
}

html, body {
  background: var(--ed-bg) !important;
  color: var(--ed-text) !important;
  font-family: var(--ed-font-sans) !important;
  font-size: 14.5px;
  line-height: 1.55;
  -webkit-font-smoothing: antialiased;
  overflow-x: clip;
}

/* Custom Frameless Windows Chrome Bar — Editorial Paper Surface */
.win-chrome-bar {
  background: var(--ed-bg-sec) !important;
  border-bottom: 1px solid var(--ed-border) !important;
}
.win-chrome-drag { color: var(--ed-text-sec) !important; font-family: var(--ed-font-sans); font-weight: 600; }
.win-chrome-dot { background: var(--ed-accent) !important; }
.win-ctrl-btn { color: var(--ed-text-sec) !important; }
.win-ctrl-btn:hover { background: var(--ed-accent-tint) !important; color: var(--ed-text) !important; }
.win-ctrl-btn.is-close:hover { background: var(--ed-neg) !important; color: #FFFEFA !important; }

/* ==========================================================================
   PERSISTENT EDITORIAL SIDEBAR + WORKSPACE SHELL
   ========================================================================== */
.ed-app-shell {
  display: flex;
  min-height: 100vh;
  width: 100%;
  background: var(--ed-bg);
}

.ed-sidebar {
  position: sticky;
  top: 0;
  height: 100vh;
  width: var(--ed-sidebar-w);
  flex: 0 0 var(--ed-sidebar-w);
  display: flex;
  flex-direction: column;
  background: var(--ed-bg-sec);
  border-right: 1px solid var(--ed-border);
  padding: 18px 12px 14px;
  z-index: 40;
  transition: width 210ms cubic-bezier(0.22, 1, 0.36, 1), flex-basis 210ms cubic-bezier(0.22, 1, 0.36, 1), transform 220ms cubic-bezier(0.22, 1, 0.36, 1);
  overflow-y: auto;
  overflow-x: hidden;
}
body.has-win-chrome .ed-sidebar {
  top: 34px;
  height: calc(100vh - 34px);
}

body.sidebar-collapsed .ed-sidebar {
  width: var(--ed-sidebar-mini-w);
  flex-basis: var(--ed-sidebar-mini-w);
  padding: 18px 8px 14px;
}

.sb-brand {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 2px 6px 16px;
  margin-bottom: 10px;
  border-bottom: 1px solid var(--ed-border);
}
.sb-brand-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.sb-mark {
  width: 34px;
  height: 34px;
  border-radius: 9px;
  background: var(--ed-ink-navy);
  color: #FAF6EE;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  font-family: var(--ed-font-sans);
  font-weight: 700;
  font-size: 15px;
  letter-spacing: -0.02em;
  box-shadow: 0 3px 10px -4px rgba(27, 31, 36, 0.35);
}
html[data-theme="dark"] .sb-mark {
  background: var(--ed-accent);
  color: #171411;
}
.sb-brand-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.sb-brand-name {
  font-family: var(--ed-font-serif);
  font-size: 15.5px;
  font-weight: 600;
  color: var(--ed-text);
  letter-spacing: -0.015em;
  line-height: 1.15;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.sb-brand-sub {
  font-size: 10.5px;
  color: var(--ed-text-muted);
  text-transform: uppercase;
  letter-spacing: 0.09em;
  font-weight: 600;
  margin-top: 2px;
}
body.sidebar-collapsed .sb-brand-text,
body.sidebar-collapsed .sb-group-label,
body.sidebar-collapsed .sb-item-label,
body.sidebar-collapsed .sb-item-meta,
body.sidebar-collapsed .sb-footer-label {
  display: none !important;
}
body.sidebar-collapsed .sb-brand {
  justify-content: center;
  padding: 2px 0 14px;
}
body.sidebar-collapsed .sb-brand-left { justify-content: center; }

.sb-collapse-btn {
  appearance: none;
  border: 1px solid transparent;
  background: transparent;
  color: var(--ed-text-sec);
  width: 28px;
  height: 28px;
  border-radius: 6px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
  transition: background-color 150ms ease, color 150ms ease, transform 200ms ease;
}
.sb-collapse-btn:hover { background: var(--ed-accent-tint); color: var(--ed-text); }
body.sidebar-collapsed .sb-collapse-btn {
  margin-top: 6px;
  transform: rotate(180deg);
}
body.sidebar-collapsed .sb-brand { flex-direction: column; }

.sb-nav {
  display: flex;
  flex-direction: column;
  gap: 18px;
  flex: 1 1 auto;
}
.sb-group {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.sb-group-label {
  font-size: 10.5px;
  font-weight: 600;
  letter-spacing: 0.10em;
  text-transform: uppercase;
  color: var(--ed-text-muted);
  padding: 0 10px 6px;
}

/* Override legacy .nav-cloud tile rules completely into sleek sidebar items */
.ed-sidebar .nav-cloud.sb-item {
  all: unset;
  box-sizing: border-box;
  position: relative;
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 9px 10px;
  border-radius: 8px;
  cursor: pointer;
  color: var(--ed-text-sec);
  font-family: var(--ed-font-sans);
  font-size: 13.5px;
  font-weight: 500;
  line-height: 1.25;
  transition: background-color 150ms ease, color 150ms ease;
  user-select: none;
}
body.sidebar-collapsed .ed-sidebar .nav-cloud.sb-item {
  justify-content: center;
  padding: 10px 0;
}
.ed-sidebar .nav-cloud.sb-item:hover {
  background: rgba(166, 130, 75, 0.11);
  color: var(--ed-text);
  transform: none !important;
  box-shadow: none !important;
}
.ed-sidebar .nav-cloud.sb-item.active {
  background: var(--ed-sb-active-bg) !important;
  color: var(--ed-text) !important;
  font-weight: 600;
  box-shadow: inset 0 0 0 1px rgba(150, 114, 61, 0.16) !important;
}
.ed-sidebar .nav-cloud.sb-item.active::before {
  content: "";
  position: absolute;
  left: 0;
  top: 6px;
  bottom: 6px;
  width: 3.5px;
  border-radius: 0 4px 4px 0;
  background: var(--ed-sb-active-rail);
}
.sb-item-icon {
  width: 18px;
  height: 18px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: currentColor;
  flex-shrink: 0;
  opacity: 0.80;
}
.ed-sidebar .nav-cloud.sb-item.active .sb-item-icon {
  color: var(--ed-text);
  opacity: 1;
}
.sb-item-label {
  flex: 1 1 auto;
  min-width: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.sb-item-meta {
  font-size: 11px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  color: var(--ed-text-muted);
  white-space: nowrap;
}
.ed-sidebar .nav-cloud.sb-item.active .sb-item-meta {
  color: var(--ed-text-sec);
}

.sb-footer {
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px solid var(--ed-border);
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.sb-footer-btn {
  appearance: none;
  border: none;
  background: transparent;
  color: var(--ed-text-sec);
  font-family: var(--ed-font-sans);
  font-size: 13px;
  font-weight: 500;
  padding: 8px 10px;
  border-radius: 8px;
  display: flex;
  align-items: center;
  gap: 10px;
  cursor: pointer;
  width: 100%;
  text-align: left;
  transition: background-color 150ms ease, color 150ms ease;
}
body.sidebar-collapsed .sb-footer-btn { justify-content: center; padding: 9px 0; }
.sb-footer-btn:hover { background: var(--ed-accent-tint); color: var(--ed-text); }
.sb-footer-btn.active { background: var(--ed-accent-tint); color: var(--ed-text); font-weight: 600; }

/* Main Workspace Column */
.ed-workspace {
  flex: 1 1 auto;
  min-width: 0;
  display: flex;
  flex-direction: column;
  background: var(--ed-bg);
}

.ed-topbar {
  position: sticky;
  top: 0;
  z-index: 30;
  background: rgba(245, 239, 228, 0.93);
  backdrop-filter: blur(8px);
  border-bottom: 1px solid var(--ed-border);
  padding: 16px 32px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
body.has-win-chrome .ed-topbar { top: 34px; }
html[data-theme="dark"] .ed-topbar {
  background: rgba(23, 20, 17, 0.93);
}

.ed-topbar-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}
.ed-mobile-menu-btn {
  display: none;
  appearance: none;
  border: 1px solid var(--ed-border);
  background: var(--ed-card);
  color: var(--ed-text);
  width: 36px;
  height: 36px;
  border-radius: 8px;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
}
.ed-page-heading {
  min-width: 0;
}
.ed-page-title {
  margin: 0;
  font-family: var(--ed-font-serif);
  font-size: 28px;
  font-weight: 600;
  letter-spacing: -0.02em;
  line-height: 1.15;
  color: var(--ed-text);
}
.ed-page-subtitle {
  margin: 3px 0 0;
  font-size: 13px;
  color: var(--ed-text-sec);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.ed-topbar-right {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
  flex-shrink: 0;
}
.ed-meta-strip {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 5px 11px;
  border-radius: 8px;
  background: var(--ed-bg-sec);
  border: 1px solid var(--ed-border);
  font-size: 12px;
  color: var(--ed-text-sec);
  font-variant-numeric: tabular-nums;
}
.ed-meta-strip b { color: var(--ed-text); font-weight: 600; }

/* Unified Editorial Controls */
.currency-switcher {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  background: var(--ed-bg-sec) !important;
  border: 1px solid var(--ed-border) !important;
  border-radius: 8px !important;
  padding: 3px !important;
  box-shadow: none !important;
}
.currency-switch-label { display: none !important; }
.currency-btn {
  padding: 4px 9px !important;
  border-radius: 6px !important;
  font-size: 12px !important;
  font-weight: 600 !important;
  color: var(--ed-text-sec) !important;
  background: transparent !important;
  text-decoration: none;
  transition: background-color 150ms ease, color 150ms ease;
}
.currency-btn:hover { color: var(--ed-text) !important; }
.currency-btn.active {
  background: var(--ed-card) !important;
  color: var(--ed-text) !important;
  box-shadow: 0 1px 2px rgba(37, 40, 32, 0.08) !important;
}

.theme-toggle-btn,
.live-trigger,
.about-trigger {
  height: 32px;
  border-radius: 8px !important;
  background: var(--ed-card) !important;
  border: 1px solid var(--ed-border) !important;
  color: var(--ed-text-sec) !important;
  font-family: var(--ed-font-sans) !important;
  font-size: 12px !important;
  font-weight: 500 !important;
  padding: 0 10px !important;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  box-shadow: none !important;
  transition: border-color 150ms ease, color 150ms ease, background-color 150ms ease;
}
.theme-toggle-btn:hover,
.live-trigger:hover,
.about-trigger:hover {
  border-color: var(--ed-border-strong) !important;
  color: var(--ed-text) !important;
  background: var(--ed-bg-sec) !important;
  transform: none !important;
}
.live-trigger.is-on { color: var(--ed-pos) !important; border-color: rgba(57, 132, 92, 0.28) !important; }
.live-trigger.is-off { color: var(--ed-neg) !important; border-color: rgba(196, 93, 85, 0.28) !important; }
.live-dot.on { background: var(--ed-pos) !important; box-shadow: 0 0 0 3px var(--ed-pos-tint) !important; }
.live-dot.off { background: var(--ed-neg) !important; }

/* Main Content Canvas */
.ed-main {
  flex: 1 1 auto;
  width: 100%;
  max-width: 1380px;
  margin: 0 auto;
  padding: 26px 32px 64px;
}

/* Smooth Editorial Page Transitions */
.tab-panel {
  display: none;
  opacity: 0;
}
.tab-panel.active,
body.show-all-sections .tab-panel {
  display: block;
  opacity: 1;
  animation: edPageEnter 220ms cubic-bezier(0.22, 1, 0.36, 1) both;
}
@keyframes edPageEnter {
  from { opacity: 0; transform: translate3d(0, 10px, 0); }
  to { opacity: 1; transform: translate3d(0, 0, 0); }
}
body.show-all-sections .tab-panel + .tab-panel {
  margin-top: 32px;
  padding-top: 28px;
  border-top: 1px solid var(--ed-border);
}

/* ==========================================================================
   EDITORIAL CARDS, HEADINGS & CONTAINERS
   ========================================================================== */
.panel-block {
  background: var(--ed-card) !important;
  border: 1px solid var(--ed-border) !important;
  border-radius: var(--ed-radius) !important;
  box-shadow: var(--ed-shadow) !important;
  padding: 22px 24px !important;
  margin-bottom: 20px !important;
  background-image: none !important;
  transition: border-color 180ms ease, box-shadow 180ms ease;
}
.panel-block::before, .panel-block::after { display: none !important; }

.panel-block h2 {
  font-family: var(--ed-font-serif) !important;
  font-size: 20px !important;
  font-weight: 600 !important;
  letter-spacing: -0.015em !important;
  color: var(--ed-text) !important;
  margin: 0 0 16px !important;
  text-align: left !important;
}
.panel-block h3 {
  font-family: var(--ed-font-sans) !important;
  font-size: 14.5px !important;
  font-weight: 600 !important;
  color: var(--ed-text) !important;
  margin: 0 !important;
}

.ed-card-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 16px;
}
.ed-card-head h2,
.ed-card-head h3 { margin: 0 !important; }

/* ==========================================================================
   DASHBOARD — HERO VALUATION & SUMMARY STRIP
   ========================================================================== */
.kpi-stack { display: flex; flex-direction: column; gap: 14px; }
.stat-grid.kpi-hero-row {
  display: grid !important;
  grid-template-columns: 1.35fr 1fr 0.9fr !important;
  gap: 14px !important;
}
.stat-grid.kpi-secondary-row {
  display: grid !important;
  grid-template-columns: repeat(4, minmax(0, 1fr)) !important;
  gap: 12px !important;
}

.stat {
  position: relative;
  background: var(--ed-card) !important;
  background-image: none !important;
  border: 1px solid var(--ed-border) !important;
  border-radius: var(--ed-radius) !important;
  padding: 16px 18px !important;
  box-shadow: 0 2px 8px -4px rgba(74, 56, 30, 0.08) !important;
  transition: transform 170ms cubic-bezier(0.22, 1, 0.36, 1), border-color 170ms ease, box-shadow 170ms ease !important;
}
.stat::before, .stat::after { display: none !important; }
.stat:hover {
  transform: translateY(-2px) !important;
  border-color: var(--ed-border-strong) !important;
  box-shadow: var(--ed-shadow-hover) !important;
}

.stat.kpi-hero {
  background: var(--ed-card) !important;
  padding: 20px 22px !important;
  border: 1px solid var(--ed-border) !important;
  display: flex;
  flex-direction: column;
  justify-content: flex-start !important;
  gap: 2px;
}
.stat.kpi-hero.kpi-roi {
  background: var(--ed-card-tint) !important;
  border-color: var(--ed-border-strong) !important;
}
.stat.kpi-nav {
  background: var(--ed-hero-grad) !important;
  border: 1px solid rgba(154, 118, 66, 0.35) !important;
  box-shadow: 0 10px 26px -14px rgba(114, 84, 40, 0.36) !important;
  overflow: hidden;
}
html[data-theme="dark"] .stat.kpi-nav {
  border-color: rgba(212, 178, 122, 0.34) !important;
  box-shadow: 0 12px 30px -14px rgba(0, 0, 0, 0.58) !important;
}
.stat.kpi-nav .stat-label {
  color: var(--ed-hero-sub) !important;
  font-weight: 600 !important;
}
.stat.kpi-nav .stat-value {
  font-family: var(--ed-font-sans) !important;
  font-size: 34px !important;
  font-weight: 700 !important;
  letter-spacing: -0.03em !important;
  color: var(--ed-hero-ink) !important;
}
.stat.kpi-nav .stat-sub {
  color: var(--ed-hero-sub) !important;
}
.stat.kpi-nav .metric-info-btn {
  background: rgba(25, 29, 35, 0.10) !important;
  border-color: rgba(25, 29, 35, 0.18) !important;
  color: var(--ed-hero-ink) !important;
}
html[data-theme="dark"] .stat.kpi-nav .metric-info-btn {
  background: rgba(244, 237, 225, 0.10) !important;
  border-color: rgba(244, 237, 225, 0.22) !important;
  color: var(--ed-hero-ink) !important;
}
.ed-hero-spark {
  margin-top: auto;
  padding-top: 10px;
  height: 58px;
  width: 100%;
  color: var(--ed-hero-ink);
  opacity: 0.90;
}
.ed-hero-spark svg {
  display: block;
  width: 100%;
  height: 100%;
  overflow: visible;
}
.ed-dec {
  opacity: 0.55;
  font-weight: 600;
}
.stat.kpi-hero .stat-value {
  font-size: 30px !important;
  font-weight: 700 !important;
  letter-spacing: -0.028em !important;
  font-variant-numeric: tabular-nums !important;
}
.stat-label {
  font-size: 12px !important;
  font-weight: 600 !important;
  letter-spacing: 0.015em !important;
  text-transform: none !important;
  color: var(--ed-text-sec) !important;
}
.stat-value {
  margin-top: 6px !important;
  font-size: 22px !important;
  font-weight: 600 !important;
  font-variant-numeric: tabular-nums !important;
  color: var(--ed-text) !important;
  line-height: 1.2 !important;
}
.stat-pos .stat-value { color: var(--ed-pos) !important; }
.stat-neg .stat-value { color: var(--ed-neg) !important; }
.stat-sub {
  margin-top: 5px !important;
  font-size: 12px !important;
  color: var(--ed-text-sec) !important;
  font-variant-numeric: tabular-nums !important;
}

.metric-info-btn {
  width: 20px !important;
  height: 20px !important;
  border-radius: 50% !important;
  background: var(--ed-bg-sec) !important;
  border: 1px solid var(--ed-border) !important;
  color: var(--ed-text-sec) !important;
  font-size: 11px !important;
  font-weight: 600 !important;
  font-family: var(--ed-font-serif) !important;
  font-style: italic;
}
.metric-info-btn:hover,
.metric-info-btn[aria-expanded="true"] {
  background: var(--ed-accent) !important;
  border-color: var(--ed-accent) !important;
  color: #FFFEFA !important;
}

/* Compact Summary Strip */
.ed-summary-strip {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 28px;
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--ed-border);
}
.ed-mini-metric {
  display: flex;
  align-items: baseline;
  gap: 8px;
}
.ed-mini-label {
  font-size: 12px;
  color: var(--ed-text-sec);
  font-weight: 500;
}
.ed-mini-value {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--ed-text);
  font-variant-numeric: tabular-nums;
}
.ed-mini-value small { font-weight: 500; opacity: 0.9; }
.ed-mini-value.is-pos { color: var(--ed-pos); }
.ed-mini-value.is-neg { color: var(--ed-neg); }

/* Live Value Update Flash */
@keyframes edFlashPos {
  0% { color: var(--ed-pos); }
  100% { color: inherit; }
}
@keyframes edFlashNeg {
  0% { color: var(--ed-neg); }
  100% { color: inherit; }
}
.ed-flash-pos { animation: edFlashPos 900ms ease-out; }
.ed-flash-neg { animation: edFlashNeg 900ms ease-out; }

/* Time Range Selector Bar for Performance Chart */
.ed-chart-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}
.ed-range-bar {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 3px;
  border-radius: 8px;
  background: var(--ed-bg-sec);
  border: 1px solid var(--ed-border);
}
.ed-range-btn {
  appearance: none;
  border: none;
  background: transparent;
  color: var(--ed-text-sec);
  font-family: var(--ed-font-sans);
  font-size: 11.5px;
  font-weight: 600;
  padding: 4px 9px;
  border-radius: 6px;
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease;
}
.ed-range-btn:hover { color: var(--ed-text); }
.ed-range-btn.active {
  background: var(--ed-card);
  color: var(--ed-text);
  box-shadow: 0 1px 2px rgba(37, 40, 32, 0.08);
}

/* ==========================================================================
   OVERVIEW TWO-COLUMN: ALLOCATION DONUT + RECENT ACTIVITY
   ========================================================================== */
.ed-two-col {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.15fr);
  gap: 20px;
  margin-bottom: 20px;
}
.ed-two-col .panel-block { margin-bottom: 0 !important; }

.ed-seg-tabs {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 3px;
  border-radius: 8px;
  background: var(--ed-bg-sec);
  border: 1px solid var(--ed-border);
}
.ed-seg-tab {
  appearance: none;
  border: none;
  background: transparent;
  color: var(--ed-text-sec);
  font-family: var(--ed-font-sans);
  font-size: 12px;
  font-weight: 500;
  padding: 4px 10px;
  border-radius: 6px;
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease;
}
.ed-seg-tab:hover { color: var(--ed-text); }
.ed-seg-tab.active {
  background: var(--ed-card);
  color: var(--ed-text);
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(37, 40, 32, 0.07);
}

.ed-alloc-pane {
  display: grid;
  grid-template-columns: 158px minmax(0, 1fr);
  gap: 20px;
  align-items: center;
}
.ed-alloc-pane[hidden] { display: none !important; }
.ed-donut-svg { display: block; width: 156px; height: 156px; margin: 0 auto; }
.ed-donut-top { font-family: var(--ed-font-serif); font-size: 24px; font-weight: 600; fill: var(--ed-text); }
.ed-donut-sub { font-family: var(--ed-font-sans); font-size: 11px; font-weight: 500; fill: var(--ed-text-sec); }

.ed-alloc-list-col { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
.ed-comp-bar {
  display: flex;
  width: 100%;
  height: 8px;
  border-radius: 999px;
  overflow: hidden;
  gap: 2px;
  background: var(--ed-bg-sec);
  margin-bottom: 6px;
}
.ed-comp-seg {
  display: block;
  height: 100%;
  border-radius: 2px;
}
.ed-alloc-row {
  display: grid;
  grid-template-columns: 10px minmax(0, 1fr) auto 46px;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  padding: 4px 0;
  border-bottom: 1px solid var(--ed-border);
}
.ed-alloc-row:last-child { border-bottom: none; }
.ed-alloc-dot { width: 9px; height: 9px; border-radius: 3px; flex-shrink: 0; }
.ed-alloc-name { color: var(--ed-text); font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ed-alloc-amt { color: var(--ed-text-sec); font-size: 12.5px; font-variant-numeric: tabular-nums; white-space: nowrap; }
.ed-alloc-pct { color: var(--ed-text); font-weight: 600; font-size: 12.5px; font-variant-numeric: tabular-nums; text-align: right; }

/* Circular Champagne-Sand Activity Icon Tokens (Overview Recent Activity) */
.ed-act-cell {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.ed-act-icon {
  width: 32px;
  height: 32px;
  border-radius: 50%;
  background: var(--ed-card-tint);
  border: 1px solid var(--ed-border);
  color: var(--ed-text);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.ed-act-icon.is-buy { background: #E5D4B8; color: #1D2631; border-color: #D2BC98; }
.ed-act-icon.is-sell { background: var(--ed-neg-tint); color: var(--ed-neg); border-color: rgba(194, 86, 72, 0.24); }
.ed-act-icon.is-deposit,
.ed-act-icon.is-dividend { background: var(--ed-pos-tint); color: var(--ed-pos); border-color: rgba(47, 125, 87, 0.24); }
.ed-act-icon.is-withdrawal { background: var(--ed-gold-tint); color: var(--ed-gold); border-color: rgba(185, 145, 80, 0.30); }
html[data-theme="dark"] .ed-act-icon.is-buy {
  background: rgba(212, 178, 122, 0.18);
  color: #E5CFA8;
  border-color: rgba(212, 178, 122, 0.30);
}
.ed-act-text { display: flex; flex-direction: column; min-width: 0; line-height: 1.25; }
.ed-act-sym { font-size: 13px; font-weight: 600; color: var(--ed-text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ed-act-date { font-size: 11.5px; color: var(--ed-text-muted); font-variant-numeric: tabular-nums; margin-top: 1px; }

.ed-link-btn {
  appearance: none;
  border: none;
  background: transparent;
  color: var(--ed-accent);
  font-family: var(--ed-font-sans);
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
  padding: 4px 6px;
  border-radius: 6px;
  transition: background-color 140ms ease, color 140ms ease;
}
.ed-link-btn:hover { background: var(--ed-accent-tint); color: var(--ed-text); }

/* ==========================================================================
   EDITORIAL TABLES, POSITIONS LEDGER & TRANSACTIONS LEDGER
   ========================================================================== */
.table-wrap {
  border: 1px solid var(--ed-border) !important;
  border-radius: 8px !important;
  background: var(--ed-card) !important;
  overflow-x: auto;
}
table.data {
  width: 100%;
  border-collapse: collapse;
  font-size: 13.5px;
  font-variant-numeric: tabular-nums;
}
table.data thead th {
  background: var(--ed-bg-sec) !important;
  color: var(--ed-text-sec) !important;
  font-size: 11px !important;
  font-weight: 600 !important;
  letter-spacing: 0.06em !important;
  text-transform: uppercase !important;
  padding: 10px 12px !important;
  border-bottom: 1px solid var(--ed-border) !important;
  white-space: nowrap;
  text-align: left;
}
table.data tbody td {
  padding: 10px 12px !important;
  border-bottom: 1px solid var(--ed-border) !important;
  color: var(--ed-text) !important;
  vertical-align: middle;
}
table.data tbody tr:last-child td { border-bottom: none !important; }
table.data tbody tr:hover td { background: var(--ed-bg) !important; }
.ed-ledger-table thead th,
.ed-ledger-table tbody td { padding: 8px 9px !important; font-size: 13px !important; }
.ed-th-num, .ed-td-num { text-align: right !important; white-space: nowrap; }
.ed-td-muted { color: var(--ed-text-sec) !important; font-size: 12.5px; }
.ed-td-strong { font-weight: 600 !important; color: var(--ed-text) !important; }
.val-pos, table.data tbody td.val-pos { color: var(--ed-pos) !important; font-weight: 600; }
.val-neg, table.data tbody td.val-neg { color: var(--ed-neg) !important; font-weight: 600; }

.ed-th-sort { cursor: pointer; user-select: none; }
.ed-th-sort:hover { color: var(--ed-text) !important; }
.ed-th-sort.is-asc::after { content: " ↑"; color: var(--ed-accent); }
.ed-th-sort.is-desc::after { content: " ↓"; color: var(--ed-accent); }

.ed-sym-cell { display: flex; flex-direction: column; gap: 1px; }
.ed-sym-code { font-weight: 600; color: var(--ed-text); }
.ed-sym-sub { font-size: 11.5px; color: var(--ed-text-muted); }

.ed-type-pill {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 5px;
  font-size: 11.5px;
  font-weight: 600;
  background: var(--ed-bg-sec);
  color: var(--ed-text-sec);
  border: 1px solid var(--ed-border);
  white-space: nowrap;
}
.ed-type-pill.is-buy { background: var(--ed-accent-tint); color: var(--ed-accent); border-color: rgba(166, 130, 75, 0.30); }
.ed-type-pill.is-sell { background: var(--ed-neg-tint); color: var(--ed-neg); border-color: rgba(194, 86, 72, 0.26); }
.ed-type-pill.is-deposit,
.ed-type-pill.is-dividend { background: var(--ed-pos-tint); color: var(--ed-pos); border-color: rgba(47, 125, 87, 0.26); }
.ed-type-pill.is-withdrawal { background: var(--ed-gold-tint); color: var(--ed-gold); border-color: rgba(185, 145, 80, 0.32); }

.ed-row-action {
  appearance: none;
  border: 1px solid var(--ed-border);
  background: transparent;
  color: var(--ed-text-sec);
  font-family: var(--ed-font-sans);
  font-size: 12px;
  font-weight: 500;
  padding: 4px 9px;
  border-radius: 6px;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 140ms ease, color 140ms ease, border-color 140ms ease;
}
.ed-row-action:hover {
  background: var(--ed-accent-tint);
  border-color: var(--ed-accent);
  color: var(--ed-text);
}

.ed-toolbar-inline { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.ed-search-compact { max-width: 210px !important; padding: 6px 10px !important; font-size: 12.5px !important; }
.ed-select-compact { width: auto !important; min-width: 120px; }
.ed-count-pill {
  display: inline-block;
  margin-left: 8px;
  padding: 2px 9px;
  border-radius: 999px;
  background: var(--ed-bg-sec);
  border: 1px solid var(--ed-border);
  font-family: var(--ed-font-sans);
  font-size: 12px;
  font-weight: 600;
  color: var(--ed-text-sec);
  vertical-align: middle;
}

/* ==========================================================================
   UNIFIED BUTTONS, INPUTS, FILTERS & DRAWERS
   ========================================================================== */
.interactive-toolbar {
  background: var(--ed-bg) !important;
  border: 1px solid var(--ed-border) !important;
  border-radius: 8px !important;
  padding: 10px 12px !important;
  margin-bottom: 14px !important;
}
.filter-btn {
  background: var(--ed-card) !important;
  border: 1px solid var(--ed-border) !important;
  color: var(--ed-text-sec) !important;
  border-radius: 7px !important;
  font-weight: 500 !important;
  font-size: 12.5px !important;
  padding: 5px 11px !important;
  box-shadow: none !important;
  transition: background-color 140ms ease, color 140ms ease, border-color 140ms ease;
}
.filter-btn:hover {
  border-color: var(--ed-border-strong) !important;
  color: var(--ed-text) !important;
  background: var(--ed-bg-sec) !important;
}
.filter-btn.active {
  background: var(--ed-text) !important;
  border-color: var(--ed-text) !important;
  color: var(--ed-card) !important;
  font-weight: 600 !important;
}
html[data-theme="dark"] .filter-btn.active {
  background: var(--ed-accent) !important;
  border-color: var(--ed-accent) !important;
  color: #171411 !important;
}

.bench-add-btn,
.ai-primary-btn,
.ca-add-btn,
.dcf-ai-btn,
.qual-ai-btn {
  background: var(--ed-ink-navy) !important;
  background-image: none !important;
  border: 1px solid var(--ed-ink-navy) !important;
  color: #FAF6EE !important;
  border-radius: 9px !important;
  box-shadow: none !important;
  font-weight: 600 !important;
  transition: opacity 150ms ease, transform 150ms ease !important;
}
html[data-theme="dark"] .bench-add-btn,
html[data-theme="dark"] .ai-primary-btn,
html[data-theme="dark"] .ca-add-btn,
html[data-theme="dark"] .dcf-ai-btn,
html[data-theme="dark"] .qual-ai-btn {
  background: var(--ed-accent) !important;
  border-color: var(--ed-accent) !important;
  color: #171411 !important;
}
.bench-add-btn:hover,
.ai-primary-btn:hover,
.ca-add-btn:hover,
.dcf-ai-btn:hover,
.qual-ai-btn:hover {
  opacity: 0.90;
  transform: translateY(-1px);
  filter: none !important;
}

.search-input,
.preset-select,
.ai-ctrl-select,
.ca-search-input {
  background: var(--ed-card) !important;
  border: 1px solid var(--ed-border) !important;
  color: var(--ed-text) !important;
  border-radius: 8px !important;
  font-family: var(--ed-font-sans) !important;
  box-shadow: none !important;
}
.search-input:focus,
.preset-select:focus,
.ai-ctrl-select:focus,
.ca-search-input:focus {
  border-color: var(--ed-accent) !important;
  box-shadow: 0 0 0 3px var(--ed-accent-tint) !important;
  outline: none;
}

.dep-scope-banner {
  background: var(--ed-bg-sec) !important;
  border: 1px solid var(--ed-border) !important;
  color: var(--ed-text-sec) !important;
  border-radius: 7px !important;
}
.dep-scope-banner b { color: var(--ed-text) !important; }

/* Risk Details Drawer */
#risk-details-drawer {
  background: var(--ed-bg) !important;
  border: 1px solid var(--ed-border) !important;
  border-radius: 8px !important;
}
#risk-details-drawer summary { color: var(--ed-text-sec) !important; font-weight: 600 !important; }
#risk-details-drawer summary:hover { color: var(--ed-text) !important; }

/* Chart Boxes & Custom Hover Card */
.chart,
.chart-box,
html[data-theme="dark"] .chart,
html[data-theme="dark"] .chart-box {
  background: var(--ed-card) !important;
  border: 1px solid var(--ed-border) !important;
  border-radius: var(--ed-radius) !important;
  padding: 14px 16px !important;
  box-shadow: none !important;
}
.chart-box.is-zoom-active {
  border-color: var(--ed-accent) !important;
  box-shadow: 0 0 0 2px var(--ed-accent-tint) !important;
}
.chart-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 14px;
  margin-bottom: 8px;
}
.chart-controls {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.chart-ranges {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 3px;
  border-radius: 8px;
  background: var(--ed-bg-sec) !important;
  border: 1px solid var(--ed-border) !important;
}
.chart-ranges button,
.chart-actions button {
  appearance: none;
  border: 1px solid transparent !important;
  background: transparent !important;
  color: var(--ed-text-sec) !important;
  font-family: var(--ed-font-sans) !important;
  font-size: 11.5px !important;
  font-weight: 600 !important;
  padding: 4px 8px !important;
  border-radius: 6px !important;
  cursor: pointer;
  box-shadow: none !important;
  transition: background-color 140ms ease, color 140ms ease;
}
.chart-ranges button:hover,
.chart-actions button:hover {
  color: var(--ed-text) !important;
  background: var(--ed-accent-tint) !important;
}
.chart-ranges button.active {
  background: var(--ed-card) !important;
  color: var(--ed-text) !important;
  border-color: var(--ed-border) !important;
  box-shadow: 0 1px 2px rgba(37, 40, 32, 0.08) !important;
}
.chart-actions button {
  background: var(--ed-card) !important;
  border-color: var(--ed-border) !important;
}
.chart-title {
  font-family: var(--ed-font-serif) !important;
  font-size: 17px !important;
  font-weight: 600 !important;
  color: var(--ed-text) !important;
}
.chart-hover-card {
  background: var(--ed-card) !important;
  border: 1px solid var(--ed-border-strong) !important;
  color: var(--ed-text) !important;
  border-radius: 8px !important;
  box-shadow: 0 10px 26px -10px rgba(37, 40, 32, 0.22) !important;
}
.chc-date { color: var(--ed-text) !important; font-weight: 600; }
.chc-name { color: var(--ed-text-sec) !important; }
.chc-val { color: var(--ed-text) !important; font-variant-numeric: tabular-nums; }

/* ==========================================================================
   HOLDINGS ALLOCATION CARDS & RADAR
   ========================================================================== */
.holdings-kpi-indigo,
.holdings-kpi-emerald {
  background: var(--ed-bg) !important;
  border: 1px solid var(--ed-border) !important;
}
.alloc-card {
  background: var(--ed-bg) !important;
  border: 1px solid var(--ed-border) !important;
  border-radius: var(--ed-radius) !important;
  box-shadow: none !important;
}
.alloc-card-head { border-bottom-color: var(--ed-border) !important; }
.alloc-card-head h3,
.alloc-sym,
.alloc-pct { color: var(--ed-text) !important; }
.alloc-group-name,
.alloc-amount { color: var(--ed-text-sec) !important; }
.alloc-bar-track { background: var(--ed-border) !important; height: 6px !important; }
.alloc-card-tag {
  background: var(--ed-accent-tint) !important;
  color: var(--ed-accent) !important;
  border: 1px solid rgba(166, 130, 75, 0.28) !important;
}

.radar-cons-pill,
.radar-upside-pill {
  border-radius: 6px !important;
  font-weight: 600 !important;
}

/* ==========================================================================
   PIT-38 FORMAL FINANCIAL DOCUMENT AESTHETIC
   ========================================================================== */
#pit38-summary-panel {
  border-top: 3px solid var(--ed-gold) !important;
}
.pit38-total-card {
  background: var(--ed-hero-grad) !important;
  border: 1px solid rgba(154, 118, 66, 0.34) !important;
  border-top: 2px solid var(--ed-gold) !important;
  box-shadow: var(--ed-shadow) !important;
}
.pit38-total-card .stat-label { color: var(--ed-hero-sub) !important; }
.pit38-total-card .stat-value {
  font-family: var(--ed-font-sans) !important;
  font-weight: 700 !important;
  font-size: 38px !important;
  color: var(--ed-hero-ink) !important;
}
.pit38-stem {
  width: 1px !important;
  height: 18px !important;
  background: var(--ed-border-strong) !important;
  border: none !important;
}
.pit38-bar {
  background: transparent !important;
  border-top: 1px solid var(--ed-border-strong) !important;
  border-left: 1px solid var(--ed-border-strong) !important;
  border-right: 1px solid var(--ed-border-strong) !important;
  border-bottom: none !important;
  border-radius: 6px 6px 0 0 !important;
  height: 12px !important;
}
.pit38-split-card {
  background: var(--ed-card) !important;
  border: 1px solid var(--ed-border) !important;
}
.pit38-disclaimer {
  color: var(--ed-text-sec) !important;
  border-top: 1px solid var(--ed-border);
  padding-top: 12px;
  font-size: 12px !important;
}

/* ==========================================================================
   STOCK ANALYSIS (COMPANY ANALYSIS + SOFT 25-PT + DCF) — RESEARCH REPORT SKIN
   ========================================================================== */
.ca-shell-panel,
.qual-studio-panel,
.dcf-studio-panel {
  background: var(--ed-card) !important;
  background-image: none !important;
  border-color: var(--ed-border) !important;
}
.ca-badge,
.qual-badge,
.dcf-badge,
.ai-badge-spark {
  background: var(--ed-accent-tint) !important;
  background-image: none !important;
  color: var(--ed-accent) !important;
  border: 1px solid rgba(166, 130, 75, 0.32) !important;
  box-shadow: none !important;
  font-weight: 600 !important;
  border-radius: 6px !important;
}
.ca-split-tile,
.ca-monitor-card,
.dcf-hero-card,
.dcf-card,
.dcf-model-col,
.qual-pillar-section,
.qual-criterion-row,
.qual-score-card,
.qual-review-card {
  background: var(--ed-bg) !important;
  background-image: none !important;
  border-color: var(--ed-border) !important;
  border-radius: var(--ed-radius) !important;
  box-shadow: none !important;
}
.ca-split-tile::before {
  background: var(--ed-accent) !important;
  background-image: none !important;
  height: 2px !important;
}
.ca-split-tile:hover {
  border-color: var(--ed-accent) !important;
  transform: translateY(-2px) !important;
  box-shadow: var(--ed-shadow-hover) !important;
}
.ca-split-tile.is-active {
  border-color: var(--ed-accent) !important;
  background: var(--ed-card) !important;
  box-shadow: 0 0 0 2px var(--ed-accent-tint) !important;
}
.ca-banner,
.ca-strip-wrap,
.ca-company-strip {
  background: var(--ed-bg) !important;
  background-image: none !important;
  border-color: var(--ed-border) !important;
}
.ca-banner-title, .ca-tile-title, .ca-tile-score {
  font-family: var(--ed-font-serif) !important;
  color: var(--ed-text) !important;
}
.ca-tile-score.is-pos, .ca-tile-val.is-pos { color: var(--ed-pos) !important; }
.ca-tile-score.is-neg, .ca-tile-val.is-neg { color: var(--ed-neg) !important; }
.ca-monitor-btn {
  background: var(--ed-bg) !important;
  border: 1px solid var(--ed-border) !important;
  color: var(--ed-text) !important;
  border-radius: 8px !important;
}
.ca-monitor-btn:hover { background: var(--ed-bg-sec) !important; border-color: var(--ed-border-strong) !important; }
.ca-monitor-count,
.ca-ticker-pill,
.ca-chip-ticker,
.ca-chip-dcf,
.ca-chip-score {
  background: var(--ed-bg-sec) !important;
  background-image: none !important;
  color: var(--ed-text-sec) !important;
  border: 1px solid var(--ed-border) !important;
  border-radius: 5px !important;
}
.ca-company-chip.active .ca-chip-ticker {
  background: var(--ed-accent) !important;
  border-color: var(--ed-accent) !important;
  color: #FFFEFA !important;
}
html[data-theme="dark"] .ca-company-chip.active .ca-chip-ticker { color: #171411 !important; }
.ca-tile-icon {
  background: var(--ed-accent-tint) !important;
  background-image: none !important;
  color: var(--ed-accent) !important;
  border: 1px solid rgba(166, 130, 75, 0.28) !important;
  box-shadow: none !important;
}
.ca-company-chip {
  background: var(--ed-bg) !important;
  border: 1px solid var(--ed-border) !important;
  color: var(--ed-text) !important;
  border-radius: 8px !important;
}
.ca-company-chip.active {
  background: var(--ed-card) !important;
  border-color: var(--ed-accent) !important;
  box-shadow: 0 0 0 2px var(--ed-accent-tint) !important;
}
.dcf-eq-panel {
  background: var(--ed-bg) !important;
  border: 1px solid var(--ed-border-strong) !important;
  border-top: 2px solid var(--ed-gold) !important;
}
.dcf-eq-result-val { color: var(--ed-pos) !important; font-family: var(--ed-font-serif) !important; }
.qual-score-pill.is-high,
.qual-date-pill,
.qual-save-btn {
  background: var(--ed-pos-tint) !important;
  background-image: none !important;
  color: var(--ed-pos) !important;
  border-color: rgba(57, 132, 92, 0.30) !important;
}
.qual-score-btn.is-active[data-score="1"] { background: var(--ed-pos) !important; border-color: var(--ed-pos) !important; color: #FFFEFA !important; }
.qual-score-btn.is-active[data-score="0.5"] { background: var(--ed-gold) !important; border-color: var(--ed-gold) !important; color: #252820 !important; }
.qual-score-btn.is-active[data-score="0"] { background: var(--ed-neg) !important; border-color: var(--ed-neg) !important; color: #FFFEFA !important; }

/* ==========================================================================
   AI ADVISOR — PRIVATE FINANCIAL RESEARCH ASSISTANT
   ========================================================================== */
.ai-chat-studio {
  background: var(--ed-card) !important;
  background-image: none !important;
  border: 1px solid var(--ed-border) !important;
}
.ai-ctrl-frame {
  background: var(--ed-bg) !important;
  background-image: none !important;
  border: 1px solid var(--ed-border) !important;
  border-radius: 8px !important;
}
.ai-ctrl-tag { color: var(--ed-accent) !important; }
.ai-starter-card {
  background: var(--ed-bg) !important;
  background-image: none !important;
  border: 1px solid var(--ed-border) !important;
  border-radius: 8px !important;
  color: var(--ed-text) !important;
  box-shadow: none !important;
  transition: transform 150ms ease, border-color 150ms ease, background-color 150ms ease !important;
}
.ai-starter-card .ai-starter-title { color: var(--ed-text) !important; font-weight: 500 !important; }
.ai-starter-card::before, .ai-starter-dot { background: var(--ed-accent) !important; }
.ai-starter-card:hover {
  transform: translateY(-2px) !important;
  border-color: var(--ed-accent) !important;
  background: var(--ed-card) !important;
}
.ai-chat-thread {
  background: var(--ed-bg) !important;
  border: 1px solid var(--ed-border) !important;
  border-radius: 10px !important;
  padding: 18px !important;
}
.ai-avatar, .ai-avatar-circle {
  background: var(--ed-accent) !important;
  background-image: none !important;
  color: #FFFEFA !important;
  box-shadow: none !important;
}
html[data-theme="dark"] .ai-avatar, html[data-theme="dark"] .ai-avatar-circle { color: #171411 !important; }
.ai-chat-msg.is-user {
  background: var(--ed-ink-navy) !important;
  background-image: none !important;
  color: #FAF6EE !important;
  border-radius: 12px 12px 3px 12px !important;
  box-shadow: none !important;
}
html[data-theme="dark"] .ai-chat-msg.is-user {
  background: var(--ed-accent) !important;
  color: #171411 !important;
}
.ai-chat-msg.is-assistant {
  background: var(--ed-card) !important;
  border: 1px solid var(--ed-border) !important;
  color: var(--ed-text) !important;
  border-radius: 10px 10px 10px 3px !important;
  box-shadow: var(--ed-shadow) !important;
}
.ai-chat-msg.is-assistant::before {
  background: var(--ed-accent) !important;
  background-image: none !important;
  height: 2px !important;
}
.ai-sec-block {
  background: var(--ed-bg) !important;
  border: 1px solid var(--ed-border) !important;
  border-left: 3px solid var(--ed-accent) !important;
  border-radius: 6px !important;
}
.ai-sec-block.ai-sec-pos { border-left-color: var(--ed-pos) !important; }
.ai-sec-block.ai-sec-risk { border-left-color: var(--ed-neg) !important; }
.ai-sec-block.ai-sec-idea { border-left-color: var(--ed-gold) !important; }
.ai-sec-block h3 {
  background: transparent !important;
  background-image: none !important;
  padding: 0 0 6px !important;
  margin: 0 0 8px !important;
  border-bottom: 1px solid var(--ed-border) !important;
  border-radius: 0 !important;
  display: block !important;
  color: var(--ed-text) !important;
  font-family: var(--ed-font-serif) !important;
  font-size: 15.5px !important;
}
.ai-sec-block li::marker { color: var(--ed-accent) !important; }
.ai-sec-block.ai-sec-pos li::marker { color: var(--ed-pos) !important; }
.ai-sec-block.ai-sec-risk li::marker { color: var(--ed-neg) !important; }

/* ==========================================================================
   MODALS, POPOVERS, INDICATOR GUIDE & SVG MICRO-VISUALS
   ========================================================================== */
.metric-popover {
  background: var(--ed-card) !important;
  border: 1px solid var(--ed-border-strong) !important;
  color: var(--ed-text) !important;
  border-radius: 10px !important;
  box-shadow: 0 20px 44px -16px rgba(37, 40, 32, 0.28) !important;
}
.metric-popover-eyebrow, .guide-kicker { color: var(--ed-accent) !important; }
.metric-popover-title, .guide-article h2 {
  font-family: var(--ed-font-serif) !important;
  color: var(--ed-text) !important;
}
.metric-popover-current, .guide-current {
  background: var(--ed-accent-tint) !important;
  border: 1px solid rgba(166, 130, 75, 0.30) !important;
}
.metric-popover-current strong, .guide-current strong { color: var(--ed-text) !important; }
.metric-learn-btn {
  background: var(--ed-ink-navy) !important;
  background-image: none !important;
  color: #FAF6EE !important;
  border-radius: 9px !important;
}
html[data-theme="dark"] .metric-learn-btn { background: var(--ed-accent) !important; color: #171411 !important; }

.indicator-guide { background: var(--ed-bg) !important; color: var(--ed-text) !important; }
.guide-topbar { background: var(--ed-bg-sec) !important; border-bottom: 1px solid var(--ed-border) !important; }
.guide-back, .guide-nav-btn, .guide-jump-label select {
  background: var(--ed-card) !important;
  color: var(--ed-text) !important;
  border: 1px solid var(--ed-border) !important;
  border-radius: 7px !important;
}
.guide-formula {
  background: var(--ed-card) !important;
  border: 1px solid var(--ed-border) !important;
  border-radius: 10px !important;
  box-shadow: none !important;
}
.guide-formula mjx-container, .guide-formula svg { color: var(--ed-text) !important; }
.guide-step, .metric-range-item {
  background: var(--ed-card) !important;
  border: 1px solid var(--ed-border) !important;
  border-radius: 8px !important;
}
.guide-step.is-result, .metric-range-item.is-active {
  background: var(--ed-pos-tint) !important;
  border-color: rgba(57, 132, 92, 0.36) !important;
  outline: none !important;
}
.metric-range-you {
  background: var(--ed-pos-tint) !important;
  color: var(--ed-pos) !important;
  border: 1px solid rgba(57, 132, 92, 0.25);
}

/* Harmonize Inline SVG Micro-Visuals with Warm Cream & Champagne Sand Palette */
.guide-visual {
  background: var(--ed-card) !important;
  border: 1px solid var(--ed-border) !important;
  border-radius: 12px !important;
  --gv-card: #FAF6EE;
  --gv-ink: #1B1F24;
  --gv-muted: #6B6153;
  --gv-grid: #D5C8B2;
  --gv-muted-bar: #D6C9B3;
  --gv-muted-stroke: #6B6153;
  --gv-accent: #A6824B;
  --gv-pos: #2F7D57;
  --gv-neg: #C25648;
  --gv-warn: #D4874C;
}
html[data-theme="dark"] .guide-visual {
  background: var(--ed-card) !important;
  border-color: var(--ed-border) !important;
  --gv-card: #26211B;
  --gv-ink: #F4EDE1;
  --gv-muted: #B3A795;
  --gv-grid: #4E4436;
  --gv-muted-bar: #4E4436;
  --gv-muted-stroke: #B3A795;
  --gv-accent: #D4B27A;
  --gv-pos: #6EC494;
  --gv-neg: #E07B6D;
  --gv-warn: #E0965C;
}

/* Mobile Sidebar Backdrop */
.sb-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(25, 27, 25, 0.45);
  z-index: 38;
}
.sb-backdrop[hidden] { display: none !important; }

/* ==========================================================================
   RESPONSIVE BREAKPOINTS (Desktop -> Laptop -> Tablet -> Mobile)
   ========================================================================== */
@media (max-width: 1180px) {
  .ed-topbar { padding: 14px 20px; }
  .ed-main { padding: 20px 20px 56px; }
  .stat-grid.kpi-secondary-row { grid-template-columns: repeat(2, minmax(0, 1fr)) !important; }
  .ed-two-col { grid-template-columns: 1fr; }
}

@media (max-width: 900px) {
  .ed-mobile-menu-btn { display: inline-flex; }
  .ed-topbar { flex-wrap: wrap; gap: 10px; }
  .ed-topbar-left { flex: 1 1 100%; }
  .ed-topbar-right { flex: 1 1 100%; justify-content: flex-start; }
  .ed-sidebar {
    position: fixed;
    left: 0;
    top: 0;
    bottom: 0;
    width: 260px !important;
    transform: translateX(-104%);
    box-shadow: 0 20px 44px rgba(0, 0, 0, 0.25);
  }
  body.mobile-nav-open .ed-sidebar { transform: translateX(0); }
  .ed-meta-strip { display: none; }
  .stat-grid.kpi-hero-row { grid-template-columns: 1fr !important; }
  .ed-page-title { font-size: 22px; }
}

@media (max-width: 640px) {
  .ed-topbar { padding: 12px 14px; }
  .ed-main { padding: 14px 12px 48px; }
  .panel-block { padding: 16px 14px !important; }
  .stat-grid.kpi-secondary-row { grid-template-columns: 1fr !important; }
  .ed-alloc-pane { grid-template-columns: 1fr; }
  .ed-page-subtitle { display: none; }
}

@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
}
"""


EDITORIAL_SCRIPT = r"""
  (function initEditorialFinanceUI() {
    // 0. Softly style fractional decimals in hero balance cards (progressive enhancement)
    function enhanceHeroDecimals(root) {
      (root || document).querySelectorAll('.kpi-nav .stat-value, .kpi-pnl .stat-value').forEach(function(el) {
        if (el.querySelector('.ed-dec')) return;
        const txt = (el.textContent || '').trim();
        const m = txt.match(/^(.+?)(\.\d+)(\s+[A-Z]{3})?$/);
        if (!m) return;
        el.innerHTML =
          m[1].replace(/&/g, '&amp;').replace(/</g, '&lt;') +
          '<span class="ed-dec">' + m[2] + '</span>' +
          (m[3] || '');
      });
    }
    enhanceHeroDecimals(document);
    const liveKpiBox = document.getElementById('live-kpi');
    if (liveKpiBox && typeof MutationObserver !== 'undefined') {
      new MutationObserver(function() { enhanceHeroDecimals(liveKpiBox); }).observe(liveKpiBox, { childList: true });
    }

    // 1. Sidebar collapse (persisted) & Mobile drawer
    const collapseBtn = document.getElementById('sidebar-collapse-btn');
    const mobileBtn = document.getElementById('mobile-menu-btn');
    const sbBackdrop = document.getElementById('sb-backdrop');
    try {
      if (window.localStorage.getItem('spt_sb_collapsed') === '1' && window.innerWidth > 900) {
        document.body.classList.add('sidebar-collapsed');
      }
    } catch (_e) {}
    if (collapseBtn) {
      collapseBtn.addEventListener('click', function() {
        const next = document.body.classList.toggle('sidebar-collapsed');
        try { window.localStorage.setItem('spt_sb_collapsed', next ? '1' : '0'); } catch (_e) {}
        setTimeout(function() { window.dispatchEvent(new Event('resize')); }, 230);
      });
    }
    function closeMobileNav() {
      document.body.classList.remove('mobile-nav-open');
      if (sbBackdrop) sbBackdrop.hidden = true;
    }
    if (mobileBtn) {
      mobileBtn.addEventListener('click', function() {
        const open = document.body.classList.toggle('mobile-nav-open');
        if (sbBackdrop) sbBackdrop.hidden = !open;
      });
    }
    if (sbBackdrop) sbBackdrop.addEventListener('click', closeMobileNav);
    document.querySelectorAll('.ed-sidebar .sb-item').forEach(function(item) {
      item.addEventListener('click', function() {
        if (window.innerWidth <= 900) closeMobileNav();
      });
    });

    // 2. Overview Asset Allocation Tabs (Assets / Sectors / Regions / Currency)
    document.querySelectorAll('[data-ed-alloc-tab]').forEach(function(btn) {
      btn.addEventListener('click', function() {
        const target = btn.getAttribute('data-ed-alloc-tab');
        const card = btn.closest('.ed-alloc-card');
        if (!card) return;
        card.querySelectorAll('[data-ed-alloc-tab]').forEach(function(b) {
          b.classList.toggle('active', b === btn);
        });
        card.querySelectorAll('[data-ed-alloc-pane]').forEach(function(p) {
          p.hidden = p.getAttribute('data-ed-alloc-pane') !== target;
        });
      });
    });

    // 3. Overview Performance Chart Time Range Selector (1W / 1M / 3M / 6M / 1Y / ALL)
    document.querySelectorAll('[data-nav-range]').forEach(function(btn) {
      btn.addEventListener('click', function() {
        const rangeKey = btn.getAttribute('data-nav-range');
        const gd = document.getElementById('chart-nav');
        document.querySelectorAll('[data-nav-range]').forEach(function(b) {
          b.classList.toggle('active', b === btn);
        });
        if (!gd || !window.Plotly || !gd.data || !gd.data.length) return;
        const trace = gd.data.find(function(t) { return Array.isArray(t.x) && t.x.length > 1; }) || gd.data[0];
        if (!trace || !Array.isArray(trace.x) || !trace.x.length) return;
        const firstIso = String(trace.x[0]);
        const lastIso = String(trace.x[trace.x.length - 1]);
        if (rangeKey === 'all') {
          window.Plotly.relayout(gd, { 'xaxis.autorange': true, 'yaxis.autorange': true });
          return;
        }
        const endDate = new Date(lastIso);
        if (isNaN(endDate.getTime())) return;
        const startDate = new Date(endDate.getTime());
        if (rangeKey === '1w') startDate.setDate(startDate.getDate() - 7);
        else if (rangeKey === '1m') startDate.setMonth(startDate.getMonth() - 1);
        else if (rangeKey === '3m') startDate.setMonth(startDate.getMonth() - 3);
        else if (rangeKey === '6m') startDate.setMonth(startDate.getMonth() - 6);
        else if (rangeKey === '1y') startDate.setFullYear(startDate.getFullYear() - 1);
        const startFloor = new Date(firstIso);
        const effStart = startDate < startFloor ? startFloor : startDate;
        window.Plotly.relayout(gd, {
          'xaxis.autorange': false,
          'xaxis.range': [effStart.toISOString().slice(0, 10), lastIso.slice(0, 10)]
        });
      });
    });

    // 4. Quick Section Jump Buttons (e.g. Recent Activity -> All transactions)
    document.querySelectorAll('[data-jump-section]').forEach(function(btn) {
      btn.addEventListener('click', function() {
        const sec = btn.getAttribute('data-jump-section');
        const navBtn = document.querySelector('.nav-cloud[data-target="' + sec + '"]');
        if (navBtn) navBtn.click();
      });
    });

    // 5. Positions Ledger: Search, Filter, Sortable Columns, Jump to Stock Analysis
    const posTable = document.getElementById('ed-positions-table');
    const posSearch = document.getElementById('ed-pos-search');
    let posFilter = 'all';
    function filterPositions() {
      if (!posTable) return;
      const q = (posSearch ? posSearch.value : '').trim().toLowerCase();
      posTable.querySelectorAll('tbody tr').forEach(function(tr) {
        const sym = tr.getAttribute('data-pos-sym') || '';
        const tone = tr.getAttribute('data-pos-tone') || '';
        const matchQ = !q || sym.indexOf(q) !== -1 || (tr.textContent || '').toLowerCase().indexOf(q) !== -1;
        const matchF = posFilter === 'all' || tone === posFilter;
        tr.hidden = !(matchQ && matchF);
      });
    }
    if (posSearch) posSearch.addEventListener('input', filterPositions);
    document.querySelectorAll('[data-pos-filter]').forEach(function(btn) {
      btn.addEventListener('click', function() {
        posFilter = btn.getAttribute('data-pos-filter') || 'all';
        document.querySelectorAll('[data-pos-filter]').forEach(function(b) { b.classList.toggle('active', b === btn); });
        filterPositions();
      });
    });
    if (posTable) {
      let sortKey = 'mv';
      let sortDir = -1;
      posTable.querySelectorAll('th[data-sort-key]').forEach(function(th) {
        th.addEventListener('click', function() {
          const k = th.getAttribute('data-sort-key');
          if (k === sortKey) sortDir = -sortDir;
          else { sortKey = k; sortDir = k === 'sym' ? 1 : -1; }
          posTable.querySelectorAll('th[data-sort-key]').forEach(function(h) {
            h.classList.remove('is-asc', 'is-desc');
          });
          th.classList.add(sortDir === 1 ? 'is-asc' : 'is-desc');
          const tbody = posTable.querySelector('tbody');
          const rows = Array.from(tbody.querySelectorAll('tr'));
          rows.sort(function(a, b) {
            const av = a.getAttribute('data-sort-' + sortKey) || '';
            const bv = b.getAttribute('data-sort-' + sortKey) || '';
            if (sortKey === 'sym') return av.localeCompare(bv) * sortDir;
            return (parseFloat(av) - parseFloat(bv)) * sortDir;
          });
          rows.forEach(function(r) { tbody.appendChild(r); });
        });
      });
      posTable.querySelectorAll('[data-open-analysis]').forEach(function(btn) {
        btn.addEventListener('click', function() {
          const sym = btn.getAttribute('data-open-analysis');
          const navBtn = document.querySelector('.nav-cloud[data-target="analysis"]');
          if (navBtn) navBtn.click();
          if (sym && window.__sptCompanyAnalysis && window.__sptCompanyAnalysis.selectSymbol) {
            setTimeout(function() { window.__sptCompanyAnalysis.selectSymbol(sym); }, 80);
          }
        });
      });
    }

    // 6. Transactions Ledger: Search, Category Filter, Account Filter, CSV Export
    const txTable = document.getElementById('ed-transactions-table');
    const txSearch = document.getElementById('ed-tx-search');
    const txAccSel = document.getElementById('ed-tx-acc-select');
    const txCountEl = document.getElementById('ed-tx-count');
    let txCat = 'all';
    function filterTransactions() {
      if (!txTable) return;
      const q = (txSearch ? txSearch.value : '').trim().toLowerCase();
      const acc = txAccSel ? txAccSel.value : 'all';
      let shown = 0;
      txTable.querySelectorAll('tbody tr').forEach(function(tr) {
        const c = tr.getAttribute('data-tx-cat') || '';
        const a = tr.getAttribute('data-tx-acc') || '';
        const blob = tr.getAttribute('data-tx-search') || '';
        const ok = (!q || blob.indexOf(q) !== -1) && (txCat === 'all' || c === txCat) && (acc === 'all' || a === acc);
        tr.dataset.filterHidden = ok ? '0' : '1';
        tr.style.display = ok ? '' : 'none';
        if (ok) shown += 1;
      });
      if (txCountEl) txCountEl.textContent = String(shown);
      const wrap = document.getElementById('ed-tx-table-wrap');
      if (wrap && typeof refreshTablePagination === 'function') {
        refreshTablePagination(wrap);
      }
    }
    if (txSearch) txSearch.addEventListener('input', filterTransactions);
    if (txAccSel) txAccSel.addEventListener('change', filterTransactions);
    document.querySelectorAll('[data-tx-filter]').forEach(function(btn) {
      btn.addEventListener('click', function() {
        txCat = btn.getAttribute('data-tx-filter') || 'all';
        document.querySelectorAll('[data-tx-filter]').forEach(function(b) { b.classList.toggle('active', b === btn); });
        filterTransactions();
      });
    });
    const txCsvBtn = document.getElementById('export-tx-csv');
    if (txCsvBtn && txTable) {
      txCsvBtn.addEventListener('click', function() {
        const rows = [];
        const head = Array.from(txTable.querySelectorAll('thead th')).map(function(th) { return th.textContent.trim(); });
        rows.push(head);
        txTable.querySelectorAll('tbody tr').forEach(function(tr) {
          if (tr.dataset.filterHidden === '1') return;
          rows.push(Array.from(tr.querySelectorAll('td')).map(function(td) { return td.textContent.trim(); }));
        });
        const csv = '\ufeff' + rows.map(function(r) {
          return r.map(function(v) { return '"' + String(v).replace(/"/g, '""') + '"'; }).join(';');
        }).join('\r\n');
        const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8;' }));
        const a = document.createElement('a');
        a.href = url;
        a.download = 'transactions.csv';
        a.click();
        setTimeout(function() { URL.revokeObjectURL(url); }, 1000);
      });
    }
  })();
"""
