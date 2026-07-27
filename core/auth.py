"""Supabase Auth session helpers for RO Shield."""

from __future__ import annotations

import base64
import json
import os
import re
from typing import Callable

import streamlit as st

from .html_embed import embed_script
from .supabase_config import load_supabase_credentials
from .personnel_roles import format_roles_display, parse_personnel_roles

AUTH_SESSION_KEY = "supabase_auth_session"
AUTH_USER_KEY = "supabase_auth_user"
PASSWORD_RECOVERY_KEY = "password_recovery_pending"

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

RO_GUARD_LOGO_SVG = """
<svg viewBox="0 0 72 82" role="img" aria-label="RO Guard">
<path d="M36 4 L66 18 V40 C66 58 52 72 36 78 C20 72 6 58 6 40 V18 Z" fill="#2563eb" stroke="#1d4ed8" stroke-width="1.5"/>
<text x="36" y="46" text-anchor="middle" fill="#ffffff" font-size="20" font-weight="800" font-family="Arial, sans-serif">RO</text>
<path d="M28 52 L34 58 L46 44" fill="none" stroke="#ffffff" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/>
</svg>
""".strip()


def normalize_email(email: str) -> str:
    return str(email or "").strip().lower()


def is_valid_email(email: str) -> bool:
    return bool(EMAIL_PATTERN.match(normalize_email(email)))


def describe_supabase_key(key: str) -> str:
    text = str(key or "").strip()
    if not text:
        return "missing"
    if text.startswith("sb_publishable_"):
        return "publishable"
    if text.startswith("sb_secret_"):
        return "secret"
    if text.startswith("eyJ"):
        try:
            payload = text.split(".")[1]
            payload += "=" * (-len(payload) % 4)
            data = json.loads(base64.urlsafe_b64decode(payload))
            role = str(data.get("role") or "")
            if role == "service_role":
                return "service_role_jwt"
            if role == "anon":
                return "anon_jwt"
        except Exception:
            return "jwt"
        return "jwt"
    return "unknown"


def diagnose_supabase_client_key(key: str) -> str | None:
    """Return a user-facing warning when SUPABASE_KEY is the wrong type for login."""
    kind = describe_supabase_key(key)
    if kind == "missing":
        return "Supabase is not configured. Add `SUPABASE_URL` and `SUPABASE_KEY` to `.env`."
    if kind == "secret":
        return (
            "Your `SUPABASE_KEY` looks like a **secret** key (`sb_secret_...`). "
            "Login needs the **publishable** or **anon** key from Supabase → Project Settings → API."
        )
    if kind == "service_role_jwt":
        return (
            "Your `SUPABASE_KEY` is the **service_role** key. "
            "Login needs the **anon** or **publishable** key instead."
        )
    return None


def probe_supabase_auth_access(supabase, *, url: str = "", key: str = "") -> tuple[bool, str]:
    """Quick health check before sign-in — catches bad local API keys early."""
    if supabase is None:
        return False, "Supabase client is not configured."

    key_warning = diagnose_supabase_client_key(key)
    if key_warning:
        return False, key_warning

    try:
        supabase.auth.get_session()
    except Exception:
        pass

    try:
        settings = supabase.auth.get_settings()
        if settings is not None:
            return True, ""
    except AttributeError:
        pass
    except Exception as exc:
        message = str(exc)
        lowered = message.lower()
        if "403" in message or "forbidden" in lowered:
            return False, (
                "Supabase rejected the API key (403 Forbidden). "
                "Copy the **publishable** or **anon** key from Supabase → Project Settings → API "
                "into local `.env`, then restart the app."
            )
        if "401" in message or "invalid api key" in lowered:
            return False, "Supabase rejected the API key (401). Check `SUPABASE_KEY` in `.env`."

    if url and key:
        try:
            import httpx

            with httpx.Client(trust_env=False, timeout=12) as client:
                response = client.get(
                    f"{str(url).rstrip('/')}/auth/v1/settings",
                    headers={"apikey": key, "Authorization": f"Bearer {key}"},
                )
            if response.status_code == 200:
                return True, ""
            if response.status_code in (401, 403):
                return False, (
                    f"Supabase auth settings returned {response.status_code}. "
                    "Use the **publishable** or **anon** key from the same project as `SUPABASE_URL`."
                )
        except Exception:
            pass

    return True, ""


