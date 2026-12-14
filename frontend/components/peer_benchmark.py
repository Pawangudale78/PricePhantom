"""Tab 3 (Sub-section A): Live Peer Market Benchmark (df_peers)."""

from __future__ import annotations

import html
import re
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus

import altair as alt
import pandas as pd
import streamlit as st
from bs4 import BeautifulSoup

try:
    from curl_cffi import requests as curl_requests  # type: ignore

    HAS_CURL_CFFI = True
except ImportError:  # pragma: no cover
    curl_requests = None
    HAS_CURL_CFFI = False

import requests as std_requests

from backend.services.scraper_service import extract_search_keywords


def _clean_num(raw: Any) -> Optional[float]:
    if raw is None:
        return None
    cleaned = re.sub(r"[^\d.]", "", str(raw))
    if not cleaned:
        return None
    if cleaned.count(".") > 1:
        parts = cleaned.split(".")
        cleaned = parts[0] + "." + "".join(parts[1:])
    try:
        val = float(cleaned)
        return round(val, 2) if val > 0 else None
    except ValueError:
        return None


def scrape_amazon_peers(
    query: str,
    your_price: float,
    limit: int = 8,
) -> Dict[str, Any]:
    """Scrape up to `limit` live competing listings from Amazon India into df_peers rows."""
    search_url = f"https://www.amazon.in/s?k={quote_plus(query)}"
    headers = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "en-IN,en-US;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate",
        "Upgrade-Insecure-Requests": "1",
        "Referer": "https://www.google.co.in/",
    }

    html_text: Optional[str] = None
    last_err = "Unable to reach Amazon India search."

    if HAS_CURL_CFFI and curl_requests is not None:
        for profile in ("chrome124", "chrome131", "chrome120", "edge101"):
            try:
                resp = curl_requests.get(
                    search_url,
                    headers=headers,
                    impersonate=profile,
                    timeout=12,
                    allow_redirects=True,
                )
                body = resp.text or ""
                if resp.status_code == 200 and "validatecaptcha" not in body.lower() and len(body) > 5000:
                    html_text = body
                    break
                last_err = f"HTTP {resp.status_code} ({profile})"
            except Exception as exc:
                last_err = str(exc)
    else:
        try:
            resp = std_requests.get(search_url, headers=headers, timeout=12)
            if resp.status_code == 200:
                html_text = resp.text or ""
            else:
                last_err = f"HTTP {resp.status_code}"
        except Exception as exc:
            last_err = str(exc)

    if not html_text:
        return {"ok": False, "error": last_err, "rows": []}

    soup = BeautifulSoup(html_text, "html.parser")
    cards = soup.select("div[data-component-type='s-search-result']")
    rows: List[Dict[str, Any]] = []

    for card in cards:
        if len(rows) >= limit:
            break
        asin = (card.get("data-asin") or "").strip().upper()
        if not asin:
            continue
        t_el = card.select_one("h2 span") or card.select_one("h2 a span")
        title = t_el.get_text(" ", strip=True) if t_el else ""
        if not title:
            continue

        p_el = card.select_one(".a-price:not(.a-text-price) .a-offscreen")
        price = _clean_num(p_el.get_text(" ", strip=True) if p_el else None)
        if price is None:
            w_el = card.select_one(".a-price:not(.a-text-price) .a-price-whole")
            price = _clean_num(w_el.get_text(" ", strip=True) if w_el else None)
        if price is None:
            continue

        m_el = card.select_one(".a-price.a-text-price .a-offscreen")
        mrp = _clean_num(m_el.get_text(" ", strip=True) if m_el else None)
        if mrp is None or mrp < price:
            mrp = price

        off_pct = round(((mrp - price) / mrp) * 100.0, 1) if mrp > price > 0 else 0.0
        diff_vs_yours = round(price - float(your_price), 2)

        rows.append(
            {
                "ASIN": asin,
                "Competitor Model": title[:80],
                "Selling Price (₹)": float(price),
                "Claimed MRP (₹)": float(mrp),
                "Claimed Off %": float(off_pct),
                "Price Diff vs Your Item (₹)": float(diff_vs_yours),
            }
        )

    if not rows:
        return {"ok": False, "error": "No priced peer listings parsed from Amazon India.", "rows": []}
    return {"ok": True, "rows": rows, "search_url": search_url}


