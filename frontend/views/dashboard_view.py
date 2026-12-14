"""Reframed 3-Zone Consumer Shopping Intelligence Workspace for PricePhantom."""

from __future__ import annotations

import html
import re
from datetime import datetime
from typing import Any, Dict, List

import altair as alt
import pandas as pd
import streamlit as st

from backend.database.connection import get_db_status
from backend.services.auditor_service import (
    add_or_update_tracked_url,
    evaluate_consumer_deal,
    get_all_tracked_products,
    get_recent_sync_logs,
    get_user_viewed_products,
    make_product_key,
    record_user_product_view,
    rescan_competitor_match,
)
from backend.services.cloud_worker import get_worker_status, run_sync_cycle_now
from frontend.components.forecast_and_cost import render_forecast_and_cost_tab
from frontend.components.peer_benchmark import render_peer_benchmark_section
from frontend.components.scraper_xray import render_scraper_xray_tab
from frontend.components.theme import get_theme_tokens, render_theme_toggle_button
from frontend.components.watchlist_showdown import render_watchlist_showdown_tab

MAX_GLOBAL_QUOTA = 50


def _format_ts(ts_val: Any) -> str:
    """Format a datetime or ISO-8601 timestamp into a readable string."""
    if not ts_val:
        return "—"
    if isinstance(ts_val, datetime):
        return ts_val.strftime("%Y-%m-%d %H:%M")
    try:
        dt = datetime.fromisoformat(str(ts_val).replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return str(ts_val)[:16]


def _render_html_table(headers: List[str], rows: List[List[str]]) -> None:
    """Render a theme-styled HTML table with zero 4-space leading indentation."""
    th_cells = "".join(f"<th>{html.escape(h)}</th>" for h in headers)
    body_rows: List[str] = []
    for row in rows:
        tds = "".join(f"<td>{html.escape(str(cell))}</td>" for cell in row)
        body_rows.append(f"<tr>{tds}</tr>")
    tbody_html = (
        "".join(body_rows)
        if body_rows
        else f'<tr><td colspan="{len(headers)}">No records available yet.</td></tr>'
    )
    table_html = (
        '<div class="pp-table-wrap">'
        '<table class="pp-html-table">'
        f"<thead><tr>{th_cells}</tr></thead>"
        f"<tbody>{tbody_html}</tbody>"
        "</table>"
        "</div>"
    )
    st.markdown(table_html, unsafe_allow_html=True)


def _markdown_bold_to_html(text: str) -> str:
    """Safely escape HTML while preserving **bold** spans."""
    escaped = html.escape(text)
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)


def _short_verdict_word(badge_tone: str) -> str:
    return {
        "buy": "BUY",
        "wait": "WAIT",
        "skip": "SKIP",
        "fair": "FAIR",
    }.get(badge_tone, "FAIR")


def _render_top_command_bar(
    products_count: int,
    worker: Dict[str, Any],
    user_email: str,
    username: str,
) -> None:
    """Zone 1: Full-width Top Command Bar with inline URL audit form and no-wrap controls."""
    with st.container(border=True, key="pp_cmd_bar"):
        col_brand, col_url, col_audit_btn, col_status, col_theme, col_signout = st.columns(
            [1.75, 2.25, 1.0, 1.5, 1.05, 0.85],
            vertical_alignment="center",
        )
        with col_brand:
            st.markdown(
                '<h1 class="pp-header-title">🛡️ PricePhantom</h1>'
                '<p class="pp-header-sub">Real-Time Deceptive Pricing &amp; Market Value Auditor</p>',
                unsafe_allow_html=True,
            )
        with col_url:
            audit_url = st.text_input(
                "Audit URL",
                key="audit_url_input",
                placeholder="Paste Amazon India or Flipkart product URL...",
                label_visibility="collapsed",
            )
        with col_audit_btn:
            if st.button("Audit Product", type="primary", key="pp_top_audit_btn", use_container_width=True):
                if not audit_url.strip():
                    st.warning("Paste an Amazon or Flipkart URL.")
                else:
                    with st.spinner("Auditing live price & matching competitor..."):
                        res = add_or_update_tracked_url(
                            raw_url=audit_url.strip(),
                            user_email=user_email,
                            username=username,
                        )
                    if res.get("ok"):
                        st.session_state["pending_selected_product_key"] = res["product_key"]
                        st.session_state["clear_audit_inputs"] = True
                        st.session_state.pop("_last_recorded_view_key", None)
                        st.session_state["last_audit_banner"] = (
                            f"Audited: {res['document']['title'][:65]}"
                        )
                        st.rerun()
                    else:
                        st.error(res.get("error") or "Audit failed.")
        with col_status:
            w_state = "Active" if str(worker.get("status", "ACTIVE")).upper() == "ACTIVE" else "Paused"
            st.markdown(
                f'<div style="text-align:center;">'
                f'<span class="pp-nowrap-pill">● Watchdog {html.escape(w_state)} • {products_count}/{MAX_GLOBAL_QUOTA}</span>'
                f"</div>",
                unsafe_allow_html=True,
            )
        with col_theme:
            render_theme_toggle_button()
        with col_signout:
            if st.button("Sign Out", key="pp_signout_btn", use_container_width=True):
                st.session_state.pop("auth_user", None)
                st.session_state.pop("_last_recorded_view_key", None)
                st.rerun()