def render_login_supabase_diagnostics(supabase, *, url: str = "", key: str = "") -> None:
    if not url or not key:
        url, key = load_supabase_credentials()
    ok, message = probe_supabase_auth_access(supabase, url=url, key=key)
    if ok:
        kind = describe_supabase_key(key)
        if kind in ("publishable", "anon_jwt"):
            st.caption(f"Supabase connection OK ({kind.replace('_', ' ')} key detected).")
        return
    st.error(message)


def app_redirect_url() -> str:
    url = os.getenv("RO_SHIELD_APP_URL", "").strip()
    if not url:
        try:
            url = str(st.secrets.get("RO_SHIELD_APP_URL", "")).strip()
        except Exception:
            url = ""
    if not url:
        url = "http://localhost:8531"
    return url.rstrip("/")


def inject_auth_hash_bridge() -> None:
    """Move Supabase recovery tokens from URL hash into query params for Streamlit."""
    embed_script(
        """
        <script>
        (function () {
          try {
            const parent = window.parent;
            const href = parent.location.href;
            if (!href.includes("#")) return;
            const hash = parent.location.hash.startsWith("#")
              ? parent.location.hash.substring(1)
              : parent.location.hash;
            const hashParams = new URLSearchParams(hash);
            if (!hashParams.get("access_token")) return;
            const url = new URL(href.split("#")[0]);
            hashParams.forEach((value, key) => url.searchParams.set(key, value));
            parent.location.replace(url.toString());
          } catch (e) {}
        })();
        </script>
        """,
    )


def get_stored_session() -> dict | None:
    session = st.session_state.get(AUTH_SESSION_KEY)
    return session if isinstance(session, dict) else None


def is_authenticated() -> bool:
    session = get_stored_session()
    user = st.session_state.get(AUTH_USER_KEY)
    return bool(
        session
        and session.get("access_token")
        and session.get("refresh_token")
        and isinstance(user, dict)
        and user.get("email")
    )


def auth_user_email() -> str:
    user = st.session_state.get(AUTH_USER_KEY) or {}
    return str(user.get("email") or "").strip()


def auth_user_id() -> str:
    user = st.session_state.get(AUTH_USER_KEY) or {}
    return str(user.get("id") or "").strip()


def _store_session(session) -> None:
    st.session_state[AUTH_SESSION_KEY] = {
        "access_token": session.access_token,
        "refresh_token": session.refresh_token,
    }


def _store_auth_user(user) -> None:
    st.session_state[AUTH_USER_KEY] = {
        "id": user.id,
        "email": user.email,
        "user_metadata": dict(user.user_metadata or {}),
    }


def clear_auth_session() -> None:
    for key in (AUTH_SESSION_KEY, AUTH_USER_KEY):
        st.session_state.pop(key, None)
    for key in ("current_person_id", "current_person_name", "current_person_role", "current_person_roles"):
        st.session_state.pop(key, None)
    # Land on Morning Briefing after the next sign-in.
    st.session_state.pop("main_section_nav", None)
    st.session_state.pop("_rg_last_section", None)
    try:
        from .popps_report import clear_popps_session_state

        clear_popps_session_state()
    except Exception:
        pass


_SOFT_REFRESH_PRESERVE_KEYS = frozenset({
    AUTH_SESSION_KEY,
    AUTH_USER_KEY,
    "appearance",
    "_display_theme",
    "current_person_id",
    "current_person_name",
    "current_person_role",
    "current_person_roles",
    "user_display_prefs",
    "_display_prefs_theme",
    "popps_parsed_report",
    "popps_upload_name",
    "popps_restored_from_cloud",
    "popps_restored_meta",
})
SOFT_REFRESH_REQUEST_KEY = "_soft_refresh_requested"


def request_soft_refresh() -> None:
    st.session_state[SOFT_REFRESH_REQUEST_KEY] = True


def run_soft_refresh_if_requested(supabase) -> bool:
    if not st.session_state.pop(SOFT_REFRESH_REQUEST_KEY, False):
        return False
    trigger_soft_refresh(supabase)
    return True


