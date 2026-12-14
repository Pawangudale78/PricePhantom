"""Tab 2: True Landed-Cost Simulator, 7-Day Price-Drop Forecaster, and Target Alerts."""

from __future__ import annotations

import html
import math
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

from backend.services.alerts_service import (
    create_price_alert,
    delete_price_alert,
    list_user_price_alerts,
)


def _compute_net_checkout(
    base_price: float,
    delivery_fee: float,
    bank_discount_pct: float,
    flat_coupon: float,
) -> float:
    """Compute true net checkout price after shipping, bank discount, and coupon."""
    if base_price <= 0:
        return 0.0
    bank_savings = base_price * (bank_discount_pct / 100.0)
    net = base_price + delivery_fee - bank_savings - flat_coupon
    return round(max(0.0, net), 2)


def _build_cart_tips(
    audited_store: str,
    audited_price: float,
    audited_delivery: float,
    audited_bank_pct: float,
    comp_store: str,
    comp_price: float | None,
    comp_confidence: float,
    comp_found: bool,
    curr: str,
) -> List[str]:
    """Generate practical consumer checkout tips based on cart math & match confidence."""
    tips: List[str] = []
    if audited_bank_pct >= 10 and audited_price < 5000:
        tips.append(
            f"10%+ instant bank card offers on {audited_store} typically require a {curr}5,000+ minimum spend — verify card T&Cs at checkout."
        )
    if audited_price < 500 and audited_delivery > 0:
        tips.append(
            f"Item is below {curr}500 ({curr}{audited_price:,.0f}); bundling a small essential can waive the {curr}{audited_delivery:,.0f} delivery fee."
        )
    if comp_found and comp_price is not None and comp_confidence < 60.0:
        tips.append(
            f"Caution: {comp_store} match confidence is only {comp_confidence:.0f}% (<60%). Confirm exact model/variant before checking out on the rival listing."
        )
    if not tips:
        tips.append("Checkout math looks clean — compare final payment-page cashback before placing your order.")
    return tips