def _render_hero_banner(doc: Dict[str, Any]) -> None:
    """Render the compact Product Hero Header inside the right workspace."""
    title = html.escape(doc.get("title") or "Untitled Product")
    platform = html.escape(doc.get("platform") or "Marketplace")
    product_id = html.escape(doc.get("product_id") or "N/A")
    updated = html.escape(_format_ts(doc.get("updated_at", "")))

    banner_html = (
        '<div class="pp-hero-banner">'
        '<div class="pp-hero-meta">'
        f'<span class="pp-pill">🏪 {platform}</span>'
        f'<span class="pp-pill">🆔 {product_id}</span>'
        f'<span class="pp-pill">🕒 Last Audited: {updated}</span>'
        "</div>"
        f'<h2 class="pp-hero-title">{title}</h2>'
        "</div>"
    )
    st.markdown(banner_html, unsafe_allow_html=True)


def _render_verdict_card(audit: Dict[str, Any], tokens: Dict[str, str]) -> None:
    """Render the Consumer Verdict Banner with concise bullet insights."""
    tone = audit.get("badge_tone", "fair")
    bg = tokens.get(f"verdict_{tone}_bg", tokens["verdict_fair_bg"])
    border = tokens.get(f"verdict_{tone}_border", tokens["verdict_fair_border"])
    text_col = tokens.get(f"verdict_{tone}_text", tokens["verdict_fair_text"])

    verdict_display = audit["verdict"]
    if verdict_display == "BUY NOW — GENUINE 30-DAY LOW":
        verdict_display = "BUY — GENUINE DEAL"
    elif verdict_display == "SKIP — PRE-SALE PRICE HIKE":
        verdict_display = "SKIP — PRE-SALE HIKE"

    verdict_label = html.escape(verdict_display)
    headline = html.escape(audit["headline"])
    items_html = "".join(
        f"<li>{_markdown_bold_to_html(item)}</li>"
        for item in audit.get("takeaways", [])
    )

    verdict_html = (
        f'<div class="pp-verdict-card" style="background:{bg}; border:1px solid {border};">'
        f'<span class="pp-verdict-badge" style="background:{border}; color:{text_col};">{verdict_label}</span>'
        f'<div class="pp-verdict-headline">{headline}</div>'
        f'<ul class="pp-verdict-list">{items_html}</ul>'
        "</div>"
    )
    st.markdown(verdict_html, unsafe_allow_html=True)


