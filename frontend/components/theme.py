"""Cool Blues design system and Light/Dark theme controller for PricePhantom."""

from __future__ import annotations

import streamlit as st

LIGHT_TOKENS = {
    "bg_page": "#F4F9FF",
    "card_bg": "#FFFFFF",
    "card_border": "#BBDEFB",
    "text_heading": "#0D47A1",
    "text_body": "#1E3A5F",
    "c_primary": "#1E88E5",
    "c_primary_tint": "#E3F2FD",
    "c_primary_hover": "#1565C0",
    "c_blue_100": "#BBDEFB",
    "c_blue_100_tint": "rgba(187, 222, 251, 0.42)",
    "c_blue_200": "#90CAF9",
    "c_blue_400": "#64B5F6",
    "c_blue_400_tint": "rgba(100, 181, 246, 0.24)",
    "pill_text": "#0D47A1",
    "btn_toggle_bg": "#E3F2FD",
    "btn_toggle_text": "#0D47A1",
    "btn_primary_text": "#FFFFFF",
    "hero_gradient": "linear-gradient(135deg, #E3F2FD 0%, #BBDEFB 55%, #90CAF9 100%)",
    "hero_text": "#0D47A1",
    "chart_axis": "#1E3A5F",
    "chart_grid": "rgba(30, 58, 95, 0.14)",
    "chart_line_actual": "#1E88E5",
    "chart_line_typical": "#64B5F6",
    "verdict_buy_bg": "rgba(22, 163, 74, 0.10)",
    "verdict_buy_border": "rgba(22, 163, 74, 0.45)",
    "verdict_buy_text": "#14532D",
    "verdict_skip_bg": "rgba(220, 38, 38, 0.09)",
    "verdict_skip_border": "rgba(220, 38, 38, 0.42)",
    "verdict_skip_text": "#7F1D1D",
    "verdict_wait_bg": "rgba(217, 119, 6, 0.11)",
    "verdict_wait_border": "rgba(217, 119, 6, 0.45)",
    "verdict_wait_text": "#78350F",
    "verdict_fair_bg": "#E3F2FD",
    "verdict_fair_border": "#90CAF9",
    "verdict_fair_text": "#0D47A1",
}

DARK_TOKENS = {
    "bg_page": "#0b131e",
    "card_bg": "#131f2f",
    "card_border": "#1e324a",
    "text_heading": "#eef6fc",
    "text_body": "#9cb3cc",
    "c_primary": "#64b5f6",
    "c_primary_tint": "rgba(100, 181, 246, 0.16)",
    "c_primary_hover": "#90caf9",
    "c_blue_100": "#90caf9",
    "c_blue_100_tint": "rgba(144, 202, 249, 0.16)",
    "c_blue_200": "#64b5f6",
    "c_blue_400": "#42a5f5",
    "c_blue_400_tint": "rgba(66, 165, 245, 0.2)",
    "pill_text": "#eef6fc",
    "btn_toggle_bg": "#64b5f6",
    "btn_toggle_text": "#0b131e",
    "btn_primary_text": "#0b131e",
    "hero_gradient": "linear-gradient(135deg, #103353 0%, #17243c 60%, #1a2f4c 100%)",
    "hero_text": "#f0f7ff",
    "chart_axis": "#9cb3cc",
    "chart_grid": "rgba(156, 179, 204, 0.16)",
    "chart_line_actual": "#90caf9",
    "chart_line_typical": "#64b5f6",
    "verdict_buy_bg": "rgba(34, 197, 94, 0.16)",
    "verdict_buy_border": "rgba(74, 222, 128, 0.45)",
    "verdict_buy_text": "#bbf7d0",
    "verdict_skip_bg": "rgba(239, 68, 68, 0.16)",
    "verdict_skip_border": "rgba(248, 113, 113, 0.45)",
    "verdict_skip_text": "#fecaca",
    "verdict_wait_bg": "rgba(245, 158, 11, 0.16)",
    "verdict_wait_border": "rgba(251, 191, 36, 0.45)",
    "verdict_wait_text": "#fde68a",
    "verdict_fair_bg": "rgba(100, 181, 246, 0.16)",
    "verdict_fair_border": "rgba(100, 181, 246, 0.45)",
    "verdict_fair_text": "#eef6fc",
}


def init_theme() -> str:
    """Initialize theme state in st.session_state and return current theme ('light' or 'dark')."""
    if "theme" not in st.session_state or st.session_state["theme"] not in ("light", "dark"):
        st.session_state["theme"] = "light"
    return st.session_state["theme"]