def render_peer_benchmark_section(
    active_doc: Dict[str, Any],
    tokens: Dict[str, str],
) -> None:
    """Render Sub-section A: Live Peer Market Benchmark (df_peers)."""
    st.markdown("#### Sub-section A — Live Peer Market Benchmark (`df_peers`)")
    pid = active_doc.get("product_id", "item")
    curr = active_doc.get("currency_symbol", "₹")
    your_price = float(active_doc.get("latest_selling_price") or 0.0)
    default_kw = extract_search_keywords(active_doc.get("title") or "", max_tokens=5)

    col_kw, col_btn = st.columns([3.2, 1.3], vertical_alignment="bottom")
    with col_kw:
        query = st.text_input(
            "Peer Benchmark Search Query",
            value=default_kw,
            key=f"peer_query_{pid}",
        )
    with col_btn:
        run_bench = st.button(
            "Benchmark Live Peers",
            type="primary",
            key=f"peer_bench_btn_{pid}",
            use_container_width=True,
        )

    cache_key = f"peer_rows_{pid}"
    if run_bench:
        clean_q = (query or "").strip()
        if not clean_q:
            st.warning("Enter search keywords to benchmark live peers.")
        else:
            with st.spinner(f"Benchmarking up to 8 live Amazon India peers for '{clean_q}'..."):
                res = scrape_amazon_peers(clean_q, your_price=your_price, limit=8)
            if res.get("ok"):
                st.session_state[cache_key] = res["rows"]
            else:
                st.error(f"Peer benchmark failed: {res.get('error')}")

    peer_rows: List[Dict[str, Any]] = st.session_state.get(cache_key) or []
    if not peer_rows:
        st.info(
            "Click **Benchmark Live Peers** above to scrape up to 8 competing models and compare where your item ranks."
        )
        return

    df_peers = pd.DataFrame(peer_rows)
    peer_prices = df_peers["Selling Price (₹)"].tolist()
    median_price = float(df_peers["Selling Price (₹)"].median())
    cheaper_count = int((df_peers["Selling Price (₹)"] < your_price).sum())
    rank_pos = 1 + cheaper_count
    total_compared = len(peer_prices) + 1

    m1, m2, m3 = st.columns(3, gap="medium")
    metrics = [
        (m1, "Category Median Price", f"{curr}{median_price:,.0f}", f"Across {len(df_peers)} live peers"),
        (m2, "Cheaper Peers Found", str(cheaper_count), f"Out of {len(df_peers)} listings"),
        (m3, "Your Item's Price Rank", f"#{rank_pos} of {total_compared}", "1 = lowest price in peer set"),
    ]
    for col, label, val, sub in metrics:
        with col:
            st.markdown(
                f'<div class="pp-kpi-card">'
                f'<div class="pp-kpi-label">{html.escape(label)}</div>'
                f'<div class="pp-kpi-value" style="font-size:1.55rem;">{html.escape(val)}</div>'
                f'<div class="pp-kpi-sub">{html.escape(sub)}</div>'
                f"</div>",
                unsafe_allow_html=True,
            )

    st.markdown('<div style="height:0.65rem;"></div>', unsafe_allow_html=True)

    # Bar chart comparing your audited product vs live market peers
    chart_rows = [
        {
            "Listing": f"★ YOUR ITEM ({pid})",
            "Price": your_price,
            "Category": "Your Audited Item",
        }
    ]
    for idx, r in enumerate(peer_rows, start=1):
        short_name = f"#{idx} {r['Competitor Model'][:28]}"
        chart_rows.append(
            {
                "Listing": short_name,
                "Price": float(r["Selling Price (₹)"]),
                "Category": "Market Peer",
            }
        )
    df_chart = pd.DataFrame(chart_rows)
    axis_color = tokens["chart_axis"]
    grid_color = tokens["chart_grid"]

    bar_chart = (
        alt.Chart(df_chart)
        .mark_bar(cornerRadiusTopRight=6, cornerRadiusBottomRight=6)
        .encode(
            y=alt.Y(
                "Listing:N",
                sort=alt.EncodingSortField(field="Price", order="ascending"),
                title=None,
                axis=alt.Axis(labelColor=axis_color, labelLimit=240),
            ),
            x=alt.X(
                "Price:Q",
                title=f"Selling Price ({curr})",
                axis=alt.Axis(labelColor=axis_color, titleColor=axis_color, gridColor=grid_color),
            ),
            color=alt.Color(
                "Category:N",
                scale=alt.Scale(
                    domain=["Your Audited Item", "Market Peer"],
                    range=["#1E88E5", "#90CAF9"],
                ),
                legend=alt.Legend(orient="top", title=None, labelColor=axis_color),
            ),
            tooltip=[
                alt.Tooltip("Listing:N", title="Product"),
                alt.Tooltip("Price:Q", title=f"Price ({curr})", format=",.2f"),
                alt.Tooltip("Category:N", title="Role"),
            ],
        )
        .properties(height=280)
        .configure(background="transparent")
        .configure_view(strokeWidth=0)
    )

    with st.container(border=True, key=f"pp_card_peer_chart_{pid}"):
        st.altair_chart(bar_chart, use_container_width=True)

    st.dataframe(df_peers, use_container_width=True, hide_index=True)
    st.download_button(
        label="Export Peer Benchmark df as CSV",
        data=df_peers.to_csv(index=False).encode("utf-8"),
        file_name=f"peer_benchmark_{pid}.csv",
        mime="text/csv",
        key=f"export_peers_csv_{pid}",
    )
