"""MedPortal (Google Workspace) sign-in using Streamlit's built-in OIDC support.

Configure in .streamlit/secrets.toml (see secrets.toml.example):
    [auth]                       redirect_uri, cookie_secret
    [auth.google]                client_id, client_secret, server_metadata_url
    ALLOWED_DOMAINS = ["medportal.ca"]
    ALLOWED_EMAILS  = []         # optional extra individual accounts
    AUTH_DISABLED   = false      # true only for local development
"""
from __future__ import annotations

import html

import streamlit as st


def _secret(name, default=None):
    try:
        return st.secrets.get(name, default)
    except Exception:  # noqa: BLE001  (no secrets file)
        return default


def _login_page(msg: str = "") -> None:
    st.markdown(
        f"""
        <div class="login-card">
          <div class="login-kicker">McMaster University · Undergraduate MD Program</div>
          <h1>Assessment Item Studio</h1>
          <p>Drafts concept application, professional integration, progress and clerkship items from program
          objectives and the national blueprint, with independent answer, equity and format checks.</p>
          <p class="login-small">MedPortal accounts only. {html.escape(msg)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    c = st.columns([1, 1, 1])[1]
    with c:
        if st.button("Sign in with MedPortal", type="primary", width="stretch"):
            st.login("google")


def require_login() -> dict:
    """Stops the script unless a permitted MedPortal user is signed in. Returns {email, name}."""
    if _secret("AUTH_DISABLED", False):
        return {"email": _secret("DEV_EMAIL", "developer@medportal.ca"), "name": "Developer (auth disabled)"}

    try:
        has_auth = "auth" in st.secrets
    except Exception:  # noqa: BLE001
        has_auth = False
    if not has_auth:
        st.error("Sign-in is not configured. Add an [auth] section to .streamlit/secrets.toml "
                 "(see secrets.toml.example), or set AUTH_DISABLED = true for local development.")
        st.stop()

    if not st.user.is_logged_in:
        _login_page()
        st.stop()

    email = (st.user.get("email") or "").lower()
    domains = [d.lower().lstrip("@") for d in _secret("ALLOWED_DOMAINS", ["medportal.ca"])]
    extra = [e.lower() for e in _secret("ALLOWED_EMAILS", [])]
    verified = st.user.get("email_verified", True)
    if not verified or not (email in extra or any(email.endswith("@" + d) for d in domains)):
        _login_page(f"The account {email or '(unknown)'} is not permitted.")
        if st.button("Sign out and try another account"):
            st.logout()
        st.stop()
    return {"email": email, "name": st.user.get("name") or email}
