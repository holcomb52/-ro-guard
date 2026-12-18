"""JARVIS browser command center — chat HUD (local owner tool, not deployed to stores)."""

from __future__ import annotations

import inspect
import subprocess
from datetime import timedelta
from pathlib import Path

import streamlit as st

from jarvis.assistant import ask_jarvis
from jarvis.cloud_snapshot import SNAPSHOT_PATH, load_snapshot, snapshot_age_label


def _data_cache_key() -> str:
    """Invalidate Streamlit cache when cloud_snapshot.json changes."""
    if SNAPSHOT_PATH.is_file():
        return f"snap-{SNAPSHOT_PATH.stat().st_mtime_ns}"
    return "no-snap"
from jarvis.app_links import (
    RECALLPULSE_CLOUD_URL,
    RO_GUARD_CLOUD_URL,
    resolve_fixed_ops_hub_url,
    resolve_recallpulse_url,
    resolve_ro_guard_url,
    using_production_cloud,
)
from jarvis.config import JARVIS_PORT, OLLAMA_MODEL, PROJECT_ROOT
from jarvis.context import build_context
from jarvis.dashboards import render_dashboards_tab
from jarvis.hud_theme import (
    build_static_brief,
    inject_hud_theme,
    render_app_launcher_links,
    render_command_center_full,
    render_header,
    render_quick_launch_chips,
)
from jarvis.voice_state import (
    VOICE_LISTENING,
    VOICE_OFFLINE,
    VOICE_SPEAKING,
    VOICE_THINKING,
    is_listener_running,
    read_voice_state,
)
from jarvis.ollama import list_models, ping
from jarvis.popps_snapshot import format_popps_context, load_active_popps_bundle
from jarvis.supabase_client import (
    get_client,
    load_metrics,
    load_popps_bundle,
    load_popps_snapshot,
    load_recall_pulse_full_bundle,
    load_recall_pulse_snapshot,
    load_review_dataframe,
    prepare_month_to_date_review_bundle,
)
from jarvis.voice import (
    default_tts_voice,
    list_mac_voices,
    speak_text,
    transcribe_audio,
    voice_stack_status,
)