def trigger_soft_refresh(supabase) -> None:
    """Reload app data and UI state without clearing the Supabase login session."""
    preserved = {
        key: st.session_state.get(key)
        for key in list(st.session_state.keys())
        if key in _SOFT_REFRESH_PRESERVE_KEYS
        or str(key).startswith("_popps_hydrate_")
    }

    st.cache_data.clear()

    for key in list(st.session_state.keys()):
        if key not in preserved:
            del st.session_state[key]

    for key, value in preserved.items():
        st.session_state[key] = value

    st.session_state["_soft_refresh_notice"] = True
    st.session_state["_display_widget_resync"] = True
    apply_session_to_client(supabase, get_stored_session())
    sync_personnel_identity(supabase)


def apply_session_to_client(supabase, session_dict: dict | None) -> None:
    if supabase is None or not session_dict:
        return
    access_token = session_dict.get("access_token")
    refresh_token = session_dict.get("refresh_token")
    if not access_token or not refresh_token:
        return
    try:
        supabase.auth.set_session(access_token, refresh_token)
    except Exception:
        pass


def restore_client_session(supabase) -> bool:
    session_dict = get_stored_session()
    if not session_dict or supabase is None:
        return False
    try:
        response = supabase.auth.set_session(
            session_dict["access_token"],
            session_dict["refresh_token"],
        )
        if response and getattr(response, "user", None):
            _store_auth_user(response.user)
            if getattr(response, "session", None):
                _store_session(response.session)
            return True
        user_response = supabase.auth.get_user(session_dict["access_token"])
        if user_response and getattr(user_response, "user", None):
            _store_auth_user(user_response.user)
            return True
    except Exception:
        clear_auth_session()
    return False


def sign_in_with_password(supabase, email: str, password: str) -> tuple[bool, str]:
    email = str(email or "").strip().lower()
    password = str(password or "")
    if not email or not password:
        return False, "Enter your email and password."
    if supabase is None:
        return False, "Supabase is not configured."

    try:
        response = supabase.auth.sign_in_with_password(
            {"email": email, "password": password}
        )
    except Exception as exc:
        message = str(exc)
        lowered = message.lower()
        if "403" in message or "forbidden" in lowered:
            return False, (
                "Sign in blocked (403 Forbidden). This is usually your Supabase **API key** in `.env`, "
                "not your password. Use the **publishable** or **anon** key from Supabase → "
                "Project Settings → API — not the secret/service_role key. "
                "Then stop Terminal and restart with `./run.sh`."
            )
        if "api key" in lowered and ("missing" in lowered or "required" in lowered or "not found" in lowered):
            return False, (
                "Supabase API key is missing for this app session. "
                "Add `SUPABASE_URL` and `SUPABASE_KEY` to `ro_guard/.env`, then stop Terminal and run `./run.sh` again. "
                "Use the **publishable** or **anon** key — not the secret/service_role key."
            )
        if "invalid login credentials" in lowered or "invalid email or password" in lowered:
            return False, "Invalid email or password."
        if "email not confirmed" in lowered:
            return False, "Confirm your email address before signing in."
        return False, f"Sign in failed: {message}"

    if not response.session or not response.user:
        return False, "Sign in failed. Check your email and password."

    _store_session(response.session)
    _store_auth_user(response.user)
    apply_session_to_client(supabase, get_stored_session())
    try:
        from .popps_report import clear_popps_session_state

        clear_popps_session_state()
    except Exception:
        pass
    return True, ""


def sign_out(supabase) -> None:
    if supabase is not None:
        try:
            supabase.auth.sign_out()
        except Exception:
            pass
    clear_auth_session()
    st.session_state.pop(PASSWORD_RECOVERY_KEY, None)


def request_password_reset(supabase, email: str) -> tuple[bool, str]:
    email = normalize_email(email)
    if not email:
        return False, "Enter your email address."
    if not is_valid_email(email):
        return False, "Enter a valid email address."
    if supabase is None:
        return False, "Supabase is not configured."

    redirect_to = f"{app_redirect_url()}/"
    try:
        supabase.auth.reset_password_for_email(
            email,
            {"redirect_to": redirect_to},
        )
    except Exception as exc:
        return False, f"Could not send reset email: {exc}"

    return (
        True,
        f"If an account exists for **{email}**, a password reset link has been sent. "
        "Check your inbox (and spam folder).",
    )


