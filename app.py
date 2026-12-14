"""PricePhantom: Cloud-Based E-Commerce Deceptive Pricing Auditor & Cross-Platform Watchdog.

Gates access behind the standalone Sign In / Sign Up view when `auth_user` is not
present in `st.session_state`, and renders the streamlined 3-zone consumer shopping
intelligence workspace once authenticated.
"""

from __future__ import annotations

import streamlit as st

st.set_page_config(
    page_title="PricePhantom — Deceptive Pricing Auditor",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

from backend.services.cloud_worker import start_cloud_worker
from frontend.components.theme import (
    init_theme,
    inject_cool_blues_theme,
    render_theme_toggle_button,
)
from frontend.views.auth_view import render_auth_view
from frontend.views.dashboard_view import render_dashboard_view


def main() -> None:
    """Application entry point."""
    init_theme()
    inject_cool_blues_theme()
    start_cloud_worker()

    if not st.session_state.get("auth_user"):
        header_left, header_right = st.columns([4.2, 1.0], vertical_alignment="center")
        with header_left:
            st.markdown(
                '<h1 class="pp-header-title">🛡️ PricePhantom: E-Commerce Deceptive Pricing Auditor</h1>'
                '<p class="pp-header-sub">'
                "Real-Time Deceptive Pricing &amp; Market Value Auditor"
                "</p>",
                unsafe_allow_html=True,
            )
        with header_right:
            render_theme_toggle_button()

        st.markdown('<div style="height:0.65rem;"></div>', unsafe_allow_html=True)
        render_auth_view()
    else:
        render_dashboard_view()


if __name__ == "__main__":
    main()