st.set_page_config(
    page_title="JARVIS · Command Center",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

QUICK_PROMPTS = [
    "Summarize our warranty audit performance in plain English.",
    "Which advisors need coaching based on hard stops and scores?",
    "What rejection patterns should we fix first?",
    "How many claims are still pending an OEM outcome?",
    "Summarize our latest POPPS report — DAZE, top problems, and priorities.",
    "Which POPPS priority repair groups need claim notes first?",
    "How many open recalls need follow-up in RecallPulse?",
    "What is our open declined service dollar total in RecallPulse?",
    "Which declined service customers have the most open dollars?",
    "Which RecallPulse agents logged the most calls this week?",
    "What should I focus on this week as warranty manager?",
]

MORNING_BRIEF_PROMPT = (
    "Give me a concise morning brief for the warranty manager: 3–5 short sentences, "
    "plain English, actionable priorities. Mention pending OEM outcomes, rejections, "
    "POPPS DAZE or priority repair groups when present, and any advisor or pattern "
    "that needs attention. No fluff."
)

# Single source of truth: jarvis/BUILD (stamped into logs on server start).
_BUILD_FILE = PROJECT_ROOT / "BUILD"
_RUNNING_BUILD_FILE = PROJECT_ROOT.parent / "chat" / "logs" / "jarvis-running-build.txt"
JARVIS_BUILD = (
    _BUILD_FILE.read_text(encoding="utf-8").strip()
    if _BUILD_FILE.is_file()
    else "unknown"
)
_VOICE_BOOTSTRAP_SCRIPT = PROJECT_ROOT / "scripts" / "jarvis-voice-terminal.sh"


def _running_build() -> str:
    if not _RUNNING_BUILD_FILE.is_file():
        return ""
    try:
        return _RUNNING_BUILD_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _bootstrap_hands_free_voice() -> None:
    """Bookmark opens http://127.0.0.1:8765 directly — start voice if missing."""
    if st.session_state.get("jarvis_voice_bootstrapped"):
        return
    st.session_state.jarvis_voice_bootstrapped = True
    if is_listener_running():
        return
    script = _VOICE_BOOTSTRAP_SCRIPT
    if not script.is_file():
        return
    try:
        subprocess.Popen(
            ["/bin/bash", str(script)],
            cwd=str(PROJECT_ROOT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        pass


_MAIN_TABS = ("dashboards", "chat", "voice")
_MAIN_TAB_LABELS = ("Dashboards", "Chat", "Voice")


def _ensure_chat_state() -> None:
    if "jarvis_messages" not in st.session_state:
        st.session_state.jarvis_messages = []
    if "morning_brief" not in st.session_state:
        st.session_state.morning_brief = ""
    if "hud_kiosk_mode" not in st.session_state:
        st.session_state.hud_kiosk_mode = False
    if "jarvis_main_tab" not in st.session_state:
        st.session_state.jarvis_main_tab = "dashboards"


def _active_voice_state() -> dict:
    if is_listener_running():
        return read_voice_state()
    browser = st.session_state.get("jarvis_browser_voice")
    if isinstance(browser, dict) and browser.get("state"):
        return browser
    return read_voice_state()


def _data_pulse_active(cache_key: str) -> bool:
    if st.session_state.pop("hud_force_pulse", False):
        return True
    prev = st.session_state.get("hud_last_cache_key")
    if prev is None:
        st.session_state.hud_last_cache_key = cache_key
        return False
    if prev != cache_key:
        st.session_state.hud_last_cache_key = cache_key
        return True
    return False


def _append_exchange(prompt: str, answer: str) -> None:
    st.session_state.jarvis_messages.append({"role": "user", "content": prompt})
    st.session_state.jarvis_messages.append({"role": "assistant", "content": answer})


def _current_brief(metrics: dict) -> str:
    if st.session_state.get("morning_brief"):
        return st.session_state.morning_brief
    return build_static_brief(metrics)


def _render_chat_tab(*, context: str, selected_model: str, disabled: bool) -> None:
    st.markdown(
        '<div class="hud-panel-title">Command Interface</div>',
        unsafe_allow_html=True,
    )
    qcols = st.columns(2)
    for idx, prompt in enumerate(QUICK_PROMPTS):
        with qcols[idx % 2]:
            if st.button(prompt, key=f"quick_{idx}", disabled=disabled, use_container_width=True):
                st.session_state["_jarvis_pending_prompt"] = prompt

    for message in st.session_state.jarvis_messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    pending = st.session_state.pop("_jarvis_pending_prompt", None)
    user_input = st.chat_input(
        "Ask JARVIS about reviews, POPPS, advisors, rejections, ROI…",
        disabled=disabled,
    )
    prompt = pending or user_input

    if prompt and not disabled:
        with st.spinner("Processing…"):
            answer, err = ask_jarvis(
                prompt,
                context,
                model=selected_model,
                history=st.session_state.jarvis_messages[-6:],
            )
        if err:
            _append_exchange(prompt, f"⚠️ {err}")
        else:
            _append_exchange(prompt, answer)
        st.rerun()


def _render_voice_tab(
    *,
    context: str,
    selected_model: str,
    disabled: bool,
    whisper_size: str,
    speak_answers: bool,
    voice_name: str,
) -> None:
    voice_ok, voice_msg = voice_stack_status()
    hands_free = is_listener_running()

    st.markdown(
        '<div class="hud-panel-title">Voice Link</div>',
        unsafe_allow_html=True,
    )

    if hands_free:
        vs = read_voice_state()
        state_label = str(vs.get("state") or "idle").replace("_", " ")
        detail = str(vs.get("detail") or "").strip()
        st.success(
            f"**Hands-free listening** — say **\"Hey Jarvis\"**, then your question. "
            f"Status: {state_label}" + (f" ({detail})" if detail else "")
        )
        st.caption(
            "No buttons needed. JARVIS answers out loud and keeps listening for the next "
            "\"Hey Jarvis\"."
        )
    else:
        st.info(
            "Hands-free listener is starting… If the orb stays offline after a minute, "
            "double-click **JARVIS FIX** on your Desktop, then allow **Microphone** for "
            "**Python** in System Settings → Privacy & Security."
        )

    with st.expander("Browser mic (optional fallback — click to record)"):
        st.caption(
            "Only use this if hands-free is unavailable. Speech is transcribed **on this Mac** "
            "(Whisper). Answers can be read aloud with macOS **say**."
        )

        if not voice_ok:
            st.warning(voice_msg)
            st.code(
                "python3 -m pip install -r ../jarvis/requirements.txt\nbrew install ffmpeg",
                language="bash",
            )
        elif not disabled:
            st.success(voice_msg)

        recording = st.audio_input(
            "Tap to record, then click **Transmit**",
            key="jarvis_voice_input",
        )

        if recording is not None:
            st.audio(recording, format="audio/wav")

        ask_voice = st.button(
            "Transmit",
            type="primary",
            disabled=disabled or not voice_ok or recording is None,
            use_container_width=True,
        )

        if ask_voice and recording is not None:
            audio_bytes = recording.getvalue()
            st.session_state["jarvis_browser_voice"] = {
                "state": VOICE_LISTENING,
                "detail": "Transcribing",
            }
            with st.spinner("Transcribing locally…"):
                transcript, tx_err = transcribe_audio(audio_bytes, model_size=whisper_size)
            if tx_err:
                st.session_state.pop("jarvis_browser_voice", None)
                st.error(tx_err)
                return

            st.markdown("**You said:**")
            st.info(transcript)

            st.session_state["jarvis_browser_voice"] = {
                "state": VOICE_THINKING,
                "detail": "Thinking",
            }
            with st.spinner("Processing…"):
                answer, err = ask_jarvis(
                    transcript,
                    context,
                    model=selected_model,
                    history=st.session_state.jarvis_messages[-6:],
                )
            if err:
                st.session_state.pop("jarvis_browser_voice", None)
                st.error(err)
                _append_exchange(transcript, f"⚠️ {err}")
                st.rerun()
                return

            st.markdown("**JARVIS:**")
            st.success(answer)
            _append_exchange(transcript, answer)

            if speak_answers:
                st.session_state["jarvis_browser_voice"] = {
                    "state": VOICE_SPEAKING,
                    "detail": "Speaking answer",
                }
                with st.spinner("Speaking answer…"):
                    audio_out, sp_err = speak_text(answer, voice=voice_name)
                if sp_err:
                    st.warning(sp_err)
                elif audio_out:
                    st.audio(audio_out, format="audio/aiff")
            st.session_state.pop("jarvis_browser_voice", None)
            st.rerun()


def main() -> None:
    _ensure_chat_state()
    _bootstrap_hands_free_voice()
    inject_hud_theme(kiosk_mode=bool(st.session_state.get("hud_kiosk_mode")))

    cache_key = _data_cache_key()
    data_pulse = _data_pulse_active(cache_key)
    with st.spinner("Loading data…"):
        df, data_err = load_review_dataframe()
        popps_text, popps_err = load_popps_snapshot()
        client = get_client()
        if client is None:
            popps_entry, popps_library, popps_reviews, _popps_bundle_err = None, {}, {}, ""
        else:
            popps_entry, popps_library, popps_reviews, _popps_bundle_err = load_popps_bundle()
        recall_text, recall_err = load_recall_pulse_snapshot()
        (
            recall_recalls,
            recall_calls,
            _recall_activity,
            recall_declined,
            recall_metrics,
            recall_declined_metrics,
            recall_bundle_err,
        ) = load_recall_pulse_full_bundle()

    from jarvis.popps_snapshot import resolve_trusted_popps_entry

    try:
        trusted_popps, cleaned_local, _popps_notes = resolve_trusted_popps_entry(
            popps_entry,
            st.session_state.get("popps_local_entry"),
            library=popps_library,
        )
    except TypeError:
        # Stale Streamlit process may still have the pre-library signature.
        trusted_popps, cleaned_local, _popps_notes = resolve_trusted_popps_entry(
            popps_entry,
            st.session_state.get("popps_local_entry"),
        )
    if cleaned_local is not None:
        st.session_state["popps_local_entry"] = cleaned_local
    else:
        st.session_state.pop("popps_local_entry", None)
    if trusted_popps:
        popps_entry = trusted_popps
        popps_text = format_popps_context(
            trusted_popps,
            library=popps_library or {"reports": {}},
            reviews=popps_reviews or {},
        )
        popps_err = ""

    scoped_df, metrics, report_period_label = prepare_month_to_date_review_bundle(df)
    context = build_context(
        scoped_df,
        metrics,
        popps_text=popps_text,
        recall_pulse_text=recall_text,
    )

    ollama_ok, ollama_msg = ping()
    models, models_err = list_models()
    model_options = models or [OLLAMA_MODEL]
    has_reviews = not scoped_df.empty
    has_popps = bool(popps_text)
    has_recall = (
        bool(recall_text)
        or not recall_recalls.empty
        or not recall_declined.empty
    )
    data_ok = has_reviews or has_popps or has_recall
    live_fetch_failed = bool(data_err or recall_bundle_err) and data_ok
    disabled = not data_ok or not ollama_ok

    render_header(
        ollama_ok=ollama_ok,
        data_ok=data_ok,
        review_count=int(metrics.get("review_count", 0)),
    )

    ro_url, _ro_note = resolve_ro_guard_url()
    rp_url, _rp_note = resolve_recallpulse_url()
    foh_url, _foh_note = resolve_fixed_ops_hub_url()
    render_quick_launch_chips(
        ro_guard_url=ro_url,
        recallpulse_url=rp_url,
        fixed_ops_hub_url=foh_url,
        kiosk_mode=bool(st.session_state.get("hud_kiosk_mode")),
    )

    popps_daze = ""
    if popps_entry:
        report = popps_entry.get("report") if isinstance(popps_entry.get("report"), dict) else {}
        daze = report.get("daze") if isinstance(report.get("daze"), dict) else {}
        popps_daze = str(daze.get("dealership_may") or "").strip()

    voice_info = _active_voice_state()
    live_hud = (
        bool(st.session_state.get("hud_kiosk_mode"))
        or is_listener_running()
        or bool(st.session_state.get("jarvis_browser_voice"))
    )

    brief_col, brief_btn_col = st.columns([5, 1])
    with brief_col:

        @st.fragment(run_every=timedelta(seconds=1) if live_hud else None)
        def command_center_orb() -> None:
            voice_info_live = _active_voice_state() if live_hud else voice_info
            cc_kwargs = {
                "metrics": metrics or {},
                "recall_metrics": recall_metrics or {},
                "recall_declined_metrics": recall_declined_metrics or {},
                "popps_daze": popps_daze,
                "brief_text": _current_brief(metrics),
                "ai_brief_active": bool(st.session_state.get("morning_brief")),
                "voice_state": str(voice_info_live.get("state") or VOICE_OFFLINE),
                "voice_detail": str(voice_info_live.get("detail") or ""),
                "data_pulse": data_pulse,
            }
            cc_params = inspect.signature(render_command_center_full).parameters
            render_command_center_full(
                **{k: v for k, v in cc_kwargs.items() if k in cc_params}
            )

        command_center_orb()

    with brief_btn_col:
        st.markdown("<div style='height:2.5rem'></div>", unsafe_allow_html=True)
        gen_brief = st.button(
            "AI Brief",
            type="primary",
            disabled=disabled,
            use_container_width=True,
            help="Generate a fresh morning brief with Ollama",
        )
        reset_brief = st.button(
            "Reset",
            type="secondary",
            use_container_width=True,
            help="Show the data-only brief",
        )

    if gen_brief and not disabled:
        with st.spinner("Generating morning brief…"):
            answer, err = ask_jarvis(
                MORNING_BRIEF_PROMPT,
                context,
                model=model_options[0] if model_options else OLLAMA_MODEL,
                history=[],
            )
        if err:
            st.error(err)
        else:
            st.session_state.morning_brief = answer
        st.rerun()

    if reset_brief:
        st.session_state.morning_brief = ""
        st.rerun()

    if not data_ok:
        st.error(data_err or popps_err or recall_bundle_err or recall_err or "No data loaded.")
        st.info(
            "If Supabase will not connect from this Mac, open **JARVIS Export Data.html** "
            "on your Desktop, download the snapshot, move it to "
            f"`{PROJECT_ROOT}/data/cloud_snapshot.json`, then click **Refresh data**."
        )
    elif live_fetch_failed:
        st.warning("Showing saved local data. Live Supabase fetch failed — use **Sync from cloud** or the Desktop export tool when online.")
    else:
        if data_err and (has_popps or has_recall):
            st.warning(f"RO Guard: {data_err}")
        if popps_err and has_popps:
            st.caption(popps_err)
        if recall_err and has_recall:
            st.caption(recall_err)

    if not ollama_ok:
        st.error(ollama_msg)
        st.markdown(
            "**Setup:** install [Ollama](https://ollama.com), then run `ollama pull llama3.2`"
        )

    with st.sidebar:
        st.markdown("### Display")
        st.toggle(
            "Fullscreen command center",
            key="hud_kiosk_mode",
            help="Hide sidebar and header for a kiosk-style HUD",
        )
        if is_listener_running():
            vs = read_voice_state()
            st.caption(
                f"Voice link · {str(vs.get('state') or 'idle').replace('_', ' ')}"
            )
        st.markdown("---")
        st.markdown("### Open apps")
        if using_production_cloud():
            st.success("Links open the live cloud apps — not local dev copies.")
        else:
            st.warning("A link points at localhost — starts on this Mac when you click it.")
        ro_note = _ro_note
        rp_note = _rp_note
        foh_note = _foh_note
        render_app_launcher_links(
            ro_guard_url=ro_url,
            recallpulse_url=rp_url,
            fixed_ops_hub_url=foh_url,
        )
        st.caption(f"RO Guard · {ro_note}")
        st.caption(f"`{ro_url}`")
        st.caption(f"RecallPulse · {rp_note}")
        st.caption(f"`{rp_url}`")
        st.caption(f"Fixed Ops Hub · {foh_note}")
        st.caption(f"`{foh_url}`")
        with st.expander("Push changes so users see them"):
            st.markdown(
                f"""
**RO Guard** — edit `ro_guard/`, commit, push to GitHub (`holcomb52/-ro-guard` main).
Streamlit Cloud redeploys **{RO_GUARD_CLOUD_URL}** automatically.

**RecallPulse** — edit `~/Projects/recall-pulse/`, commit, push to GitHub.
Vercel redeploys **{RECALLPULSE_CLOUD_URL}** automatically (~1 min).

**Fixed Ops Hub** — edit `~/Projects/fixed-ops-hub/`, commit, push to GitHub.
Streamlit Cloud redeploys **https://fixed-ops-hub.streamlit.app** automatically.
Until then, the button starts the local copy on this Mac (`localhost:8510`).

JARVIS itself is local-only; it reads cloud data via Supabase snapshots.
                """.strip()
            )

        st.markdown("---")
        st.markdown("### Systems")
        if has_reviews:
            st.success(f"Supabase · {len(df):,} reviews")
        elif data_err:
            st.warning(data_err)
        if has_popps:
            period_line = ""
            for line in popps_text.splitlines():
                if line.startswith("Displaying:"):
                    period_line = line.replace("Displaying:", "").strip()
                    break
                if not period_line and line.startswith("Period:"):
                    period_line = line.replace("Period:", "").strip()
            st.success(f"POPPS · {period_line or 'most recent report loaded'}")
        if has_recall:
            recall_bits = []
            recall_count = int((recall_metrics or {}).get("recall_count", 0))
            if recall_count:
                recall_bits.append(
                    f"{recall_count:,} recalls, {int((recall_metrics or {}).get('open_recalls', 0)):,} open"
                )
            declined_count = int((recall_declined_metrics or {}).get("line_count", 0))
            if declined_count:
                recall_bits.append(f"{declined_count:,} declined lines")
            st.success(f"RecallPulse · {', '.join(recall_bits) if recall_bits else 'connected'}")
        elif recall_err:
            st.caption(recall_err)
        if not has_reviews and not has_popps and not has_recall:
            st.error("No data")

        if ollama_ok:
            st.success(ollama_msg)
        else:
            st.error(ollama_msg)

        voice_ok, voice_note = voice_stack_status()
        if voice_ok:
            st.success(voice_note)
        else:
            st.warning("Voice optional")

        selected_model = st.selectbox("Ollama model", options=model_options, index=0)
        if models_err and models:
            st.caption(models_err)

        st.markdown("---")
        st.markdown("### Voice")
        whisper_size = st.selectbox("Whisper size", ["tiny", "base", "small"], index=1)
        speak_answers = st.checkbox("Speak answers aloud", value=True)
        voice_options = list_mac_voices()
        default_voice = default_tts_voice()
        voice_idx = voice_options.index(default_voice) if default_voice in voice_options else 0
        voice_name = st.selectbox("Voice", voice_options, index=voice_idx)

        st.markdown("---")
        st.markdown("### Data")
        running_build = _running_build()
        if running_build and running_build != JARVIS_BUILD:
            st.error(
                f"Stale JARVIS server (running `{running_build}`, latest `{JARVIS_BUILD}`). "
                "Double-click **JARVIS FIX** on your Desktop."
            )
        st.caption(f"Build: `{JARVIS_BUILD}` · snapshot `{cache_key[:24]}`")
        if not is_listener_running():
            st.warning(
                "Hands-free voice is starting… Say **Hey Jarvis** after a few seconds. "
                "If the orb stays offline, run **JARVIS FIX**."
            )
        snap = load_snapshot()
        if snap:
            rc = len(snap.get("recallpulse_recalls") or [])
            dc = len(snap.get("recallpulse_declined") or [])
            st.caption(f"Snapshot: {snapshot_age_label(snap)} · {rc:,} recalls · {dc:,} declined rows")
        elif not SNAPSHOT_PATH.is_file():
            st.caption("No local snapshot yet — use **Sync from cloud**.")
        if st.button("Sync from cloud", use_container_width=True, type="primary"):
            sync_script = PROJECT_ROOT / "scripts" / "sync_cloud_snapshot.py"
            with st.spinner("Pulling data from Supabase…"):
                python_bin = str(PROJECT_ROOT / "bin" / "jarvis-python")
                proc = subprocess.run(
                    [python_bin, str(sync_script)],
                    cwd=str(PROJECT_ROOT),
                    capture_output=True,
                    text=True,
                )
            if proc.returncode == 0:
                st.success("Cloud sync complete.")
                st.session_state["hud_force_pulse"] = True
            elif proc.returncode == 2:
                st.warning(f"Partial sync.\n\n{proc.stdout}\n{proc.stderr}")
            else:
                st.error((proc.stderr or proc.stdout or "Sync failed.").strip())
            st.rerun()
        if st.button("Refresh data", use_container_width=True):
            st.session_state.morning_brief = ""
            st.session_state.pop("popps_local_entry", None)
            st.session_state["hud_force_pulse"] = True
            st.rerun()
        if st.button("Clear local POPPS PDF", use_container_width=True):
            st.session_state.pop("popps_local_entry", None)
            st.rerun()
        if st.button("Clear chat", use_container_width=True):
            st.session_state.jarvis_messages = []
            st.rerun()

        with st.expander("Data snapshot"):
            st.text(context[:4000] + ("…" if len(context) > 4000 else ""))

    st.markdown(
        '<div class="hud-command-brief" style="margin-top:0.5rem">'
        '<div class="hud-panel-title">Hands-free mode</div>'
        '<div class="hud-brief" style="font-size:0.95rem">'
        "Say <strong>\"Hey Jarvis\"</strong> anytime — the mic listener starts with JARVIS "
        "(no buttons). First time only: allow <strong>Microphone</strong> for Python or "
        "<strong>JARVIS Voice</strong> in System Settings → Privacy."
        "</div></div>",
        unsafe_allow_html=True,
    )

    if st.session_state.get("jarvis_main_tab") in _MAIN_TABS:
        st.session_state["jarvis_main_tab_radio"] = _MAIN_TAB_LABELS[
            _MAIN_TABS.index(st.session_state["jarvis_main_tab"])
        ]

    main_choice = st.radio(
        "Main section",
        _MAIN_TAB_LABELS,
        horizontal=True,
        label_visibility="collapsed",
        key="jarvis_main_tab_radio",
    )
    st.session_state.jarvis_main_tab = _MAIN_TABS[_MAIN_TAB_LABELS.index(main_choice)]

    if st.session_state.jarvis_main_tab == "dashboards":
        st.caption(
            f"RO Guard · {report_period_label or 'Month to date'} · "
            f"{len(scoped_df):,} reviews in scope · RecallPulse {len(recall_recalls):,} · "
            f"Declined {len(recall_declined):,} · build `{JARVIS_BUILD}`"
        )
        dash_kwargs = {
            "df": scoped_df,
            "metrics": metrics,
            "popps_entry": popps_entry,
            "popps_reviews": popps_reviews,
            "popps_library": popps_library,
            "recall_recalls": recall_recalls,
            "recall_metrics": recall_metrics,
            "recall_call_logs": recall_calls,
            "recall_declined": recall_declined,
            "recall_declined_metrics": recall_declined_metrics,
            "recall_error": recall_bundle_err,
        }
        if "ro_guard_error" in inspect.signature(render_dashboards_tab).parameters:
            dash_kwargs["ro_guard_error"] = data_err
        render_dashboards_tab(**dash_kwargs)

    elif st.session_state.jarvis_main_tab == "chat":
        _render_chat_tab(context=context, selected_model=selected_model, disabled=disabled)

    else:
        _render_voice_tab(
            context=context,
            selected_model=selected_model,
            disabled=disabled,
            whisper_size=whisper_size,
            speak_answers=speak_answers,
            voice_name=voice_name,
        )

    st.markdown(
        f'<div class="hud-footer">Local only · http://127.0.0.1:{JARVIS_PORT} · Not deployed to dealerships</div>',
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
