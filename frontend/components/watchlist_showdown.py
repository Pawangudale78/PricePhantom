"""Tab 4: Saved Watchlist Ranking, Percent-Scale Deal Chart, and Target Alerts."""

from __future__ import annotations

import html
from typing import Any, Dict, List

import altair as alt
import pandas as pd
import streamlit as st

from backend.services.alerts_service import delete_price_alert, list_user_price_alerts
from backend.services.auditor_service import evaluate_consumer_deal


def compute_honest_deal_score(doc: Dict[str, Any], audit: Dict[str, Any]) -> int:
    """Compute a 0-100 Honest Deal Score from 30D floor proximity, spike absence, and MRP ratio."""
    price = float(audit.get("price") or 0.0)
    min_30d = float(audit.get("min_30d") or price or 1.0)
    typical_30d = float(audit.get("typical_30d") or price or 1.0)
    markup = float(audit.get("mrp_markup_ratio") or 1.0)

    if price <= 0 or min_30d <= 0:
        floor_pts = 20.0
    else:
        pct_above_floor = max(0.0, (price - min_30d) / min_30d)
        floor_pts = max(0.0, 45.0 * (1.0 - min(1.0, pct_above_floor / 0.15)))

    if typical_30d <= 0:
        spike_pts = 15.0
    else:
        ratio_vs_typ = (price - typical_30d) / typical_30d
        if ratio_vs_typ <= 0:
            spike_pts = 30.0
        else:
            spike_pts = max(0.0, 30.0 * (1.0 - min(1.0, ratio_vs_typ / 0.10)))

    if markup <= 1.35:
        mrp_pts = 25.0
    elif markup >= 3.0:
        mrp_pts = 4.0
    else:
        mrp_pts = 25.0 - ((markup - 1.35) / (3.0 - 1.35)) * 21.0

    return int(round(max(0.0, min(100.0, floor_pts + spike_pts + mrp_pts))))


def _short_verdict_label(badge_tone: str) -> str:
    return {
        "buy": "BUY",
        "wait": "WAIT",
        "skip": "SKIP",
        "fair": "FAIR",
    }.get(badge_tone, "FAIR")


def _deal_color_bucket(badge_tone: str, vs_typical_pct: float) -> str:
    if badge_tone == "skip" or vs_typical_pct > 4.0:
        return "Price Hike (SKIP)"
    if badge_tone == "wait":
        return "Inflated MRP Trap (WAIT)"
    if vs_typical_pct <= 0.0:
        return "Discount Below Typical (BUY/FAIR)"
    return "Normal Market Price"