def compute_7day_forecast(
    price_history: List[Dict[str, Any]],
    current_price: float,
    min_30d: float,
) -> Dict[str, Any]:
    """Fit degree-1 linear trend (numpy.polyfit) and 7-day rolling std for 7-day forecast."""
    prices: List[float] = []
    dates: List[datetime] = []
    now = datetime.now(timezone.utc)

    for idx, pt in enumerate(price_history[-30:]):
        p = pt.get("price")
        if p is None:
            continue
        ts_raw = pt.get("timestamp")
        if isinstance(ts_raw, datetime):
            dt = ts_raw if ts_raw.tzinfo else ts_raw.replace(tzinfo=timezone.utc)
        elif ts_raw:
            try:
                dt = datetime.fromisoformat(str(ts_raw).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
            except ValueError:
                dt = now - timedelta(days=max(0, 30 - idx))
        else:
            dt = now - timedelta(days=max(0, 30 - idx))
        prices.append(float(p))
        dates.append(dt)

    if not prices:
        prices = [max(1.0, float(current_price))]
        dates = [now]

    series = pd.Series(prices, dtype="float64")
    rolling_series = series.rolling(window=min(7, len(series)), min_periods=1).std().fillna(0.0)
    rolling_std = float(rolling_series.iloc[-1])
    band_std = max(rolling_std, current_price * 0.012)

    if len(prices) >= 2:
        x = np.arange(len(prices), dtype="float64")
        y = np.array(prices, dtype="float64")
        slope, intercept = np.polyfit(x, y, 1)
    else:
        slope, intercept = 0.0, float(prices[-1])

    last_x = float(len(prices) - 1)
    expected_7d = max(1.0, float(slope * (last_x + 7.0) + intercept))
    # Smoothly anchor starting point near current_price for realistic short-horizon trajectory
    delta_7d = expected_7d - float(slope * last_x + intercept)
    projected_7d = round(max(1.0, current_price + delta_7d), 2)

    # Drop probability from z-score of downward move vs band_std
    z_drop = (current_price - projected_7d) / max(band_std, 1.0)
    raw_prob = 1.0 / (1.0 + math.exp(-1.15 * z_drop))
    drop_prob_pct = round(min(92.0, max(8.0, raw_prob * 100.0)), 1)

    if current_price <= min_30d * 1.015 or (slope >= -2.0 and drop_prob_pct < 55.0):
        advice = "Good Time to Buy"
    else:
        advice = "Consider Waiting 3–5 Days"

    last_dt = dates[-1]
    hist_rows = [
        {
            "Date": dt,
            "Series": "Historical Price",
            "Price": p,
            "LowBand": p,
            "HighBand": p,
        }
        for dt, p in zip(dates, prices)
    ]

    forecast_rows = [
        {
            "Date": last_dt,
            "Series": "7-Day Forecast",
            "Price": float(current_price),
            "LowBand": float(current_price),
            "HighBand": float(current_price),
        }
    ]
    for step in range(1, 8):
        f_dt = last_dt + timedelta(days=step)
        f_price = max(1.0, current_price + (delta_7d * (step / 7.0)))
        spread = band_std * math.sqrt(step / 7.0)
        forecast_rows.append(
            {
                "Date": f_dt,
                "Series": "7-Day Forecast",
                "Price": round(f_price, 2),
                "LowBand": round(max(1.0, f_price - spread), 2),
                "HighBand": round(f_price + spread, 2),
            }
        )

    return {
        "expected_7d_price": projected_7d,
        "drop_probability_pct": drop_prob_pct,
        "timing_advice": advice,
        "rolling_std_7d": round(rolling_std, 2),
        "slope_per_day": round(float(slope), 2),
        "hist_df": pd.DataFrame(hist_rows),
        "forecast_df": pd.DataFrame(forecast_rows),
    }


def render_forecast_and_cost_tab(
    active_doc: Dict[str, Any],
    audit: Dict[str, Any],
    user_email: str,
    tokens: Dict[str, str],
) -> None:
    """Render Tab 3: Landed Cost & Bank-Offer Simulator + 7-Day Forecast & Target Alerts."""
    st.markdown(
        '<div class="pp-tab-banner">'
        "Calculate your real final bill after delivery fees and bank card discounts, "
        "check if prices are trending down over the next 7 days, and set target price alerts."
        "</div>",
        unsafe_allow_html=True,
    )
    curr = active_doc.get("currency_symbol", "₹")
    pid = active_doc.get("product_id", "item")
    platform = active_doc.get("platform", "Audited Store")
    audited_price = float(audit.get("price") or active_doc.get("latest_selling_price") or 0.0)
    min_30d = float(audit.get("min_30d") or audited_price)

    comp = active_doc.get("competitor_match") or {}
    comp_found = bool(comp.get("found") and comp.get("price"))
    comp_store = comp.get("competitor_platform") or ("Amazon India" if platform == "Flipkart" else "Flipkart")
    comp_price = float(comp["price"]) if comp_found else None
    comp_conf = float(comp.get("confidence_pct") or 0.0)

    # ------------------------------------------------------------------
    # Section A: True Landed-Cost & Bank-Offer Simulator
    # ------------------------------------------------------------------
    st.markdown("#### Section A — True Landed-Cost & Bank-Offer Simulator")
    col_left, col_right = st.columns(2, gap="medium")

    default_a_ship = 40.0 if 0 < audited_price < 500 else 0.0
    with col_left:
        with st.container(border=True, key=f"pp_card_cost_a_{pid}"):
            st.markdown(f"**{platform} Checkout Calculator**")
            st.caption(f"Listed Store Price: {curr}{audited_price:,.2f}")
            a_ship = st.number_input(
                f"Delivery Fee ({curr})",
                min_value=0.0,
                value=default_a_ship,
                step=10.0,
                key=f"cost_a_ship_{pid}",
            )
            a_bank = st.slider(
                "Instant Bank / Card Discount (%)",
                min_value=0,
                max_value=20,
                value=0,
                step=1,
                key=f"cost_a_bank_{pid}",
            )
            a_coupon = st.number_input(
                f"Flat Coupon / Cashback ({curr})",
                min_value=0.0,
                value=0.0,
                step=50.0,
                key=f"cost_a_coupon_{pid}",
            )
            net_a = _compute_net_checkout(audited_price, a_ship, float(a_bank), a_coupon)
            st.markdown(
                f'<div class="pp-kpi-card" style="background:var(--c-primary-tint);">'
                f'<div class="pp-kpi-label">True Net Checkout Price</div>'
                f'<div class="pp-kpi-value">{html.escape(curr)}{net_a:,.2f}</div>'
                f'<div class="pp-kpi-sub">Effective savings vs list: {html.escape(curr)}{max(0.0, audited_price - net_a):,.2f}</div>'
                f"</div>",
                unsafe_allow_html=True,
            )

    with col_right:
        with st.container(border=True, key=f"pp_card_cost_b_{pid}"):
            st.markdown(f"**{comp_store} Checkout Calculator**")
            if comp_price is not None:
                st.caption(f"Matched Competitor Price: {curr}{comp_price:,.2f} ({comp_conf:.0f}% match)")
                default_b_ship = 40.0 if 0 < comp_price < 500 else 0.0
                b_ship = st.number_input(
                    f"Delivery Fee ({curr})",
                    min_value=0.0,
                    value=default_b_ship,
                    step=10.0,
                    key=f"cost_b_ship_{pid}",
                )
                b_bank = st.slider(
                    "Instant Bank / Card Discount (%)",
                    min_value=0,
                    max_value=20,
                    value=0,
                    step=1,
                    key=f"cost_b_bank_{pid}",
                )
                b_coupon = st.number_input(
                    f"Flat Coupon / Cashback ({curr})",
                    min_value=0.0,
                    value=0.0,
                    step=50.0,
                    key=f"cost_b_coupon_{pid}",
                )
                net_b = _compute_net_checkout(comp_price, b_ship, float(b_bank), b_coupon)
                st.markdown(
                    f'<div class="pp-kpi-card" style="background:var(--c-primary-tint);">'
                    f'<div class="pp-kpi-label">True Net Checkout Price</div>'
                    f'<div class="pp-kpi-value">{html.escape(curr)}{net_b:,.2f}</div>'
                    f'<div class="pp-kpi-sub">Effective savings vs list: {html.escape(curr)}{max(0.0, comp_price - net_b):,.2f}</div>'
                    f"</div>",
                    unsafe_allow_html=True,
                )
            else:
                net_b = None
                st.info(
                    f"No live {comp_store} price matched yet. Use Scan Price Now on Tab 1 to compare checkout totals."
                )

    if net_b is not None:
        diff = round(net_a - net_b, 2)
        if abs(diff) <= 1.0:
            winner_line = f"Both stores yield virtually identical net checkout totals (~{curr}{net_a:,.2f})."
        elif diff > 0:
            winner_line = f"{comp_store} wins at checkout by {curr}{diff:,.2f} ({curr}{net_b:,.2f} vs {curr}{net_a:,.2f})."
        else:
            winner_line = f"{platform} wins at checkout by {curr}{abs(diff):,.2f} ({curr}{net_a:,.2f} vs {curr}{net_b:,.2f})."
        st.success(f"**Checkout Verdict:** {winner_line}")

    tips = _build_cart_tips(
        audited_store=platform,
        audited_price=audited_price,
        audited_delivery=a_ship,
        audited_bank_pct=float(a_bank),
        comp_store=comp_store,
        comp_price=comp_price,
        comp_confidence=comp_conf,
        comp_found=comp_found,
        curr=curr,
    )
    for tip in tips:
        st.info(f"**Smart Cart Tip:** {tip}")

    st.divider()

    # ------------------------------------------------------------------
    # Section B: 7-Day Price-Drop Forecaster & Target Alerts
    # ------------------------------------------------------------------
    st.markdown("#### Section B — 7-Day Price-Drop Forecaster & Target Alerts")
    forecast = compute_7day_forecast(
        price_history=active_doc.get("price_history") or [],
        current_price=audited_price,
        min_30d=min_30d,
    )

    k1, k2, k3 = st.columns(3, gap="medium")
    forecast_kpis = [
        (
            k1,
            "7-Day Expected Price",
            f"{curr}{forecast['expected_7d_price']:,.0f}",
            f"7D rolling std: ±{curr}{forecast['rolling_std_7d']:,.0f}",
        ),
        (
            k2,
            "Estimated Drop Probability",
            f"{forecast['drop_probability_pct']:.1f}%",
            f"Linear slope: {forecast['slope_per_day']:+.1f}/day",
        ),
        (
            k3,
            "Timing Advice",
            forecast["timing_advice"],
            "Based on 30-day trend & volatility",
        ),
    ]
    for col, label, val, sub in forecast_kpis:
        with col:
            st.markdown(
                f'<div class="pp-kpi-card">'
                f'<div class="pp-kpi-label">{html.escape(label)}</div>'
                f'<div class="pp-kpi-value" style="font-size:1.45rem;">{html.escape(val)}</div>'
                f'<div class="pp-kpi-sub">{html.escape(sub)}</div>'
                f"</div>",
                unsafe_allow_html=True,
            )

    st.markdown('<div style="height:0.65rem;"></div>', unsafe_allow_html=True)

    hist_df = forecast["hist_df"]
    fcast_df = forecast["forecast_df"]
    all_vals = pd.concat([hist_df["Price"], fcast_df["LowBand"], fcast_df["HighBand"]])
    min_y = max(0.0, float(all_vals.min()) * 0.94)
    max_y = float(all_vals.max()) * 1.04
    if max_y <= min_y:
        max_y = min_y + 100.0

    axis_color = tokens["chart_axis"]
    grid_color = tokens["chart_grid"]

    band_layer = (
        alt.Chart(fcast_df)
        .mark_area(opacity=0.22, color=tokens["chart_line_typical"])
        .encode(
            x=alt.X("Date:T", title="Date"),
            y=alt.Y("LowBand:Q", title=f"Price ({curr})", scale=alt.Scale(domain=[min_y, max_y])),
            y2="HighBand:Q",
            tooltip=[
                alt.Tooltip("Date:T", title="Forecast Date", format="%Y-%m-%d"),
                alt.Tooltip("LowBand:Q", title="Lower Band", format=",.2f"),
                alt.Tooltip("HighBand:Q", title="Upper Band", format=",.2f"),
            ],
        )
    )
    hist_line = (
        alt.Chart(hist_df)
        .mark_line(point=True, strokeWidth=2.5, color=tokens["chart_line_actual"])
        .encode(
            x="Date:T",
            y="Price:Q",
            tooltip=[
                alt.Tooltip("Date:T", title="Date", format="%Y-%m-%d"),
                alt.Tooltip("Price:Q", title=f"Actual ({curr})", format=",.2f"),
            ],
        )
    )
    fcast_line = (
        alt.Chart(fcast_df)
        .mark_line(point=True, strokeWidth=2.5, strokeDash=[6, 4], color="#1E88E5")
        .encode(
            x="Date:T",
            y="Price:Q",
            tooltip=[
                alt.Tooltip("Date:T", title="Forecast Date", format="%Y-%m-%d"),
                alt.Tooltip("Price:Q", title=f"Expected ({curr})", format=",.2f"),
            ],
        )
    )

    fcast_chart = (
        alt.layer(band_layer, hist_line, fcast_line)
        .encode(
            x=alt.X(
                "Date:T",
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
                scale=alt.Scale(domain=[min_y, max_y]),
                axis=alt.Axis(
                    labelColor=axis_color,
                    titleColor=axis_color,
                    tickColor=axis_color,
                    domainColor=axis_color,
                    gridColor=grid_color,
                ),
            ),
        )
        .properties(height=280)
        .configure(background="transparent")
        .configure_view(strokeWidth=0)
    )

    with st.container(border=True, key=f"pp_card_forecast_chart_{pid}"):
        st.altair_chart(fcast_chart, use_container_width=True)

    # Target-Price Alert Setter (saved to MongoDB `price_alerts`)
    with st.container(border=True, key=f"pp_card_alert_setter_{pid}"):
        st.markdown("**Set Target-Price Alert**")
        default_target = max(1.0, round(min_30d * 0.95, 0))
        a_col1, a_col2 = st.columns([2.4, 1.2], vertical_alignment="bottom")
        with a_col1:
            target_val = st.number_input(
                f"Target Price ({curr}) — defaults to ~5% below 30-day low",
                min_value=1.0,
                value=float(default_target),
                step=100.0,
                key=f"alert_target_input_{pid}",
            )
        with a_col2:
            if st.button("Save Price Alert", type="primary", key=f"save_alert_btn_{pid}", use_container_width=True):
                res = create_price_alert(
                    user_email=user_email,
                    product_id=pid,
                    title=active_doc.get("title", pid),
                    platform=platform,
                    target_price=float(target_val),
                    current_price=audited_price,
                )
                if res.get("ok"):
                    st.success(f"Alert saved at {curr}{target_val:,.0f} in `price_alerts`.")
                    st.rerun()
                else:
                    st.error(res.get("error") or "Unable to save alert.")

        active_alerts = list_user_price_alerts(
            user_email=user_email,
            live_prices_by_key={f"{platform}::{pid}": audited_price},
        )
        if active_alerts:
            st.markdown("**Your Saved Target Alerts**")
            for al in active_alerts:
                status_tag = "🟢 TRIGGERED" if al.get("triggered") else "🔵 WATCHING"
                row_c1, row_c2 = st.columns([4.2, 1.0], vertical_alignment="center")
                with row_c1:
                    st.markdown(
                        f"**{status_tag}** · {al.get('platform')} · {(al.get('title') or al.get('product_id'))[:60]} — "
                        f"Target: **{curr}{float(al.get('target_price', 0)):,.0f}** "
                        f"(Live: {curr}{float(al.get('current_price', 0)):,.0f})"
                    )
                with row_c2:
                    if st.button(
                        "Delete",
                        key=f"del_tab2_alert_{al.get('platform')}_{al.get('product_id')}",
                        use_container_width=True,
                    ):
                        delete_price_alert(user_email, str(al.get("platform")), str(al.get("product_id")))
                        st.rerun()