def _render_kpi_boxes(doc: Dict[str, Any], audit: Dict[str, Any]) -> None:
    """Render 4 KPI Cards: Today's Store Price, 30-Day Lowest, 30-Day Typical Price, Claimed MRP."""
    curr = doc.get("currency_symbol", "₹")
    price = audit["price"]
    min_30d = audit["min_30d"]
    typical_30d = audit["typical_30d"]
    mrp = audit["mrp"]
    claimed_pct = audit["claimed_discount_pct"]
    real_pct = audit["real_discount_pct"]
    markup = audit["mrp_markup_ratio"]

    c1, c2, c3, c4 = st.columns(4, gap="medium")
    kpis = [
        (
            c1,
            "TODAY'S STORE PRICE",
            f"{curr}{price:,.0f}",
            f"Real vs Typical: {'-' if real_pct >= 0 else '+'}{abs(real_pct):.1f}%",
        ),
        (
            c2,
            "30-DAY LOWEST",
            f"{curr}{min_30d:,.0f}",
            "At 30-day floor" if price <= min_30d * 1.005 else f"{curr}{(price - min_30d):,.0f} above low",
        ),
        (
            c3,
            "30-DAY TYPICAL PRICE",
            f"{curr}{typical_30d:,.0f}",
            f"Range max: {curr}{audit['max_30d']:,.0f}",
        ),
        (
            c4,
            "CLAIMED MRP",
            f"{curr}{mrp:,.0f}",
            f"{claimed_pct:.1f}% off badge (M={markup:.2f}x)",
        ),
    ]

    for col, label, val, sub in kpis:
        with col:
            st.markdown(
                f'<div class="pp-kpi-card">'
                f'<div class="pp-kpi-label">{html.escape(label)}</div>'
                f'<div class="pp-kpi-value">{html.escape(val)}</div>'
                f'<div class="pp-kpi-sub">{html.escape(sub)}</div>'
                f"</div>",
                unsafe_allow_html=True,
            )


def _render_cross_platform_cards(
    doc: Dict[str, Any],
    audit: Dict[str, Any],
    user_email: str,
) -> None:
    """Render upgraded Cross-Platform Store Price Comparison cards with full wrapping & similarity badge."""
    st.markdown("#### Cross-Platform Store Price Comparison")
    left_card, right_card = st.columns(2, gap="medium")

    curr = doc.get("currency_symbol", "₹")
    platform = doc.get("platform", "Primary Store")
    price = audit["price"]
    mrp = audit["mrp"]
    product_url = doc.get("url") or "https://www.amazon.in/"
    comp = doc.get("competitor_match") or {}
    comp_store = comp.get("competitor_platform") or ("Amazon India" if platform == "Flipkart" else "Flipkart")
    comp_search_url = comp.get("search_url") or (
        "https://www.amazon.in/" if comp_store == "Amazon India" else "https://www.flipkart.com/"
    )
    comp_target_url = comp.get("product_url") or comp_search_url

    with left_card:
        with st.container(border=True, key="pp_card_store_left"):
            st.markdown(
                f'<div class="pp-store-title">{html.escape(platform)} (Audited Listing)</div>'
                f'<div class="pp-store-price">{html.escape(curr)}{price:,.0f}</div>'
                f'<div class="pp-store-sub">'
                f"MRP: {html.escape(curr)}{mrp:,.0f} · {audit['claimed_discount_pct']:.1f}% claimed off<br/>"
                f"{html.escape(doc.get('title') or '')}"
                f"</div>",
                unsafe_allow_html=True,
            )
            st.link_button(
                f"Open on {platform} ↗",
                url=product_url,
                use_container_width=True,
            )

    with right_card:
        with st.container(border=True, key="pp_card_store_right"):
            sim_badge_html = ""
            if comp.get("found") and comp.get("price"):
                comp_price = float(comp["price"])
                comp_curr = comp.get("currency_symbol", curr)
                conf = float(comp.get("confidence_pct") or 0.0)
                if conf >= 70.0:
                    sim_badge_html = f'<span class="pp-sim-badge-high">✓ High Match ({conf:.0f}% ≥70%)</span>'
                elif conf >= 60.0:
                    sim_badge_html = f'<span class="pp-sim-badge-mid">● Moderate Match ({conf:.0f}%)</span>'
                else:
                    sim_badge_html = (
                        f'<span class="pp-sim-badge-low">⚠️ Low Match Similarity ({conf:.0f}% &lt;60%) '
                        f"— Verify Exact Model/Variant</span>"
                    )

                delta = round(comp_price - price, 2)
                if delta > 1:
                    delta_text = f"{comp_curr}{delta:,.0f} pricier than {platform}"
                elif delta < -1:
                    delta_text = f"Save {comp_curr}{abs(delta):,.0f} on {comp_store}"
                else:
                    delta_text = f"Same price as {platform}"
                price_disp = f"{comp_curr}{comp_price:,.0f}"
                matched_title = comp.get("title") or ""
                sub_line = f"{delta_text}" + (f" · {matched_title}" if matched_title else "")
            else:
                price_disp = "No Match Loaded"
                sub_line = comp.get("error") or f"Click Scan Price Now or search {comp_store} directly."

            st.markdown(
                f'<div class="pp-store-title">{html.escape(comp_store)} (Competitor Watch)</div>'
                f'<div class="pp-store-price">{html.escape(price_disp)}</div>'
                f"{sim_badge_html}"
                f'<div class="pp-store-sub">{html.escape(sub_line)}</div>',
                unsafe_allow_html=True,
            )

            btn_col1, btn_col2 = st.columns(2, gap="small")
            with btn_col1:
                link_label = f"Open {comp_store} ↗" if comp.get("found") else f"Search {comp_store} ↗"
                st.link_button(link_label, url=comp_target_url, use_container_width=True)
            with btn_col2:
                if st.button(
                    "Scan Price Now",
                    key=f"scan_comp_{doc.get('product_id')}",
                    use_container_width=True,
                ):
                    with st.spinner(f"Scanning {comp_store} for live match..."):
                        rescan_competitor_match(
                            platform=doc["platform"],
                            product_id=doc["product_id"],
                            user_email=user_email,
                        )
                    st.rerun()