def recovery_tokens_from_query() -> dict | None:
    query = st.query_params
    if query.get("type") != "recovery":
        return None
    access_token = query.get("access_token")
    refresh_token = query.get("refresh_token")
    if not access_token or not refresh_token:
        return None
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
    }


def bootstrap_recovery_session(supabase) -> bool:
    """Restore a password-reset session from URL tokens (survives browser refresh)."""
    tokens = recovery_tokens_from_query()
    if tokens:
        st.session_state[AUTH_SESSION_KEY] = tokens
        st.session_state[PASSWORD_RECOVERY_KEY] = True
    elif not st.session_state.get(PASSWORD_RECOVERY_KEY):
        return False

    session_dict = get_stored_session()
    if not session_dict or supabase is None:
        return False

    apply_session_to_client(supabase, session_dict)

    try:
        response = supabase.auth.set_session(
            session_dict["access_token"],
            session_dict["refresh_token"],
        )
        if response and getattr(response, "user", None):
            _store_auth_user(response.user)
            if getattr(response, "session", None):
                _store_session(response.session)
            return True
    except Exception:
        pass

    try:
        user_response = supabase.auth.get_user(session_dict["access_token"])
        if user_response and getattr(user_response, "user", None):
            _store_auth_user(user_response.user)
            apply_session_to_client(supabase, session_dict)
            return True
    except Exception:
        pass

    return bool(st.session_state.get(AUTH_USER_KEY))


def capture_recovery_from_query(supabase) -> bool:
    return bootstrap_recovery_session(supabase)


def is_password_recovery_mode() -> bool:
    if st.session_state.get(PASSWORD_RECOVERY_KEY):
        return True
    return recovery_tokens_from_query() is not None


def ensure_auth_client_ready(supabase) -> bool:
    if is_authenticated():
        apply_session_to_client(supabase, get_stored_session())
        return True
    if is_password_recovery_mode():
        return bootstrap_recovery_session(supabase)
    return False


def clear_recovery_query_params() -> None:
    for key in ("type", "access_token", "refresh_token", "expires_in", "token_type"):
        if key in st.query_params:
            del st.query_params[key]


def update_password(supabase, new_password: str) -> tuple[bool, str]:
    if len(new_password) < 8:
        return False, "Password must be at least 8 characters."
    if supabase is None:
        return False, "Supabase is not configured."
    if not ensure_auth_client_ready(supabase):
        return False, "Your reset session expired. Request a new reset link below."
    try:
        response = supabase.auth.update_user({"password": new_password})
        if response and getattr(response, "user", None):
            if getattr(response, "session", None):
                _store_session(response.session)
            _store_auth_user(response.user)
            st.session_state.pop(PASSWORD_RECOVERY_KEY, None)
            clear_recovery_query_params()
            return True, ""
        return False, "Password update failed."
    except Exception as exc:
        return False, f"Password update failed: {exc}"


def _render_recovery_expired_help(supabase) -> None:
    st.error(
        "This password reset link is invalid or has expired. "
        "Reset links are single-use — if you refreshed the page, you may need a new one."
    )
    st.markdown("**Request a new reset link**")
    with st.form("recovery_resend_form"):
        reset_email = st.text_input(
            "Account email",
            placeholder="you@dealership.com",
            key="recovery_resend_email",
        )
        send_reset = st.form_submit_button("Email new reset link", use_container_width=True)
    if send_reset:
        ok, message = request_password_reset(supabase, reset_email)
        if ok:
            st.success(message)
        else:
            st.error(message)
    if st.button("Back to sign in", key="recovery_back_to_login"):
        clear_recovery_query_params()
        st.session_state.pop(PASSWORD_RECOVERY_KEY, None)
        st.rerun()


def lookup_personnel_by_email(supabase, email: str) -> dict | None:
    if supabase is None or not email:
        return None
    try:
        response = (
            supabase.table("personnel")
            .select("id, name, role, roles, email")
            .eq("email", normalize_email(email))
            .eq("active", True)
            .limit(1)
            .execute()
        )
        rows = response.data or []
        return rows[0] if rows else None
    except Exception:
        return None