def get_theme_tokens() -> dict[str, str]:
    """Return the active Cool Blues token palette for the current theme."""
    mode = init_theme()
    return DARK_TOKENS if mode == "dark" else LIGHT_TOKENS


def inject_cool_blues_theme() -> dict[str, str]:
    """Inject global Cool Blues CSS variables and modern workspace styling."""
    tokens = get_theme_tokens()
    mode = st.session_state["theme"]

    css = f"""
<style>
:root,
.stApp,
[data-testid="stAppViewContainer"] {{
    --bg-page: {tokens["bg_page"]};
    --card-bg: {tokens["card_bg"]};
    --card-border: {tokens["card_border"]};
    --text-heading: {tokens["text_heading"]};
    --text-body: {tokens["text_body"]};
    --c-primary: {tokens["c_primary"]};
    --c-primary-tint: {tokens["c_primary_tint"]};
    --c-primary-hover: {tokens["c_primary_hover"]};
    --c-blue-100: {tokens["c_blue_100"]};
    --c-blue-100-tint: {tokens["c_blue_100_tint"]};
    --c-blue-200: {tokens["c_blue_200"]};
    --c-blue-400: {tokens["c_blue_400"]};
    --c-blue-400-tint: {tokens["c_blue_400_tint"]};
    --pill-text: {tokens["pill_text"]};
    --btn-toggle-bg: {tokens["btn_toggle_bg"]};
    --btn-toggle-text: {tokens["btn_toggle_text"]};
    --btn-primary-text: {tokens["btn_primary_text"]};
    --hero-gradient: {tokens["hero_gradient"]};
    --hero-text: {tokens["hero_text"]};
    color-scheme: {mode};
}}

/* Hide Streamlit Chrome */
header[data-testid="stHeader"],
div[data-testid="stToolbar"],
.stDeployButton,
footer {{
    display: none !important;
    visibility: hidden !important;
    height: 0 !important;
}}

/* Page Background & Layout Padding */
html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {{
    background-color: var(--bg-page) !important;
    color: var(--text-body) !important;
    font-size: 16px !important;
}}

.block-container {{
    padding-top: 1.25rem !important;
    padding-bottom: 2.2rem !important;
    max-width: 1480px !important;
}}

/* Base Typography & Controls */
h1, h2, h3, h4, h5, h6,
.stMarkdown h1, .stMarkdown h2, .stMarkdown h3, .stMarkdown h4,
label, .stSelectbox label, .stTextInput label, .stNumberInput label,
div[data-testid="stWidgetLabel"] p {{
    color: var(--text-heading) !important;
}}

label, .stSelectbox label, .stTextInput label, .stNumberInput label,
div[data-testid="stWidgetLabel"] p {{
    font-size: 0.98rem !important;
    font-weight: 600 !important;
}}

p, span, li, div[data-testid="stMarkdownContainer"] p {{
    color: var(--text-body);
    font-size: 0.98rem;
    line-height: 1.52;
}}

/* Card Wrappers */
div[data-testid="stVerticalBlockBorderWrapper"],
[class*="st-key-pp_card"],
[class*="st-key-pp_cmd_bar"] {{
    background-color: var(--card-bg) !important;
    border: 1px solid var(--card-border) !important;
    border-radius: 16px !important;
    padding: 1.05rem 1.25rem !important;
    box-shadow: 0 4px 16px rgba(13, 71, 161, 0.05) !important;
}}

/* Text Inputs & Number Inputs */
div[data-testid="stTextInput"] div[data-testid="stTextInputRootElement"],
div[data-testid="stTextInput"] div[data-baseweb="input"],
div[data-testid="stTextInput"] div[data-baseweb="base-input"],
div[data-testid="stTextInput"] div[data-baseweb="base-input"] > div,
div[data-testid="stNumberInput"] div[data-testid="stNumberInputContainer"],
div[data-testid="stNumberInput"] div[data-baseweb="input"],
div[data-testid="stNumberInput"] div[data-baseweb="base-input"],
div[data-testid="stNumberInput"] div[data-baseweb="base-input"] > div {{
    background-color: var(--c-primary-tint) !important;
    border-color: var(--card-border) !important;
    color: var(--text-heading) !important;
    border-radius: 10px !important;
    font-size: 0.98rem !important;
}}

div[data-testid="stTextInput"] div[data-testid="stTextInputRootElement"],
div[data-testid="stNumberInput"] div[data-testid="stNumberInputContainer"] {{
    border: 1px solid var(--c-blue-200) !important;
    min-height: 42px !important;
}}

div[data-testid="stTextInput"] input,
div[data-testid="stNumberInput"] input,
input[data-testid="stTextInputField"],
input[data-testid="stNumberInputField"] {{
    background-color: transparent !important;
    color: var(--text-heading) !important;
    -webkit-text-fill-color: var(--text-heading) !important;
    caret-color: var(--text-heading) !important;
    font-size: 0.98rem !important;
    padding: 0.48rem 0.72rem !important;
}}

div[data-testid="stTextInput"] input::placeholder,
div[data-testid="stNumberInput"] input::placeholder {{
    color: var(--text-body) !important;
    opacity: 0.72 !important;
    -webkit-text-fill-color: var(--text-body) !important;
}}

div[data-testid="stNumberInput"] button[data-testid="stNumberInputStepDown"],
div[data-testid="stNumberInput"] button[data-testid="stNumberInputStepUp"],
div[data-testid="stNumberInput"] button {{
    background-color: var(--card-bg) !important;
    color: var(--text-heading) !important;
    border-color: var(--card-border) !important;
}}

div[data-testid="stNumberInput"] button svg {{
    fill: var(--text-heading) !important;
}}

/* Selectbox */
div[data-testid="stSelectbox"] div[data-baseweb="select"] > div,
div[data-testid="stSelectbox"] div[data-baseweb="select"] > div > div,
div[data-baseweb="select"] > div {{
    background-color: var(--c-primary-tint) !important;
    border-color: var(--c-blue-200) !important;
    border-radius: 10px !important;
    color: var(--text-heading) !important;
    min-height: 42px !important;
}}

div[data-baseweb="select"] span,
div[data-baseweb="select"] div,
div[data-baseweb="select"] input,
div[data-baseweb="select"] svg {{
    color: var(--text-heading) !important;
    fill: var(--text-heading) !important;
}}

div[data-baseweb="popover"],
div[data-baseweb="popover"] > div,
ul[data-testid="stSelectboxVirtualDropdown"],
ul[role="listbox"] {{
    background-color: var(--card-bg) !important;
    border: 1px solid var(--card-border) !important;
    border-radius: 12px !important;
    color: var(--text-heading) !important;
}}

ul[role="listbox"] li[role="option"],
ul[role="listbox"] li,
ul[data-testid="stSelectboxVirtualDropdown"] li {{
    background-color: var(--card-bg) !important;
    color: var(--text-heading) !important;
}}

ul[role="listbox"] li[role="option"]:hover,
ul[role="listbox"] li[aria-selected="true"],
ul[data-testid="stSelectboxVirtualDropdown"] li:hover {{
    background-color: var(--c-primary-tint) !important;
    color: var(--text-heading) !important;
}}

/* Primary & Secondary Buttons */
div[data-testid="stButton"] > button,
div[data-testid="stFormSubmitButton"] > button,
button[data-testid^="stBaseButton-"] {{
    border-radius: 10px !important;
    font-size: 0.96rem !important;
    font-weight: 600 !important;
    padding: 0.5rem 0.9rem !important;
    transition: all 0.16s ease-in-out !important;
}}

div[data-testid="stButton"] > button[kind="primary"],
div[data-testid="stFormSubmitButton"] > button[kind="primary"],
button[data-testid="stBaseButton-primary"],
button[data-testid="stBaseButton-primaryFormSubmit"] {{
    background-color: var(--c-primary) !important;
    color: var(--btn-primary-text) !important;
    border: 1px solid var(--c-primary-hover) !important;
}}

div[data-testid="stButton"] > button[kind="primary"] *,
div[data-testid="stFormSubmitButton"] > button[kind="primary"] *,
button[data-testid="stBaseButton-primary"] *,
button[data-testid="stBaseButton-primaryFormSubmit"] * {{
    color: var(--btn-primary-text) !important;
}}

div[data-testid="stButton"] > button[kind="primary"]:hover,
div[data-testid="stFormSubmitButton"] > button[kind="primary"]:hover,
button[data-testid="stBaseButton-primary"]:hover,
button[data-testid="stBaseButton-primaryFormSubmit"]:hover {{
    background-color: var(--c-primary-hover) !important;
}}

div[data-testid="stButton"] > button[kind="secondary"],
button[data-testid="stBaseButton-secondary"] {{
    background-color: var(--c-primary-tint) !important;
    color: var(--text-heading) !important;
    border: 1px solid var(--card-border) !important;
}}

div[data-testid="stButton"] > button[kind="secondary"] *,
button[data-testid="stBaseButton-secondary"] * {{
    color: var(--text-heading) !important;
}}

div[data-testid="stButton"] > button[kind="secondary"]:hover,
button[data-testid="stBaseButton-secondary"]:hover {{
    background-color: var(--c-blue-100) !important;
    border-color: var(--c-blue-200) !important;
}}

/* Link Buttons */
div[data-testid="stLinkButton"] > a {{
    background-color: var(--c-primary-tint) !important;
    color: var(--text-heading) !important;
    border: 1px solid var(--c-blue-200) !important;
    border-radius: 10px !important;
    font-size: 0.96rem !important;
    font-weight: 600 !important;
    padding: 0.5rem 0.9rem !important;
    text-decoration: none !important;
}}

div[data-testid="stLinkButton"] > a:hover {{
    background-color: var(--c-primary) !important;
    color: var(--btn-primary-text) !important;
}}

/* Top Command Bar & No-Wrap Pill/Button Controls */
div[class*="st-key-pp_theme_toggle_btn"] button,
.pp-theme-toggle div[data-testid="stButton"] > button {{
    background-color: var(--btn-toggle-bg) !important;
    color: var(--btn-toggle-text) !important;
    border: 1px solid var(--c-blue-200) !important;
    border-radius: 999px !important;
    padding: 0.45rem 0.9rem !important;
    font-weight: 700 !important;
    white-space: nowrap !important;
}}

div[class*="st-key-pp_theme_toggle_btn"] button *,
div[class*="st-key-pp_signout_btn"] button *,
div[class*="st-key-pp_top_audit_btn"] button * {{
    white-space: nowrap !important;
}}

div[class*="st-key-pp_theme_toggle_btn"] button * {{
    color: var(--btn-toggle-text) !important;
}}

div[class*="st-key-pp_signout_btn"] button,
div[class*="st-key-pp_top_audit_btn"] button {{
    white-space: nowrap !important;
}}

.pp-nowrap-pill {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 0.35rem;
    padding: 0.32rem 0.78rem;
    border-radius: 999px;
    font-size: 0.84rem;
    font-weight: 700;
    background-color: var(--c-primary-tint);
    border: 1px solid var(--card-border);
    color: var(--pill-text) !important;
    white-space: nowrap !important;
}}

/* Plain-English Tab Explainer Banner */
.pp-tab-banner {{
    background-color: #E3F2FD;
    border: 1px solid #BBDEFB;
    border-left: 4px solid #1E88E5;
    border-radius: 12px;
    padding: 0.72rem 1rem;
    margin-bottom: 0.9rem;
    color: #0D47A1 !important;
    font-size: 0.95rem;
    font-weight: 600;
    line-height: 1.45;
}}

/* Compact Single-Row Watchlist Switcher Buttons */
div[class*="st-key-wl_item_"] button {{
    background-color: var(--card-bg) !important;
    color: var(--text-heading) !important;
    border: 1px solid var(--card-border) !important;
    border-radius: 10px !important;
    padding: 0.42rem 0.65rem !important;
    font-size: 0.86rem !important;
    font-weight: 600 !important;
    justify-content: flex-start !important;
    text-align: left !important;
    min-height: 0 !important;
}}

div[class*="st-key-wl_item_"] button:hover {{
    background-color: var(--c-primary-tint) !important;
    border-color: var(--c-blue-200) !important;
}}

div[class*="st-key-wl_active_"] button {{
    background-color: #E3F2FD !important;
    color: #0D47A1 !important;
    border: 1px solid #90CAF9 !important;
    border-left: 4px solid #1E88E5 !important;
    border-radius: 10px !important;
    padding: 0.42rem 0.65rem !important;
    font-size: 0.86rem !important;
    font-weight: 700 !important;
    justify-content: flex-start !important;
    text-align: left !important;
    min-height: 0 !important;
}}

div[class*="st-key-wl_active_"] button *,
div[class*="st-key-wl_item_"] button * {{
    text-align: left !important;
    font-size: 0.86rem !important;
}}

/* Progress Bar */
div[data-testid="stProgress"] > div > div > div > div {{
    background-color: var(--c-primary) !important;
}}

/* Tabs & Expander */
div[data-testid="stTabs"] button[role="tab"] {{
    color: var(--text-body) !important;
    font-size: 1rem !important;
    font-weight: 700 !important;
    padding: 0.65rem 1rem !important;
}}

div[data-testid="stTabs"] button[role="tab"][aria-selected="true"] {{
    color: var(--text-heading) !important;
    border-bottom-color: var(--c-primary) !important;
}}

div[data-testid="stExpander"] details {{
    background-color: var(--card-bg) !important;
    border: 1px solid var(--card-border) !important;
    border-radius: 14px !important;
    padding: 0.25rem 0.5rem !important;
}}

div[data-testid="stExpander"] summary,
div[data-testid="stExpander"] summary span,
div[data-testid="stExpander"] summary p,
div[data-testid="stExpander"] summary svg {{
    color: var(--text-heading) !important;
    fill: var(--text-heading) !important;
    font-size: 1rem !important;
    font-weight: 700 !important;
}}

/* Custom PricePhantom HTML Components */
.pp-header-title {{
    margin: 0;
    font-size: 1.55rem;
    font-weight: 800;
    color: var(--text-heading) !important;
    letter-spacing: -0.02em;
}}

.pp-header-sub {{
    margin: 0.12rem 0 0 0;
    font-size: 0.92rem;
    color: var(--text-body) !important;
}}

.pp-hero-banner {{
    background: var(--hero-gradient);
    border: 1px solid var(--c-blue-200);
    border-radius: 16px;
    padding: 1.15rem 1.4rem;
    margin-bottom: 0.9rem;
    color: var(--hero-text);
}}

.pp-hero-banner * {{
    color: var(--hero-text) !important;
}}

.pp-hero-meta {{
    display: flex;
    flex-wrap: wrap;
    gap: 0.55rem;
    margin-bottom: 0.55rem;
}}

.pp-pill {{
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0.25rem 0.75rem;
    border-radius: 999px;
    font-size: 0.85rem;
    font-weight: 700;
    background-color: var(--card-bg);
    border: 1px solid var(--card-border);
    color: var(--pill-text) !important;
}}

.pp-hero-title {{
    margin: 0;
    font-size: 1.55rem;
    font-weight: 800;
    line-height: 1.28;
}}

.pp-kpi-card {{
    background-color: var(--card-bg);
    border: 1px solid var(--card-border);
    border-radius: 14px;
    padding: 0.95rem 1.05rem;
    height: 100%;
    box-shadow: 0 2px 10px rgba(13, 71, 161, 0.04);
}}

.pp-kpi-label {{
    font-size: 0.85rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.03em;
    color: var(--text-body) !important;
    margin-bottom: 0.3rem;
}}

.pp-kpi-value {{
    font-size: 1.85rem;
    font-weight: 800;
    color: var(--text-heading) !important;
    line-height: 1.15;
}}

.pp-kpi-sub {{
    font-size: 0.86rem;
    color: var(--text-body) !important;
    margin-top: 0.28rem;
}}

.pp-verdict-card {{
    border-radius: 16px;
    padding: 1.15rem 1.35rem;
    margin-bottom: 0.95rem;
}}

.pp-verdict-badge {{
    display: inline-block;
    padding: 0.34rem 0.9rem;
    border-radius: 999px;
    font-size: 0.92rem;
    font-weight: 800;
    letter-spacing: 0.03em;
    margin-bottom: 0.55rem;
}}

.pp-verdict-headline {{
    font-size: 1.12rem;
    font-weight: 700;
    color: var(--text-heading) !important;
    margin-bottom: 0.65rem;
    line-height: 1.42;
}}

.pp-verdict-list {{
    margin: 0;
    padding-left: 1.25rem;
}}

.pp-verdict-list li {{
    margin-bottom: 0.38rem;
    font-size: 0.96rem;
    line-height: 1.55;
    color: var(--text-body) !important;
}}

.pp-store-title {{
    font-size: 1.05rem;
    font-weight: 700;
    color: var(--text-heading) !important;
    margin-bottom: 0.2rem;
}}

.pp-store-price {{
    font-size: 1.9rem;
    font-weight: 800;
    color: var(--text-heading) !important;
    margin: 0.22rem 0;
    line-height: 1.18;
}}

.pp-store-sub {{
    font-size: 0.93rem;
    color: var(--text-body) !important;
    margin-bottom: 0.8rem;
    line-height: 1.42;
    word-wrap: break-word;
    overflow-wrap: anywhere;
    white-space: normal;
}}

.pp-sim-badge-high {{
    display: inline-block;
    padding: 0.24rem 0.72rem;
    border-radius: 999px;
    font-size: 0.84rem;
    font-weight: 700;
    background-color: rgba(13, 148, 136, 0.12);
    border: 1px solid rgba(13, 148, 136, 0.45);
    color: #0F766E !important;
    margin-bottom: 0.45rem;
}}

.pp-sim-badge-mid {{
    display: inline-block;
    padding: 0.24rem 0.72rem;
    border-radius: 999px;
    font-size: 0.84rem;
    font-weight: 700;
    background-color: var(--c-primary-tint);
    border: 1px solid var(--c-blue-200);
    color: var(--text-heading) !important;
    margin-bottom: 0.45rem;
}}

.pp-sim-badge-low {{
    display: inline-block;
    padding: 0.24rem 0.72rem;
    border-radius: 999px;
    font-size: 0.84rem;
    font-weight: 700;
    background-color: rgba(217, 119, 6, 0.14);
    border: 1px solid rgba(217, 119, 6, 0.50);
    color: #92400E !important;
    margin-bottom: 0.45rem;
}}

.pp-wl-row {{
    border: 1px solid var(--card-border);
    background-color: var(--bg-page);
    border-radius: 12px;
    padding: 0.55rem 0.72rem;
    margin-bottom: 0.35rem;
}}

.pp-wl-row-active {{
    border: 2px solid var(--c-primary);
    background-color: var(--c-primary-tint);
    border-radius: 12px;
    padding: 0.55rem 0.72rem;
    margin-bottom: 0.35rem;
}}

.pp-wl-meta {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 0.4rem;
    margin-bottom: 0.25rem;
    font-size: 0.8rem;
    font-weight: 700;
}}

.pp-vpill-buy {{
    background-color: rgba(22, 163, 74, 0.14);
    color: #166534 !important;
    border: 1px solid rgba(22, 163, 74, 0.4);
    border-radius: 999px;
    padding: 0.1rem 0.48rem;
    font-size: 0.74rem;
    font-weight: 800;
}}

.pp-vpill-wait {{
    background-color: rgba(217, 119, 6, 0.15);
    color: #92400E !important;
    border: 1px solid rgba(217, 119, 6, 0.45);
    border-radius: 999px;
    padding: 0.1rem 0.48rem;
    font-size: 0.74rem;
    font-weight: 800;
}}

.pp-vpill-skip {{
    background-color: rgba(220, 38, 38, 0.12);
    color: #991B1B !important;
    border: 1px solid rgba(220, 38, 38, 0.4);
    border-radius: 999px;
    padding: 0.1rem 0.48rem;
    font-size: 0.74rem;
    font-weight: 800;
}}

.pp-vpill-fair {{
    background-color: var(--c-primary-tint);
    color: var(--text-heading) !important;
    border: 1px solid var(--c-blue-200);
    border-radius: 999px;
    padding: 0.1rem 0.48rem;
    font-size: 0.74rem;
    font-weight: 800;
}}

.pp-user-badge {{
    background-color: var(--c-primary-tint);
    border: 1px solid var(--card-border);
    border-radius: 12px;
    padding: 0.75rem 0.9rem;
    margin-bottom: 0.55rem;
}}

.pp-table-wrap {{
    width: 100%;
    overflow-x: auto;
    border: 1px solid var(--card-border);
    border-radius: 14px;
    background-color: var(--card-bg);
}}

.pp-html-table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 0.93rem;
}}

.pp-html-table th {{
    text-align: left;
    padding: 11px 14px;
    background-color: var(--c-primary-tint);
    color: var(--text-heading) !important;
    font-size: 0.93rem;
    font-weight: 700;
    border-bottom: 1px solid var(--card-border);
}}

.pp-html-table td {{
    padding: 11px 14px;
    color: var(--text-body) !important;
    font-size: 0.93rem;
    border-bottom: 1px solid var(--card-border);
}}

.pp-html-table tr:last-child td {{
    border-bottom: none;
}}

.pp-html-table tr:hover td {{
    background-color: var(--c-blue-100-tint);
}}
</style>
"""
    st.markdown(css, unsafe_allow_html=True)
    return tokens


def render_theme_toggle_button() -> None:
    """Render the pill-shaped Light/Dark Mode toggle button in the top-right header."""
    current = init_theme()
    label = "🌙 Dark Mode" if current == "light" else "☀️ Light Mode"
    st.markdown('<div class="pp-theme-toggle">', unsafe_allow_html=True)
    if st.button(label, key="pp_theme_toggle_btn", use_container_width=True):
        st.session_state["theme"] = "dark" if current == "light" else "light"
        st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)