def _render_price_chart(doc: Dict[str, Any], audit: Dict[str, Any], tokens: Dict[str, str]) -> None:
    """Render Altair dual-line 30-Day Price Movement Chart directly on Tab 1."""
    st.markdown("#### 30-Day Price Movement Chart")
    history = doc.get("price_history") or []
    if not history:
        st.info("No historical price points recorded yet.")
        return

    rows = []
    typical_30d = float(audit["typical_30d"])
    for idx, pt in enumerate(history[-35:]):
        ts_raw = pt.get("timestamp", "")
        if isinstance(ts_raw, datetime):
            dt = ts_raw
        else:
            try:
                dt = datetime.fromisoformat(str(ts_raw).replace("Z", "+00:00"))
            except ValueError:
                dt = datetime.now()
        rows.append(
            {
                "Date": dt,
                "Order": idx,
                "Actual Selling Price": float(pt.get("price") or 0.0),
                "30-Day Typical Price": typical_30d,
            }
        )

    df = pd.DataFrame(rows).sort_values("Date")
    melted = df.melt(
        id_vars=["Date"],
        value_vars=["Actual Selling Price", "30-Day Typical Price"],
        var_name="Series",
        value_name="Price",
    )

    axis_color = tokens["chart_axis"]
    grid_color = tokens["chart_grid"]
    curr = doc.get("currency_symbol", "₹")

    min_y = max(0.0, float(df[["Actual Selling Price", "30-Day Typical Price"]].min().min()) * 0.94)
    max_y = float(df[["Actual Selling Price", "30-Day Typical Price"]].max().max()) * 1.04
    if max_y <= min_y:
        max_y = min_y + 100.0

    chart = (
        alt.Chart(melted)
        .mark_line(point=True, strokeWidth=2.6)
        .encode(
            x=alt.X(
                "Date:T",
                title="Date",
                axis=alt.Axis(
                    format="%b %d",
                    labelColor=axis_color,
                    titleColor=axis_color,
                    tickColor=axis_color,
                    domainColor=axis_color,
                    gridColor=grid_color,
                ),
            ),
            y=alt.Y(
                "Price:Q",
                title=f"Price ({curr})",
                scale=alt.Scale(domain=[min_y, max_y]),
                axis=alt.Axis(
                    labelColor=axis_color,
                    titleColor=axis_color,
                    tickColor=axis_color,
                    domainColor=axis_color,
                    gridColor=grid_color,
                ),
            ),
            color=alt.Color(
                "Series:N",
                scale=alt.Scale(
                    domain=["Actual Selling Price", "30-Day Typical Price"],
                    range=[tokens["chart_line_actual"], tokens["chart_line_typical"]],
                ),
                legend=alt.Legend(
                    orient="top",
                    title=None,
                    labelColor=axis_color,
                ),
            ),
            strokeDash=alt.StrokeDash(
                "Series:N",
                scale=alt.Scale(
                    domain=["Actual Selling Price", "30-Day Typical Price"],
                    range=[[1, 0], [6, 4]],
                ),
                legend=None,
            ),
            tooltip=[
                alt.Tooltip("Date:T", title="Timestamp", format="%Y-%m-%d %H:%M"),
                alt.Tooltip("Series:N", title="Metric"),
                alt.Tooltip("Price:Q", title=f"Price ({curr})", format=",.2f"),
            ],
        )
        .properties(height=290)
        .configure(background="transparent")
        .configure_view(strokeWidth=0)
    )

    with st.container(border=True, key="pp_card_chart"):
        st.altair_chart(chart, use_container_width=True)