def sync_personnel_identity(supabase) -> None:
    """Map the authenticated user to personnel when email is linked."""
    email = auth_user_email()
    if not email:
        return

    user = st.session_state.get(AUTH_USER_KEY) or {}
    metadata = user.get("user_metadata") or {}
    display_name = str(
        metadata.get("full_name")
        or metadata.get("name")
        or metadata.get("display_name")
        or ""
    ).strip()

    person = lookup_personnel_by_email(supabase, email)
    if person:
        roles = parse_personnel_roles(person)
        st.session_state.current_person_id = person.get("id")
        st.session_state.current_person_name = str(person.get("name") or display_name or email)
        st.session_state.current_person_roles = roles
        st.session_state.current_person_role = format_roles_display(roles)
        return

    st.session_state.current_person_id = None
    st.session_state.current_person_name = display_name or email
    st.session_state.current_person_roles = []
    st.session_state.current_person_role = ""


def _mark_login_page() -> None:
    st.markdown('<div class="ro-login-active"></div>', unsafe_allow_html=True)


def _render_login_brand_panel(*, headline: str, lede: str, compact: bool = False) -> None:
    panel_class = "login-brand-panel login-brand-panel-compact" if compact else "login-brand-panel"
    logo_block = f"""
<div class="login-brand-top">
<div class="login-brand-row">
<div class="login-logo-shield" aria-hidden="true">
{RO_GUARD_LOGO_SVG}
</div>
<div class="login-brand-text">
<div class="login-brand-name">RO GUARD</div>
<div class="login-brand-sub">Warranty Software</div>
</div>
</div>
<div class="login-badge">Patent Pending</div>
</div>
""".strip()

    features_block = """
<div class="login-features">
<div class="login-feature"><div class="login-feature-icon">&#128737;</div><div><strong>Prevent Claim Rejections</strong><span>Catch hard stops before submission</span></div></div>
<div class="login-feature"><div class="login-feature-icon">&#128203;</div><div><strong>Audit-Ready Every Time</strong><span>Guided review with manual intelligence</span></div></div>
<div class="login-feature"><div class="login-feature-icon">&#128200;</div><div><strong>Maximize Warranty Recovery</strong><span>Protect profits and prove ROI</span></div></div>
</div>
<div class="login-strapline"><span>Audit Protection · Claim Approval</span><span>Protect Profits · Drive Performance</span></div>
""".strip()

    html = (
        f'<div class="{panel_class}">{logo_block}'
        f'<div class="login-brand-dark">'
        f'<h2 class="login-headline">{headline}</h2>'
        f'<p class="login-lede">{lede}</p>'
    )
    if not compact:
        html += features_block
    html += '<div class="login-bottom-bar">Control the Claim · Protect the Profit</div></div></div>'
    st.markdown(html, unsafe_allow_html=True)


def render_login_page(
    supabase,
    *,
    apply_style: Callable[[str], None],
    supabase_url: str = "",
    supabase_key: str = "",
) -> None:
    apply_style("Dark")
    _mark_login_page()
    inject_auth_hash_bridge()

    if recovery_tokens_from_query():
        st.info("Loading your password reset…")
        if bootstrap_recovery_session(supabase):
            st.rerun()
        return

    brand_col, form_col = st.columns([1.05, 0.95], gap="large")
    with brand_col:
        _render_login_brand_panel(
            headline='Smarter Claims. <span>Stronger Profits.</span>',
            lede="Audit warranty ROs, catch compliance gaps, and protect claim dollars before they leave your store.",
        )

    with form_col:
        st.markdown('<div class="login-form-column-marker"></div>', unsafe_allow_html=True)
        st.markdown('<p class="login-form-title">Sign In</p>', unsafe_allow_html=True)
        st.caption("Use your dealership account to access review, reporting, and admin tools.")
        render_login_supabase_diagnostics(
            supabase,
            url=supabase_url,
            key=supabase_key,
        )

        with st.form("ro_shield_login_form", clear_on_submit=False):
            email = st.text_input("Email", placeholder="you@dealership.com")
            password = st.text_input("Password", type="password")
            submit = st.form_submit_button("Sign In", type="primary", use_container_width=True)

        if submit:
            ok, error = sign_in_with_password(supabase, email, password)
            if ok:
                sync_personnel_identity(supabase)
                st.rerun()
            st.error(error)

        with st.expander("Forgot your password?"):
            st.caption(
                "We will email you a secure link to reset your password. "
                "Open the link once, set your new password, and **do not refresh** until finished."
            )
            with st.form("ro_shield_forgot_password_form"):
                reset_email = st.text_input(
                    "Account email",
                    placeholder="you@dealership.com",
                    key="forgot_password_email",
                )
                send_reset = st.form_submit_button(
                    "Email reset link",
                    use_container_width=True,
                )
            if send_reset:
                ok, message = request_password_reset(supabase, reset_email)
                if ok:
                    st.success(message)
                else:
                    st.error(message)

    st.markdown(
        """
        <p class="login-footer-note">
            Accounts are created by your administrator. Your login email must match
            the <strong>Email</strong> field on your Personnel record in Admin.
        </p>
        """,
        unsafe_allow_html=True,
    )