def render_watchlist_showdown_tab(
    products: List[Dict[str, Any]],
    user_email: str,
    tokens: Dict[str, str],
) -> None:
    """Render Tab 4: Saved Watchlist Ranking, Percentage Comparison Chart, and Alerts."""
    st.markdown(
        '<div class="pp-tab-banner">'
        "Compares all products in your saved watchlist side-by-side to highlight genuine deals "
        "and flag fake MRP markups."
        "</div>",
        unsafe_allow_html=True,
    )

    if not products:
        st.info("No audited products in your watchlist yet.")
        return

    rows: List[Dict[str, Any]] = []
    live_prices_by_key: Dict[str, float] = {}
    total_cross_savings = 0.0
    trap_count = 0

    for doc in products:
        audit = evaluate_consumer_deal(doc)
        score = compute_honest_deal_score(doc, audit)
        price = float(audit["price"])
        typical_30d = float(audit["typical_30d"])
        min_30d = float(audit["min_30d"])
        platform = doc.get("platform", "Store")
        pid = doc.get("product_id", "")
        live_prices_by_key[f"{platform}::{pid}"] = price

        # Negative % means cheaper than 30-day typical; positive % means pricier
        vs_typical_pct = (
            round(((price - typical_30d) / typical_30d) * 100.0, 1)
            if typical_30d > 0
            else 0.0
        )

        comp = doc.get("competitor_match") or {}
        if comp.get("found") and comp.get("price"):
            diff = price - float(comp["price"])
            if diff > 0:
                total_cross_savings += diff

        if audit.get("badge_tone") == "wait":
            trap_count += 1

        short_title = (doc.get("title") or pid)[:48]
        short_plat = "Amazon" if "Amazon" in platform else ("Flipkart" if "Flipkart" in platform else platform)

        rows.append(
            {
                "Verdict": _short_verdict_label(audit["badge_tone"]),
                "Deal Score": int(score),
                "Product": short_title,
                "Platform": short_plat,
                "Today (₹)": round(price, 0),
                "30D Low (₹)": round(min_30d, 0),
                "30D Typical (₹)": round(typical_30d, 0),
                "Vs Typical %": vs_typical_pct,
                "Color Bucket": _deal_color_bucket(audit["badge_tone"], vs_typical_pct),
            }
        )

    df_showdown = pd.DataFrame(rows).sort_values("Deal Score", ascending=False).reset_index(drop=True)
    top_row = df_showdown.iloc[0]

    # Top 3 Summary KPI Cards
    k1, k2, k3 = st.columns(3, gap="medium")
    kpis = [
        (
            k1,
            "Top Honest Deal",
            f"{int(top_row['Deal Score'])}/100",
            f"{top_row['Product'][:38]} ({top_row['Platform']})",
        ),
        (
            k2,
            "Potential Cross-Store Savings",
            f"₹{total_cross_savings:,.0f}",
            "Across matched Amazon/Flipkart items",
        ),
        (
            k3,
            "Inflated MRP Traps Detected",
            str(trap_count),
            f"Out of {len(df_showdown)} audited products",
        ),
    ]
    for col, label, val, sub in kpis:
        with col:
            st.markdown(
                f'<div class="pp-kpi-card">'
                f'<div class="pp-kpi-label">{html.escape(label)}</div>'
                f'<div class="pp-kpi-value" style="font-size:1.65rem;">{html.escape(val)}</div>'
                f'<div class="pp-kpi-sub">{html.escape(sub)}</div>'
                f"</div>",
                unsafe_allow_html=True,
            )

    st.markdown('<div style="height:0.75rem;"></div>', unsafe_allow_html=True)

    display_cols = [
        "Verdict",
        "Deal Score",
        "Product",
        "Platform",
        "Today (₹)",
        "30D Low (₹)",
        "30D Typical (₹)",
        "Vs Typical %",
    ]
    st.markdown("#### Watchlist Deal Comparison Table")
    st.dataframe(
        df_showdown[display_cols],
        use_container_width=True,
        hide_index=True,
        column_config={
            "Verdict": st.column_config.TextColumn("Verdict", width="small"),
            "Deal Score": st.column_config.NumberColumn("Deal Score", format="%d/100", width="small"),
            "Product": st.column_config.TextColumn("Product", width="medium"),
            "Platform": st.column_config.TextColumn("Platform", width="small"),
            "Today (₹)": st.column_config.NumberColumn("Today (₹)", format="₹%,.0f", width="small"),
            "30D Low (₹)": st.column_config.NumberColumn("30D Low (₹)", format="₹%,.0f", width="small"),
            "30D Typical (₹)": st.column_config.NumberColumn("30D Typical (₹)", format="₹%,.0f", width="small"),
            "Vs Typical %": st.column_config.NumberColumn("Vs Typical %", format="%+.1f%%", width="small"),
        },
    )

    st.markdown("#### Price Difference vs. 30-Day Typical (%) — Best Deals to Worst")
    df_chart = df_showdown.sort_values("Vs Typical %", ascending=True).copy()
    axis_color = tokens["chart_axis"]
    grid_color = tokens["chart_grid"]

    bars = (
        alt.Chart(df_chart)
        .mark_bar(cornerRadiusTopRight=5, cornerRadiusBottomRight=5)
        .encode(
            y=alt.Y(
                "Product:N",
                sort=alt.EncodingSortField(field="Vs Typical %", order="ascending"),
                title=None,
                axis=alt.Axis(labelColor=axis_color, labelLimit=220),
            ),
            x=alt.X(
                "Vs Typical %:Q",
                title="Price Difference vs. 30-Day Typical (%)",
                axis=alt.Axis(labelColor=axis_color, titleColor=axis_color, gridColor=grid_color),
            ),
            color=alt.Color(
                "Color Bucket:N",
                scale=alt.Scale(
                    domain=[
                        "Discount Below Typical (BUY/FAIR)",
                        "Normal Market Price",
                        "Inflated MRP Trap (WAIT)",
                        "Price Hike (SKIP)",
                    ],
                    range=["#1E88E5", "#64B5F6", "#F59E0B", "#DC2626"],
                ),
                legend=alt.Legend(orient="top", title=None, labelColor=axis_color),
            ),
            tooltip=[
                alt.Tooltip("Product:N", title="Product"),
                alt.Tooltip("Platform:N", title="Store"),
                alt.Tooltip("Today (₹):Q", title="Today's Price", format=",.0f"),
                alt.Tooltip("30D Typical (₹):Q", title="30D Typical", format=",.0f"),
                alt.Tooltip("Vs Typical %:Q", title="Vs Typical (%)", format="+.1f"),
                alt.Tooltip("Deal Score:Q", title="Honest Deal Score"),
                alt.Tooltip("Verdict:N", title="Verdict"),
            ],
        )
    )

    zero_rule = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(color=axis_color, strokeDash=[4, 4]).encode(x="x:Q")

    chart_height = max(220, min(440, 48 * len(df_chart) + 60))
    pct_chart = (
        alt.layer(bars, zero_rule)
        .properties(height=chart_height)
        .configure(background="transparent")
        .configure_view(strokeWidth=0)
    )

    with st.container(border=True, key="pp_card_showdown_chart"):
        st.altair_chart(pct_chart, use_container_width=True)

    st.divider()
    st.markdown("#### Triggered & Active Target-Price Alerts (`price_alerts`)")
    alerts = list_user_price_alerts(user_email=user_email, live_prices_by_key=live_prices_by_key)
    if not alerts:
        st.info("No target-price alerts configured yet. Set one in **Tab 3 — Final Checkout Cost & 7-Day Forecast**.")
        return

    for idx, al in enumerate(alerts):
        triggered = bool(al.get("triggered"))
        badge = "🟢 TRIGGERED" if triggered else "🔵 ACTIVE"
        c_info, c_del = st.columns([4.4, 1.0], vertical_alignment="center")
        with c_info:
            st.markdown(
                f"**{badge}** · **{al.get('platform')}** · {(al.get('title') or al.get('product_id'))[:65]}  \n"
                f"Target: **₹{float(al.get('target_price', 0)):,.0f}** · "
                f"Current Price: **₹{float(al.get('current_price', 0)):,.0f}**"
            )
        with c_del:
            if st.button(
                "Delete",
                key=f"del_tab4_alert_{idx}_{al.get('platform')}_{al.get('product_id')}",
                use_container_width=True,
            ):
                delete_price_alert(user_email, str(al.get("platform")), str(al.get("product_id")))
                st.rerun()