def _render_raw_logs_tabs(doc: Dict[str, Any], user_email: str) -> None:
    """Render raw price snapshot log, viewed products history, and watchdog logs."""
    tab_snapshots, tab_viewed, tab_logs = st.tabs(
        [
            "MongoDB Price Snapshot Log",
            "Your Viewed Products History",
            "Cloud Watchdog & Alert Logs",
        ]
    )

    with tab_snapshots:
        curr = doc.get("currency_symbol", "₹")
        history = list(reversed(doc.get("price_history") or []))[:30]
        rows: List[List[str]] = []
        for entry in history:
            p = float(entry.get("price") or 0.0)
            m = max(float(entry.get("mrp") or p), p)
            disc = ((m - p) / m * 100.0) if m > p > 0 else 0.0
            rows.append(
                [
                    _format_ts(entry.get("timestamp", "")),
                    f"{curr}{p:,.2f}",
                    f"{curr}{m:,.2f}",
                    f"{disc:.1f}%",
                    entry.get("source") or "Snapshot",
                ]
            )
        _render_html_table(
            ["Timestamp (UTC)", "Selling Price", "MRP", "Claimed Discount", "Capture Source"],
            rows,
        )

    with tab_viewed:
        viewed_items = get_user_viewed_products(user_email=user_email, limit=30)
        viewed_rows: List[List[str]] = []
        for item in viewed_items:
            c_sym = item.get("currency_symbol", "₹")
            sp = float(item.get("selling_price") or 0.0)
            mrp = float(item.get("mrp") or sp)
            comp_p = item.get("competitor_price")
            comp_str = (
                f"{item.get('competitor_platform', '')}: {c_sym}{float(comp_p):,.0f}"
                if comp_p
                else "—"
            )
            viewed_rows.append(
                [
                    _format_ts(item.get("last_viewed_at")),
                    item.get("platform", ""),
                    (item.get("title") or item.get("product_id", ""))[:46],
                    f"{c_sym}{sp:,.0f} (MRP {c_sym}{mrp:,.0f})",
                    comp_str,
                    item.get("verdict", ""),
                    str(item.get("view_count", 1)),
                ]
            )
        _render_html_table(
            [
                "Last Viewed (UTC)",
                "Store",
                "Product",
                "Price / MRP",
                "Competitor",
                "Verdict",
                "Views",
            ],
            viewed_rows,
        )

    with tab_logs:
        logs = get_recent_sync_logs(limit=30)
        log_rows = [
            [
                _format_ts(item.get("timestamp", "")),
                item.get("event_type", "EVENT"),
                (item.get("product") or "")[:48],
                item.get("details", ""),
            ]
            for item in logs
        ]
        _render_html_table(
            ["Timestamp (UTC)", "Event Type", "Product", "Details"],
            log_rows,
        )