def render_password_reset_page(supabase, *, apply_style: Callable[[str], None]) -> None:
    apply_style("Dark")
    _mark_login_page()
    inject_auth_hash_bridge()
    bootstrap_recovery_session(supabase)

    if not ensure_auth_client_ready(supabase):
        brand_col, form_col = st.columns([1.05, 0.95], gap="large")
        with form_col:
            _render_recovery_expired_help(supabase)
        return

    brand_col, form_col = st.columns([1.05, 0.95], gap="large")
    with brand_col:
        _render_login_brand_panel(
            headline='Set a <span>New Password</span>',
            lede="Choose a secure password for your RO Guard account.",
            compact=True,
        )

    with form_col:
        st.markdown('<div class="login-form-column-marker"></div>', unsafe_allow_html=True)
        st.markdown('<p class="login-form-title">Update Password</p>', unsafe_allow_html=True)

        st.info(
            "Stay on this page until your password is saved. "
            "If you refresh before finishing, you may need to request a new reset link."
        )

        with st.form("ro_shield_new_password_form"):
            new_password = st.text_input("New password", type="password")
            confirm_password = st.text_input("Confirm new password", type="password")
            submit = st.form_submit_button("Update password", type="primary", use_container_width=True)

        if submit:
            if new_password != confirm_password:
                st.error("Passwords do not match.")
            else:
                ok, error = update_password(supabase, new_password)
                if ok:
                    sync_personnel_identity(supabase)
                    st.success("Password updated. Signing you in…")
                    st.rerun()
                else:
                    st.error(error)


def render_sidebar_brand() -> None:
    st.sidebar.markdown(
        f"""
<div class="app-sidebar-brand">
<div class="app-sidebar-logo">{RO_GUARD_LOGO_SVG}</div>
<div class="app-sidebar-text">
<div class="app-sidebar-name">RO GUARD</div>
<div class="app-sidebar-sub">Warranty Software</div>
<div class="app-sidebar-badge">Patent Pending</div>
</div>
</div>
        """,
        unsafe_allow_html=True,
    )


def render_authenticated_sidebar(supabase) -> None:
    name = str(st.session_state.get("current_person_name") or auth_user_email() or "User")
    roles = st.session_state.get("current_person_roles") or []
    if not roles:
        legacy = str(st.session_state.get("current_person_role") or "").strip()
        if legacy:
            roles = [p.strip() for p in legacy.split(" · ")] if " · " in legacy else [legacy]
    roles_text = format_roles_display(roles) if roles else ""

    st.sidebar.markdown("### Account")
    st.sidebar.markdown(f"**{name}**")
    if roles_text:
        label = f"Roles: **{roles_text}**"
        if "Admin" in roles:
            label += " (full access)"
        st.sidebar.caption(label)
    else:
        email = auth_user_email()
        st.sidebar.caption(email)
        st.sidebar.caption(
            "No personnel role linked — ask a Manager to add your login email under Admin → Personnel."
        )

    if st.sidebar.button("Sign out", use_container_width=True, key="auth_sign_out_btn"):
        sign_out(supabase)
        st.rerun()

    from .deployment_admin import render_admin_profile_deployment_sidebar

    render_admin_profile_deployment_sidebar()
