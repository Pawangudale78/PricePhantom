"""Compulsory standalone Sign In & Sign Up authentication view for PricePhantom."""

from __future__ import annotations

import streamlit as st

from backend.database.connection import get_db_status
from backend.services.auth_service import authenticate_user, register_user


def render_auth_view() -> None:
    """Render a centered, Cool Blues Sign In / Sign Up gate."""
    st.markdown(
        """
        <style>
        /* Hide Streamlit's 'Press Enter to submit form' hint */
        div[data-testid="InputInstructions"] {
            display: none !important;
        }
        /* Hide Edge's native password reveal icon so only Streamlit's eye toggle shows */
        input::-ms-reveal,
        input::-ms-clear {
            display: none !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.markdown('<div style="height:1.1rem;"></div>', unsafe_allow_html=True)
    _, center_col, _ = st.columns([1.05, 1.9, 1.05])

    with center_col:
        st.markdown(
            '<div class="pp-hero-banner" style="text-align:center;">'
            '<div class="pp-hero-meta" style="justify-content:center;">'
            '<span class="pp-pill">🔒 Account Required</span>'
            "</div>"
            '<h2 class="pp-hero-title">Sign In or Create Your Account</h2>'
            '<p style="margin:0.45rem 0 0 0; font-size:1rem; opacity:0.92;">'
            "Authentication is required to audit products, track cross-store prices, and save your viewed product history."
            "</p>"
            "</div>",
            unsafe_allow_html=True,
        )

        with st.container(border=True, key="pp_card_auth"):
            tab_signin, tab_signup = st.tabs(["Sign In", "Sign Up"])

            with tab_signin:
                with st.form("pp_signin_form", clear_on_submit=False):
                    si_identifier = st.text_input(
                        "Email or Username",
                        key="pp_si_identifier",
                        placeholder="you@example.com or username",
                    )
                    si_password = st.text_input(
                        "Password",
                        type="password",
                        key="pp_si_password",
                        placeholder="Enter your password",
                    )
                    si_submit = st.form_submit_button(
                        "Sign In",
                        type="primary",
                        use_container_width=True,
                    )

                if si_submit:
                    res = authenticate_user(si_identifier, si_password)
                    if res.get("ok"):
                        st.session_state["auth_user"] = res["user"]
                        st.rerun()
                    else:
                        st.error(res.get("error") or "Unable to sign in.")

            with tab_signup:
                with st.form("pp_signup_form", clear_on_submit=False):
                    su_name = st.text_input(
                        "Full Name",
                        key="pp_su_name",
                        placeholder="Pawan Gudale",
                    )
                    su_username = st.text_input(
                        "Username",
                        key="pp_su_username",
                        placeholder="pawan_gudale (3-30 letters, numbers, _)",
                    )
                    su_email = st.text_input(
                        "Email Address",
                        key="pp_su_email",
                        placeholder="you@example.com",
                    )
                    su_mobile = st.text_input(
                        "Mobile Number (Optional)",
                        key="pp_su_mobile",
                        placeholder="+91 9876543210",
                    )
                    su_password = st.text_input(
                        "Password",
                        type="password",
                        key="pp_su_password",
                        placeholder="Minimum 6 characters",
                    )
                    su_confirm = st.text_input(
                        "Confirm Password",
                        type="password",
                        key="pp_su_confirm",
                        placeholder="Re-enter your password",
                    )
                    su_submit = st.form_submit_button(
                        "Create Account",
                        type="primary",
                        use_container_width=True,
                    )

                if su_submit:
                    res = register_user(
                        name=su_name,
                        username=su_username,
                        email=su_email,
                        password=su_password,
                        confirm_password=su_confirm,
                        mobile=su_mobile,
                    )
                    if res.get("ok"):
                        st.session_state["auth_user"] = res["user"]
                        st.rerun()
                    else:
                        st.error(res.get("error") or "Unable to create account.")

            db_status = get_db_status()
            if not db_status.get("connected"):
                st.warning(
                    f"Database offline: {db_status.get('error') or 'Check MONGO_URI in .env'}"
                )