def render_dashboard_view() -> None:
    """Render the 3-Zone Consumer Shopping Intelligence Workspace."""
    tokens = get_theme_tokens()

    auth_user = st.session_state.get("auth_user") or {}
    user_email = (auth_user.get("email") or "").strip().lower()
    username = (auth_user.get("username") or "").strip().lower()

    if st.session_state.pop("clear_audit_inputs", False):
        st.session_state["audit_url_input"] = ""

    products = get_all_tracked_products(user_email=user_email, username=username)
    key_to_doc: Dict[str, Dict[str, Any]] = {
        make_product_key(p["platform"], p["product_id"]): p for p in products
    }
    ordered_keys = list(key_to_doc.keys())

    pending_key = st.session_state.pop("pending_selected_product_key", None)
    if pending_key and pending_key in key_to_doc:
        st.session_state["selected_product_key"] = pending_key
    elif (
        "selected_product_key" not in st.session_state
        or st.session_state["selected_product_key"] not in key_to_doc
    ):
        st.session_state["selected_product_key"] = ordered_keys[0]

    worker = get_worker_status()

    # ------------------------------------------------------------------
    # ZONE 1: Full-Width Top Command Bar
    # ------------------------------------------------------------------
    _render_top_command_bar(
        products_count=len(products),
        worker=worker,
        user_email=user_email,
        username=username,
    )

    if "last_audit_banner" in st.session_state:
        st.success(st.session_state.pop("last_audit_banner"))

    st.markdown('<div style="height:0.6rem;"></div>', unsafe_allow_html=True)

    # ------------------------------------------------------------------
    # ZONES 2 & 3: Left Watchlist Rail (~27%) & Right 4-Tab Workspace (~73%)
    # ------------------------------------------------------------------
    left_rail, right_workspace = st.columns([0.27, 0.73], gap="large")

    with left_rail:
        # Compact User Card
        with st.container(border=True, key="pp_card_user_rail"):
            u_name = html.escape(auth_user.get("name") or auth_user.get("full_name") or "Consumer")
            u_handle = html.escape(username)
            tracked_count = len(products)
            st.markdown(
                f'<div class="pp-user-badge">'
                f'<div style="font-size:1rem; font-weight:800; color:var(--text-heading);">👤 {u_name}</div>'
                f'<div style="font-size:0.86rem; color:var(--text-body);">@{u_handle}</div>'
                f"</div>",
                unsafe_allow_html=True,
            )
            st.progress(min(1.0, tracked_count / float(MAX_GLOBAL_QUOTA)))
            st.caption(f"Tracked Watchlist Quota: {tracked_count} / {MAX_GLOBAL_QUOTA}")

        st.markdown('<div style="height:0.5rem;"></div>', unsafe_allow_html=True)

        # Compact Watchlist Panel (Filter + Search + 340px Scrollable Single-Row Buttons)
        with st.container(border=True, key="pp_card_watchlist_rail"):
            st.markdown("#### Saved Watchlist")
            verdict_filter = st.radio(
                "Filter Verdict",
                options=["All", "BUY", "WAIT", "SKIP"],
                horizontal=True,
                key="wl_verdict_filter",
                label_visibility="collapsed",
            )
            search_kw = st.text_input(
                "Search Watchlist",
                key="wl_search_query",
                placeholder="Filter saved items...",
                label_visibility="collapsed",
            ).strip().lower()

            active_key = st.session_state["selected_product_key"]
            with st.container(height=340, border=False):
                shown_count = 0
                for k in ordered_keys:
                    item = key_to_doc[k]
                    item_audit = evaluate_consumer_deal(item)
                    v_word = _short_verdict_word(item_audit["badge_tone"])

                    if verdict_filter != "All" and v_word != verdict_filter:
                        continue

                    full_title = (item.get("title") or item["product_id"]).strip()
                    if search_kw and search_kw not in full_title.lower() and search_kw not in item.get("platform", "").lower():
                        continue

                    shown_count += 1
                    curr_s = item.get("currency_symbol", "₹")
                    item_price = float(item_audit["price"])
                    short_t = (full_title[:25].rstrip() + "...") if len(full_title) > 28 else full_title
                    row_label = f"[{v_word}] {short_t} — {curr_s}{item_price:,.0f}"
                    is_active = k == active_key
                    btn_key = (
                        f"wl_active_{item['platform']}_{item['product_id']}"
                        if is_active
                        else f"wl_item_{item['platform']}_{item['product_id']}"
                    )

                    if st.button(row_label, key=btn_key, use_container_width=True):
                        st.session_state["selected_product_key"] = k
                        st.rerun()

                if shown_count == 0:
                    st.caption("No saved items match the current filter.")

        st.markdown('<div style="height:0.5rem;"></div>', unsafe_allow_html=True)

        # Compact Cloud Background Watchdog Card immediately below the 340px Watchlist box
        with st.container(border=True, key="pp_card_watchdog_rail"):
            st.markdown("#### Cloud Background Watchdog")
            db_status = get_db_status()
            db_label = (
                f"Atlas ({db_status['db_name']})"
                if db_status["connected"]
                else "Session Fallback"
            )
            st.markdown(
                f'<div style="font-size:0.9rem; line-height:1.55; color:var(--text-body); margin-bottom:0.65rem;">'
                f'<strong>Daemon:</strong> <span class="pp-nowrap-pill">● {html.escape(worker["status"])}</span><br/>'
                f'<strong>Interval:</strong> {worker["interval_sec"]}s · <strong>DB:</strong> {html.escape(db_label)}<br/>'
                f'<strong>Last Run:</strong> {html.escape(_format_ts(worker.get("last_run_at") or ""))}'
                f"</div>",
                unsafe_allow_html=True,
            )
            if st.button("Run Cloud Sync Now", key="pp_run_sync_now_btn", use_container_width=True):
                with st.spinner("Running live cloud watchdog sync across watchlist..."):
                    sync_res = run_sync_cycle_now(trigger="Manual")
                if sync_res.get("ok"):
                    st.success(sync_res["message"])
                    st.rerun()
                else:
                    st.info(sync_res.get("message", "Sync cycle skipped."))

    with right_workspace:
        active_doc = key_to_doc[st.session_state["selected_product_key"]]
        audit = evaluate_consumer_deal(active_doc)

        # Persist viewed product record for this specific user in MongoDB `viewed_products`
        view_token = f"{user_email}::{active_doc['platform']}::{active_doc['product_id']}::{active_doc.get('updated_at')}"
        if st.session_state.get("_last_recorded_view_key") != view_token:
            record_user_product_view(auth_user, active_doc, audit)
            st.session_state["_last_recorded_view_key"] = view_token

        _render_hero_banner(active_doc)

        tab1, tab2, tab3, tab4 = st.tabs(
            [
                "📊 Deal Check & Price History",
                "🕷️ Live Web Scraper & DataFrame (df)",
                "🧮 Final Checkout Cost & 7-Day Forecast",
                "⚖️ Saved Watchlist Ranking & Alerts",
            ]
        )

        with tab1:
            st.markdown(
                '<div class="pp-tab-banner">'
                "Checks whether today's discount badge is genuine or an inflated-MRP trick, "
                "compares Amazon vs. Flipkart, and plots the 30-day price history."
                "</div>",
                unsafe_allow_html=True,
            )
            _render_verdict_card(audit, tokens)
            _render_kpi_boxes(active_doc, audit)
            st.markdown('<div style="height:0.8rem;"></div>', unsafe_allow_html=True)
            _render_cross_platform_cards(active_doc, audit, user_email=user_email)
            st.markdown('<div style="height:0.8rem;"></div>', unsafe_allow_html=True)
            _render_price_chart(active_doc, audit, tokens)
            st.markdown('<div style="height:0.6rem;"></div>', unsafe_allow_html=True)
            with st.expander("View Raw Price Snapshot & Watchdog Logs", expanded=False):
                _render_raw_logs_tabs(active_doc, user_email=user_email)

        with tab2:
            st.markdown(
                '<div class="pp-tab-banner">'
                "Watch live web scraping in action—inspect raw HTML selectors turning into structured "
                "Pandas DataFrames (df) and download the scraped tables as CSV."
                "</div>",
                unsafe_allow_html=True,
            )
            render_scraper_xray_tab(active_doc if ordered_keys else None)
            st.divider()
            render_peer_benchmark_section(active_doc=active_doc, tokens=tokens)

        with tab3:
            render_forecast_and_cost_tab(
                active_doc=active_doc,
                audit=audit,
                user_email=user_email,
                tokens=tokens,
            )

        with tab4:
            render_watchlist_showdown_tab(
                products=products,
                user_email=user_email,
                tokens=tokens,
            )
