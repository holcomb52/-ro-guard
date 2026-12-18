"""HUD-style theme for JARVIS Streamlit UI."""

from __future__ import annotations

from datetime import datetime
from html import escape

import streamlit as st

from jarvis.open_url import open_external_url


def inject_hud_theme(*, kiosk_mode: bool = False) -> None:
    # Global HUD styles must use st.markdown — st.html renders in an iframe (CSS shows as text
    # and does not style the app). Never put HTML nodes before the <style> tag in one call.
    extra = _KIOSK_CSS if kiosk_mode else ""
    st.markdown(f"<style>{_HUD_CSS}{extra}</style>", unsafe_allow_html=True)


_HUD_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Orbitron:wght@400;600;700&family=Rajdhani:wght@400;500;600;700&display=swap');

  :root {
    --hud-bg: #050810;
    --hud-panel: rgba(8, 20, 40, 0.72);
    --hud-border: rgba(0, 212, 255, 0.35);
    --hud-glow: rgba(0, 212, 255, 0.55);
    --hud-cyan: #00d4ff;
    --hud-cyan-dim: #6ee7ff;
    --hud-text: #d8ecff;
    --hud-muted: #7a9bb8;
    --hud-accent: #38bdf8;
    --hud-warn: #fbbf24;
    --hud-danger: #f87171;
    --hud-ok: #34d399;
  }

  .stApp {
    background:
      radial-gradient(ellipse 80% 50% at 50% -10%, rgba(0, 120, 200, 0.18), transparent 55%),
      radial-gradient(circle at 85% 15%, rgba(0, 212, 255, 0.08), transparent 35%),
      linear-gradient(180deg, #050810 0%, #070d18 45%, #050810 100%);
    color: var(--hud-text);
    font-family: "Rajdhani", sans-serif;
  }

  header[data-testid="stHeader"] {
    background: transparent !important;
    border-bottom: 1px solid rgba(0, 212, 255, 0.12);
  }

  [data-testid="stSidebar"] {
    background: linear-gradient(180deg, rgba(4, 12, 24, 0.98), rgba(6, 16, 32, 0.96)) !important;
    border-right: 1px solid var(--hud-border) !important;
  }

  [data-testid="stSidebar"] * {
    color: var(--hud-text) !important;
  }

  .block-container {
    padding-top: 1.2rem;
    max-width: 1200px;
  }

  h1, h2, h3, h4, h5, h6,
  [data-testid="stMarkdownContainer"] h1,
  [data-testid="stMarkdownContainer"] h2,
  [data-testid="stMarkdownContainer"] h3 {
    font-family: "Orbitron", sans-serif !important;
    letter-spacing: 0.08em;
    color: var(--hud-cyan) !important;
    text-shadow: 0 0 18px rgba(0, 212, 255, 0.35);
  }

  p, li, span, label, .stCaption {
    color: var(--hud-text) !important;
  }

  .hud-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 0.35rem;
    padding-bottom: 0.75rem;
    border-bottom: 1px solid rgba(0, 212, 255, 0.2);
  }

  .hud-title {
    font-family: "Orbitron", sans-serif;
    font-size: 2rem;
    font-weight: 700;
    letter-spacing: 0.22em;
    color: var(--hud-cyan);
    text-shadow: 0 0 24px rgba(0, 212, 255, 0.45);
    margin: 0;
  }

  .hud-subtitle {
    font-family: "Rajdhani", sans-serif;
    font-size: 0.95rem;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: var(--hud-muted);
    margin: 0.15rem 0 0;
  }

  .hud-status-row {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
    justify-content: flex-end;
  }

  .hud-pill {
    font-family: "Orbitron", sans-serif;
    font-size: 0.62rem;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    padding: 0.35rem 0.65rem;
    border-radius: 999px;
    border: 1px solid var(--hud-border);
    background: rgba(0, 212, 255, 0.08);
    color: var(--hud-cyan-dim);
    box-shadow: 0 0 12px rgba(0, 212, 255, 0.12);
  }

  .hud-pill.ok { border-color: rgba(52, 211, 153, 0.45); color: var(--hud-ok); }
  .hud-pill.warn { border-color: rgba(251, 191, 36, 0.45); color: var(--hud-warn); }
  .hud-pill.bad { border-color: rgba(248, 113, 113, 0.45); color: var(--hud-danger); }

  .hud-grid {
    display: grid;
    grid-template-columns: repeat(7, minmax(0, 1fr));
    gap: 0.75rem;
    margin: 1rem 0 1.25rem;
  }

  @media (max-width: 1200px) {
    .hud-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); }
  }

  @media (max-width: 1100px) {
    .hud-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  }

  @media (max-width: 700px) {
    .hud-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }

  .hud-metric {
    position: relative;
    padding: 0.85rem 0.9rem 0.75rem;
    border-radius: 12px;
    border: 1px solid var(--hud-border);
    background:
      linear-gradient(135deg, rgba(0, 212, 255, 0.07), rgba(0, 80, 140, 0.04)),
      var(--hud-panel);
    box-shadow:
      inset 0 1px 0 rgba(255, 255, 255, 0.04),
      0 0 24px rgba(0, 212, 255, 0.08);
    overflow: hidden;
  }

  .hud-metric::before {
    content: "";
    position: absolute;
    top: 0; left: 0; right: 0;
    height: 2px;
    background: linear-gradient(90deg, transparent, var(--hud-cyan), transparent);
    opacity: 0.75;
  }

  .hud-app-links {
    display: flex;
    flex-direction: column;
    gap: 0.55rem;
    margin: 0.35rem 0 0.85rem;
  }

  a.hud-app-link {
    display: block;
    padding: 0.65rem 0.75rem;
    border-radius: 10px;
    border: 1px solid var(--hud-border);
    background: linear-gradient(135deg, rgba(0, 212, 255, 0.08), rgba(0, 80, 140, 0.05));
    text-decoration: none !important;
    transition: border-color 0.15s ease, box-shadow 0.15s ease;
  }

  a.hud-app-link:hover {
    border-color: var(--hud-cyan);
    box-shadow: 0 0 16px rgba(0, 212, 255, 0.18);
  }

  .hud-app-link-label {
    display: block;
    font-family: "Orbitron", sans-serif;
    font-size: 0.72rem;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: var(--hud-cyan) !important;
  }

  .hud-app-link-hint {
    display: block;
    margin-top: 0.2rem;
    font-size: 0.82rem;
    color: var(--hud-muted) !important;
  }

  .hud-metric-label {
    font-family: "Orbitron", sans-serif;
    font-size: 0.58rem;
    letter-spacing: 0.16em;
    text-transform: uppercase;
    color: var(--hud-muted);
    margin-bottom: 0.35rem;
  }

  .hud-metric-value {
    font-family: "Orbitron", sans-serif;
    font-size: 1.35rem;
    font-weight: 700;
    color: var(--hud-cyan);
    text-shadow: 0 0 16px rgba(0, 212, 255, 0.35);
    line-height: 1.1;
  }

  .hud-metric-sub {
    font-size: 0.82rem;
    color: var(--hud-muted);
    margin-top: 0.25rem;
  }

  .hud-panel {
    border: 1px solid var(--hud-border);
    border-radius: 14px;
    background:
      linear-gradient(180deg, rgba(0, 212, 255, 0.05), rgba(0, 40, 80, 0.03)),
      rgba(6, 14, 28, 0.82);
    box-shadow: 0 0 30px rgba(0, 212, 255, 0.06);
    padding: 1rem 1.1rem;
    margin-bottom: 1rem;
  }

  .hud-panel-title {
    font-family: "Orbitron", sans-serif;
    font-size: 0.72rem;
    letter-spacing: 0.18em;
    text-transform: uppercase;
    color: var(--hud-cyan-dim);
    margin: 0 0 0.65rem;
  }

  .hud-brief {
    font-size: 1.05rem;
    line-height: 1.55;
    color: var(--hud-text);
    white-space: pre-wrap;
  }

  .hud-orb-wrap {
    display: flex;
    align-items: center;
    gap: 1rem;
    margin-bottom: 0.5rem;
  }

  .hud-orb {
    width: 72px;
    height: 72px;
    border-radius: 50%;
    flex-shrink: 0;
    background:
      radial-gradient(circle at 35% 30%, rgba(180, 240, 255, 0.95), rgba(0, 180, 255, 0.35) 45%, rgba(0, 40, 90, 0.9) 100%);
    border: 1px solid rgba(0, 212, 255, 0.55);
    box-shadow:
      0 0 28px rgba(0, 212, 255, 0.45),
      inset 0 0 18px rgba(255, 255, 255, 0.18);
    animation: hud-pulse 3.5s ease-in-out infinite;
  }

  @keyframes hud-pulse {
    0%, 100% { box-shadow: 0 0 28px rgba(0, 212, 255, 0.35), inset 0 0 18px rgba(255, 255, 255, 0.15); }
    50% { box-shadow: 0 0 42px rgba(0, 212, 255, 0.55), inset 0 0 24px rgba(255, 255, 255, 0.22); }
  }

  .stTabs [data-baseweb="tab-list"] {
    gap: 0.5rem;
    background: transparent;
    border-bottom: 1px solid rgba(0, 212, 255, 0.15);
  }

  .stTabs [data-baseweb="tab"] {
    font-family: "Orbitron", sans-serif !important;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    font-size: 0.72rem !important;
    color: var(--hud-muted) !important;
    background: transparent !important;
    border: 1px solid transparent !important;
    border-radius: 8px 8px 0 0 !important;
  }

  .stTabs [aria-selected="true"] {
    color: var(--hud-cyan) !important;
    border-color: var(--hud-border) !important;
    background: rgba(0, 212, 255, 0.08) !important;
    box-shadow: 0 0 16px rgba(0, 212, 255, 0.12);
  }

  .stButton > button,
  .stButton > button[kind="primary"],
  .stButton > button[kind="secondary"],
  button[data-testid="stBaseButton-primary"],
  button[data-testid="stBaseButton-secondary"],
  button[data-testid="stBaseButton-primaryFormSubmit"],
  button[data-testid="stBaseButton-secondaryFormSubmit"],
  [data-testid="stFormSubmitButton"] button,
  [data-testid="stFormSubmitButton"] > button {
    font-family: "Orbitron", sans-serif !important;
    letter-spacing: 0.08em !important;
    text-transform: uppercase !important;
    font-size: 0.72rem !important;
    font-weight: 600 !important;
    background: linear-gradient(180deg, rgba(0, 80, 120, 0.55), rgba(0, 40, 70, 0.75)) !important;
    background-color: rgba(0, 40, 70, 0.75) !important;
    color: #00d4ff !important;
    border: 1px solid rgba(0, 212, 255, 0.55) !important;
    border-radius: 8px !important;
    box-shadow: 0 0 14px rgba(0, 212, 255, 0.15) !important;
  }

  .stButton > button *,
  button[data-testid="stBaseButton-primary"] *,
  button[data-testid="stBaseButton-secondary"] *,
  button[data-testid="stBaseButton-primaryFormSubmit"] *,
  button[data-testid="stBaseButton-secondaryFormSubmit"] * {
    color: #00d4ff !important;
  }

  .stButton > button:hover,
  .stButton > button:focus,
  .stButton > button:active,
  button[data-testid="stBaseButton-primary"]:hover,
  button[data-testid="stBaseButton-secondary"]:hover,
  button[data-testid="stBaseButton-primary"]:focus,
  button[data-testid="stBaseButton-secondary"]:focus {
    background: linear-gradient(180deg, rgba(0, 120, 180, 0.65), rgba(0, 70, 110, 0.85)) !important;
    background-color: rgba(0, 70, 110, 0.85) !important;
    color: #e8f8ff !important;
    border-color: #00d4ff !important;
    box-shadow: 0 0 22px rgba(0, 212, 255, 0.3) !important;
  }

  .stButton > button:hover *,
  button[data-testid="stBaseButton-secondary"]:hover * {
    color: #e8f8ff !important;
  }

  /* Primary actions — slightly brighter */
  .stButton > button[kind="primary"],
  button[data-testid="stBaseButton-primary"],
  button[data-testid="stBaseButton-primaryFormSubmit"] {
    background: linear-gradient(180deg, rgba(0, 160, 220, 0.45), rgba(0, 100, 160, 0.65)) !important;
    background-color: rgba(0, 100, 160, 0.65) !important;
    color: #ffffff !important;
    border-color: rgba(0, 212, 255, 0.75) !important;
  }

  .stButton > button[kind="primary"] *,
  button[data-testid="stBaseButton-primary"] * {
    color: #ffffff !important;
  }

  [data-testid="stChatMessage"] {
    background: rgba(8, 20, 40, 0.55) !important;
    border: 1px solid rgba(0, 212, 255, 0.12) !important;
    border-radius: 10px !important;
  }

  [data-testid="stChatInput"] textarea {
    background: rgba(6, 16, 32, 0.9) !important;
    color: var(--hud-text) !important;
    border: 1px solid var(--hud-border) !important;
    border-radius: 10px !important;
  }

  .stAlert, [data-testid="stNotification"] {
    background: rgba(8, 20, 40, 0.85) !important;
    border: 1px solid rgba(0, 212, 255, 0.2) !important;
    color: var(--hud-text) !important;
  }

  #MainMenu, footer, [data-testid="stToolbar"] {
    visibility: hidden;
  }

  .hud-footer {
    margin-top: 1rem;
    font-size: 0.78rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--hud-muted);
    text-align: center;
  }

  [data-testid="stTabs"] [data-baseweb="tab-list"] {
    gap: 0.5rem;
  }

  div[data-testid="stMetric"] {
    background: rgba(8, 20, 40, 0.65);
    border: 1px solid rgba(0, 212, 255, 0.18);
    border-radius: 8px;
    padding: 0.35rem 0.5rem;
  }

  div[data-testid="stMetric"] label {
    color: var(--hud-muted) !important;
  }

  div[data-testid="stMetric"] [data-testid="stMetricValue"] {
    color: var(--hud-cyan) !important;
    font-family: "Orbitron", sans-serif !important;
  }

  .hud-command-wrap {
    position: relative;
    margin: 0.5rem 0 1rem;
    padding: 1.25rem 1rem 1rem;
    border-radius: 16px;
    border: 1px solid var(--hud-border);
    background:
      radial-gradient(ellipse 70% 55% at 50% 42%, rgba(0, 120, 200, 0.14), transparent 70%),
      linear-gradient(180deg, rgba(0, 212, 255, 0.04), rgba(0, 40, 80, 0.02)),
      rgba(4, 10, 22, 0.88);
    box-shadow: 0 0 40px rgba(0, 212, 255, 0.08);
    overflow: hidden;
  }

  .hud-command-wrap::before {
    content: "";
    position: absolute;
    inset: 0;
    background-image:
      linear-gradient(rgba(0, 212, 255, 0.045) 1px, transparent 1px),
      linear-gradient(90deg, rgba(0, 212, 255, 0.045) 1px, transparent 1px);
    background-size: 28px 28px;
    mask-image: radial-gradient(ellipse 85% 75% at 50% 38%, black 20%, transparent 72%);
    pointer-events: none;
    z-index: 0;
  }

  .hud-command-wrap > * {
    position: relative;
    z-index: 1;
  }

  .hud-status-strip {
    text-align: center;
    font-family: "Orbitron", sans-serif;
    font-size: 0.58rem;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: var(--hud-muted);
    margin: -0.15rem 0 0.65rem;
  }

  .hud-command-scene {
    position: relative;
    min-height: 360px;
    margin: 0 auto;
    max-width: 920px;
  }

  .hud-network {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    z-index: 1;
    pointer-events: none;
  }

  .hud-net-line {
    stroke: rgba(0, 212, 255, 0.28);
    stroke-width: 1;
    stroke-dasharray: 5 7;
    animation: hud-net-dash 14s linear infinite;
  }

  .hud-net-node {
    fill: rgba(0, 212, 255, 0.75);
    filter: drop-shadow(0 0 4px rgba(0, 212, 255, 0.8));
  }

  .hud-command-core {
    position: absolute;
    top: 50%;
    left: 50%;
    width: 200px;
    height: 200px;
    transform: translate(-50%, -50%);
    z-index: 2;
  }

  .hud-orb-ring {
    position: absolute;
    inset: -28px;
    border-radius: 50%;
    border: 1px dashed rgba(0, 212, 255, 0.35);
    animation: hud-orbit 22s linear infinite;
  }

  .hud-orb-ring-2 {
    inset: -52px;
    border-style: solid;
    border-color: rgba(0, 212, 255, 0.12);
    animation: hud-orbit-rev 34s linear infinite;
  }

  .hud-orb-core {
    position: relative;
    width: 100%;
    height: 100%;
    border-radius: 50%;
    background:
      radial-gradient(circle at 38% 32%, rgba(210, 245, 255, 0.98), rgba(0, 190, 255, 0.42) 42%, rgba(0, 50, 110, 0.92) 100%);
    border: 1px solid rgba(0, 212, 255, 0.65);
    box-shadow:
      0 0 60px rgba(0, 212, 255, 0.55),
      0 0 120px rgba(0, 120, 200, 0.25),
      inset 0 0 36px rgba(255, 255, 255, 0.2);
    animation: hud-core-pulse 4s ease-in-out infinite;
  }

  .hud-orb-core-active {
    animation: hud-core-pulse-active 2.2s ease-in-out infinite;
    border-color: rgba(120, 240, 255, 0.9);
  }

  .hud-orb-core::before {
    content: "";
    position: absolute;
    inset: 18%;
    border-radius: 50%;
    border: 1px solid rgba(180, 240, 255, 0.35);
    box-shadow: inset 0 0 24px rgba(0, 212, 255, 0.25);
  }

  .hud-orb-core::after {
    content: "JARVIS";
    position: absolute;
    inset: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    font-family: "Orbitron", sans-serif;
    font-size: 0.72rem;
    letter-spacing: 0.28em;
    color: rgba(220, 248, 255, 0.92);
    text-shadow: 0 0 18px rgba(0, 212, 255, 0.8);
  }

  .hud-constellation {
    position: absolute;
    inset: -70px;
    border-radius: 50%;
    background:
      radial-gradient(circle at 22% 30%, rgba(0, 212, 255, 0.9) 0 2px, transparent 3px),
      radial-gradient(circle at 78% 24%, rgba(0, 212, 255, 0.75) 0 1.5px, transparent 2.5px),
      radial-gradient(circle at 68% 78%, rgba(0, 212, 255, 0.8) 0 2px, transparent 3px),
      radial-gradient(circle at 18% 72%, rgba(0, 212, 255, 0.65) 0 1.5px, transparent 2.5px),
      radial-gradient(circle at 50% 8%, rgba(0, 212, 255, 0.55) 0 1px, transparent 2px),
      radial-gradient(circle at 92% 52%, rgba(0, 212, 255, 0.6) 0 1.5px, transparent 2.5px);
    opacity: 0.75;
    animation: hud-orbit 40s linear infinite;
    pointer-events: none;
  }

  .hud-float-card {
    position: absolute;
    width: 148px;
    padding: 0.7rem 0.75rem 0.65rem;
    border-radius: 12px;
    border: 1px solid rgba(0, 212, 255, 0.38);
    background: linear-gradient(145deg, rgba(8, 22, 42, 0.92), rgba(4, 12, 26, 0.78));
    backdrop-filter: blur(8px);
    box-shadow:
      0 0 24px rgba(0, 212, 255, 0.12),
      inset 0 1px 0 rgba(255, 255, 255, 0.06);
    animation: hud-float 5s ease-in-out infinite;
    z-index: 3;
  }

  .hud-float-card::before,
  .hud-float-card::after {
    content: "";
    position: absolute;
    width: 10px;
    height: 10px;
    pointer-events: none;
  }

  .hud-float-card::before {
    top: 5px;
    left: 5px;
    border-top: 2px solid rgba(0, 212, 255, 0.55);
    border-left: 2px solid rgba(0, 212, 255, 0.55);
  }

  .hud-float-card::after {
    right: 5px;
    bottom: 5px;
    border-right: 2px solid rgba(0, 212, 255, 0.35);
    border-bottom: 2px solid rgba(0, 212, 255, 0.35);
  }

  .hud-float-card-accent {
    border-color: rgba(52, 211, 153, 0.45);
    box-shadow: 0 0 28px rgba(52, 211, 153, 0.14);
  }

  .hud-float-card .hud-metric-label { margin-bottom: 0.25rem; }
  .hud-float-card .hud-metric-value { font-size: 1.15rem; }
  .hud-float-card .hud-metric-sub { font-size: 0.75rem; margin-top: 0.15rem; }

  .hud-float-tl { top: 4%; left: 2%; animation-delay: 0s; }
  .hud-float-tr { top: 4%; right: 2%; animation-delay: 0.6s; }
  .hud-float-tc {
    top: 0;
    left: 50%;
    transform: translateX(-50%);
    animation: hud-float-center 5s ease-in-out infinite;
    animation-delay: 0.45s;
  }
  .hud-float-l  { top: 42%; left: 0; animation-delay: 1.2s; }
  .hud-float-r  { top: 42%; right: 0; animation-delay: 0.3s; }
  .hud-float-bl { bottom: 4%; left: 6%; animation-delay: 0.9s; }
  .hud-float-br { bottom: 4%; right: 6%; animation-delay: 1.5s; }

  .hud-command-brief {
    margin-top: 0.75rem;
    padding: 0.95rem 1rem;
    border-radius: 12px;
    border: 1px solid rgba(0, 212, 255, 0.22);
    background: rgba(4, 12, 24, 0.72);
  }

  .hud-command-brief-ai {
    border-color: rgba(0, 212, 255, 0.42);
    box-shadow: 0 0 24px rgba(0, 212, 255, 0.1);
  }

  .hud-brief-badge {
    display: inline-block;
    margin-bottom: 0.45rem;
    padding: 0.2rem 0.5rem;
    border-radius: 999px;
    border: 1px solid rgba(0, 212, 255, 0.35);
    font-family: "Orbitron", sans-serif;
    font-size: 0.55rem;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: var(--hud-cyan-dim);
  }

  @keyframes hud-orbit {
    from { transform: rotate(0deg); }
    to { transform: rotate(360deg); }
  }

  @keyframes hud-orbit-rev {
    from { transform: rotate(360deg); }
    to { transform: rotate(0deg); }
  }

  @keyframes hud-core-pulse {
    0%, 100% {
      box-shadow:
        0 0 50px rgba(0, 212, 255, 0.45),
        0 0 100px rgba(0, 120, 200, 0.2),
        inset 0 0 30px rgba(255, 255, 255, 0.18);
    }
    50% {
      box-shadow:
        0 0 72px rgba(0, 212, 255, 0.65),
        0 0 140px rgba(0, 120, 200, 0.32),
        inset 0 0 40px rgba(255, 255, 255, 0.26);
    }
  }

  @keyframes hud-core-pulse-active {
    0%, 100% {
      box-shadow:
        0 0 62px rgba(0, 212, 255, 0.58),
        0 0 130px rgba(0, 180, 255, 0.35),
        inset 0 0 36px rgba(255, 255, 255, 0.24);
    }
    50% {
      box-shadow:
        0 0 92px rgba(0, 240, 255, 0.78),
        0 0 180px rgba(0, 160, 255, 0.42),
        inset 0 0 48px rgba(255, 255, 255, 0.32);
    }
  }

  @keyframes hud-net-dash {
    to { stroke-dashoffset: -120; }
  }

  @keyframes hud-float {
    0%, 100% { transform: translateY(0); }
    50% { transform: translateY(-5px); }
  }

  @keyframes hud-float-center {
    0%, 100% { transform: translateX(-50%) translateY(0); }
    50% { transform: translateX(-50%) translateY(-5px); }
  }

  @media (max-width: 820px) {
    .hud-command-scene { min-height: 520px; }
    .hud-float-card {
      width: 132px;
      position: absolute;
    }
    .hud-float-tc { animation-name: hud-float-center; }
    .hud-float-tl { top: 0; left: 50%; transform: translateX(-110%); }
    .hud-float-tr { top: 0; right: 50%; transform: translateX(110%); }
    .hud-float-l  { top: 28%; left: 0; }
    .hud-float-r  { top: 28%; right: 0; }
    .hud-float-bl { bottom: 8%; left: 4%; }
    .hud-float-br { bottom: 8%; right: 4%; }
    .hud-command-core { width: 160px; height: 160px; }
  }

  .hud-orb-core-voice-idle {
    animation: hud-core-pulse 5.5s ease-in-out infinite;
    border-color: rgba(0, 212, 255, 0.5);
  }

  .hud-orb-core-listening {
    animation: hud-core-listen 1.1s ease-in-out infinite;
    border-color: rgba(120, 240, 255, 0.95);
  }

  .hud-orb-core-thinking {
    animation: hud-core-think 0.85s ease-in-out infinite;
    border-color: rgba(251, 191, 36, 0.85);
  }

  .hud-orb-core-speaking {
    animation: hud-core-speak 1.4s ease-in-out infinite;
    border-color: rgba(52, 211, 153, 0.85);
  }

  .hud-voice-pill {
    display: inline-block;
    margin-left: 0.35rem;
    padding: 0.12rem 0.45rem;
    border-radius: 999px;
    border: 1px solid rgba(0, 212, 255, 0.35);
    color: var(--hud-cyan-dim);
    font-size: 0.52rem;
    letter-spacing: 0.12em;
  }

  .hud-voice-pill.listen { border-color: rgba(120, 240, 255, 0.55); color: #b8f4ff; }
  .hud-voice-pill.think { border-color: rgba(251, 191, 36, 0.55); color: #fde68a; }
  .hud-voice-pill.speak { border-color: rgba(52, 211, 153, 0.55); color: #6ee7b7; }

  .hud-command-wrap-pulse .hud-float-card {
    animation: hud-card-in 0.65s ease-out backwards, hud-float 5s ease-in-out 0.65s infinite;
  }

  .hud-command-wrap-pulse .hud-float-tl { animation-delay: 0.05s, 0.7s; }
  .hud-command-wrap-pulse .hud-float-tr { animation-delay: 0.12s, 0.77s; }
  .hud-command-wrap-pulse .hud-float-tc { animation-delay: 0.08s, 0.73s; }
  .hud-command-wrap-pulse .hud-float-l  { animation-delay: 0.18s, 0.83s; }
  .hud-command-wrap-pulse .hud-float-r  { animation-delay: 0.22s, 0.87s; }
  .hud-command-wrap-pulse .hud-float-bl { animation-delay: 0.28s, 0.93s; }
  .hud-command-wrap-pulse .hud-float-br { animation-delay: 0.32s, 0.97s; }

  .hud-command-wrap-pulse .hud-command-core {
    animation: hud-orb-in 0.8s ease-out;
  }

  @keyframes hud-core-listen {
    0%, 100% { box-shadow: 0 0 55px rgba(0, 240, 255, 0.5), inset 0 0 28px rgba(255,255,255,0.2); transform: scale(1); }
    50% { box-shadow: 0 0 95px rgba(0, 240, 255, 0.82), inset 0 0 40px rgba(255,255,255,0.3); transform: scale(1.04); }
  }

  @keyframes hud-core-think {
    0%, 100% { box-shadow: 0 0 50px rgba(251, 191, 36, 0.35), inset 0 0 24px rgba(255,255,255,0.18); }
    50% { box-shadow: 0 0 80px rgba(251, 191, 36, 0.55), inset 0 0 36px rgba(255,255,255,0.26); }
  }

  @keyframes hud-core-speak {
    0%, 100% { box-shadow: 0 0 55px rgba(52, 211, 153, 0.45), inset 0 0 28px rgba(255,255,255,0.2); }
    50% { box-shadow: 0 0 88px rgba(52, 211, 153, 0.65), inset 0 0 38px rgba(255,255,255,0.28); }
  }

  @keyframes hud-card-in {
    from { opacity: 0; transform: translateY(14px) scale(0.94); }
    to { opacity: 1; transform: translateY(0) scale(1); }
  }

  @keyframes hud-orb-in {
    from { opacity: 0; transform: translate(-50%, -50%) scale(0.82); }
    to { opacity: 1; transform: translate(-50%, -50%) scale(1); }
  }

  .hud-kpi-nav-hint {
    text-align: center;
    font-size: 0.58rem;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: var(--hud-muted);
    margin: 0.55rem 0 0.35rem;
  }

  div[data-testid="stVerticalBlock"]:has(.hud-kpi-nav-marker) + div [data-testid="stHorizontalBlock"] .stButton > button {
    min-height: 3.35rem;
    line-height: 1.15;
    white-space: pre-line;
    font-family: "Orbitron", sans-serif !important;
    font-size: 0.62rem !important;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    background: linear-gradient(145deg, rgba(8, 22, 42, 0.92), rgba(4, 12, 26, 0.78)) !important;
    border: 1px solid rgba(0, 212, 255, 0.38) !important;
    box-shadow: 0 0 18px rgba(0, 212, 255, 0.1) !important;
  }

  div[data-testid="stVerticalBlock"]:has(.hud-kpi-nav-marker) + div [data-testid="stHorizontalBlock"] .stButton > button:hover {
    border-color: rgba(0, 212, 255, 0.75) !important;
    box-shadow: 0 0 24px rgba(0, 212, 255, 0.22) !important;
    color: #e8f8ff !important;
  }
"""

_KIOSK_CSS = """
  [data-testid="stSidebar"] {
    display: none !important;
  }

  [data-testid="stSidebarCollapsedControl"] {
    display: none !important;
  }

  header[data-testid="stHeader"] {
    opacity: 0 !important;
    height: 0 !important;
    min-height: 0 !important;
    overflow: hidden !important;
    pointer-events: none !important;
  }

  .block-container {
    max-width: 100% !important;
    padding-top: 0.35rem !important;
    padding-left: 1.5rem !important;
    padding-right: 1.5rem !important;
  }

  .hud-command-scene {
    min-height: 400px;
    max-width: 1100px;
  }

  .hud-footer {
    opacity: 0.35;
  }
"""


def _fmt_int(value: object) -> str:
    try:
        return f"{int(value):,}"
    except (TypeError, ValueError):
        return "—"


def _fmt_pct(value: object) -> str:
    try:
        return f"{float(value):.1f}%"
    except (TypeError, ValueError):
        return "—"


def _fmt_money(value: object) -> str:
    try:
        return f"${float(value):,.0f}"
    except (TypeError, ValueError):
        return "—"


def _fmt_days(value: object) -> str:
    try:
        return f"{float(value):.1f}"
    except (TypeError, ValueError):
        return "—"


def render_quick_launch_chips(
    *,
    ro_guard_url: str,
    recallpulse_url: str,
    fixed_ops_hub_url: str = "",
    kiosk_mode: bool = False,
) -> None:
    """One-click cloud app launchers above the command center."""
    from jarvis.app_links import launch_fixed_ops_hub

    ro = (ro_guard_url or "").strip()
    rp = (recallpulse_url or "").strip()
    foh = (fixed_ops_hub_url or "").strip()
    col_count = 1
    if ro:
        col_count += 1
    if rp:
        col_count += 1
    if foh:
        col_count += 1
    if kiosk_mode:
        col_count += 1
    col_count = max(col_count, 1)
    cols = st.columns(col_count)
    idx = 0
    if ro:
        with cols[idx]:
            if st.button(
                "↗ RO Guard",
                key="hud_chip_ro_guard",
                use_container_width=True,
                help=f"Open {ro}",
            ):
                open_external_url(ro)
        idx += 1
    if rp:
        with cols[idx]:
            if st.button(
                "↗ RecallPulse",
                key="hud_chip_recallpulse",
                use_container_width=True,
                help=f"Open {rp}",
            ):
                open_external_url(rp)
        idx += 1
    if foh:
        with cols[idx]:
            if st.button(
                "↗ Fixed Ops",
                key="hud_chip_fixed_ops",
                use_container_width=True,
                help=f"Open {foh}",
            ):
                launch_fixed_ops_hub(foh)
        idx += 1
    with cols[idx]:
        if st.button(
            "↻ Refresh HUD",
            key="hud_chip_refresh",
            use_container_width=True,
            help="Reload metrics and replay the entry animation",
        ):
            st.session_state["hud_force_pulse"] = True
            st.rerun()
        idx += 1
    if kiosk_mode and idx < len(cols):
        with cols[idx]:
            if st.button(
                "⤢ Exit fullscreen",
                key="hud_chip_exit_kiosk",
                use_container_width=True,
                help="Show sidebar and settings again",
            ):
                st.session_state.hud_kiosk_mode = False
                st.rerun()


def render_app_launcher_links(
    *,
    ro_guard_url: str,
    recallpulse_url: str,
    fixed_ops_hub_url: str = "",
) -> None:
    """Sidebar buttons — macOS `open` so links are not trapped in Streamlit's webview."""
    from jarvis.app_links import launch_fixed_ops_hub

    ro = (ro_guard_url or "").strip()
    rp = (recallpulse_url or "").strip()
    foh = (fixed_ops_hub_url or "").strip()
    if ro:
        if st.button(
            "RO Guard — warranty · POPPS",
            key="jarvis_open_ro_guard",
            use_container_width=True,
            help=f"Opens in your default browser: {ro}",
        ):
            open_external_url(ro)
    if rp:
        if st.button(
            "RecallPulse — recalls · declined",
            key="jarvis_open_recallpulse",
            use_container_width=True,
            help=f"Opens in your default browser: {rp}",
        ):
            open_external_url(rp)
    if foh:
        if st.button(
            "Fixed Ops Hub — payroll · flag sheets",
            key="jarvis_open_fixed_ops",
            use_container_width=True,
            help=f"Opens in your default browser: {foh}",
        ):
            launch_fixed_ops_hub(foh)


def render_header(*, ollama_ok: bool, data_ok: bool, review_count: int) -> None:
    ollama_cls = "ok" if ollama_ok else "bad"
    data_cls = "ok" if data_ok else "bad"
    st.markdown(
        f"""
<div class="hud-header">
  <div>
    <div class="hud-title">JARVIS</div>
    <div class="hud-subtitle">RO Guard · Morning Command Center</div>
  </div>
  <div class="hud-status-row">
    <span class="hud-pill {data_cls}">Supabase · {_fmt_int(review_count)} reviews</span>
    <span class="hud-pill {ollama_cls}">Ollama {'online' if ollama_ok else 'offline'}</span>
    <span class="hud-pill">Local only</span>
  </div>
</div>
        """,
        unsafe_allow_html=True,
    )


def render_metric_grid(metrics: dict) -> None:
    cards = [
        ("Reviews", _fmt_int(metrics.get("review_count", 0)), "in scope"),
        ("Protected", _fmt_money(metrics.get("protected_value", 0)), "hard-stop value"),
        ("First-pass", _fmt_pct(metrics.get("first_pass_pct_resolved", 0)), "of resolved"),
        ("Pending OEM", _fmt_int(metrics.get("pending_outcome_count", 0)), "awaiting outcome"),
        ("Hard stops", _fmt_int(metrics.get("hard_stop_count", 0)), "job-level total"),
        ("Avg score", f"{float(metrics.get('avg_score', 0)):.0f}", "audit average"),
        ("Days to submit", _fmt_days(metrics.get("avg_days_to_submit", 0)), "average days"),
    ]
    cells = "\n".join(
        f"""
<div class="hud-metric">
  <div class="hud-metric-label">{label}</div>
  <div class="hud-metric-value">{value}</div>
  <div class="hud-metric-sub">{sub}</div>
</div>
        """
        for label, value, sub in cards
    )
    st.markdown(f'<div class="hud-grid">{cells}</div>', unsafe_allow_html=True)


def build_static_brief(metrics: dict) -> str:
    from jarvis.morning_brief import build_static_brief as _build

    return _build(metrics)


def render_brief_panel(*, brief_text: str) -> None:
    st.markdown(
        f"""
<div class="hud-panel">
  <div class="hud-orb-wrap">
    <div class="hud-orb"></div>
    <div style="flex:1">
      <div class="hud-panel-title">Morning Brief</div>
      <div class="hud-brief">{escape(brief_text)}</div>
    </div>
  </div>
</div>
        """,
        unsafe_allow_html=True,
    )


def _float_card(pos: str, label: str, value: str, sub: str, *, accent: bool = False) -> str:
    # Single-line markup — indented HTML inside st.markdown becomes visible code blocks.
    accent_cls = " hud-float-card-accent" if accent else ""
    return (
        f'<div class="hud-float-card hud-float-{pos}{accent_cls}">'
        f'<div class="hud-metric-label">{escape(label)}</div>'
        f'<div class="hud-metric-value">{escape(value)}</div>'
        f'<div class="hud-metric-sub">{escape(sub)}</div>'
        "</div>"
    )


def _network_svg(*, include_daze: bool) -> str:
    """Constellation lines from orb center to floating KPI cards."""
    lines = [
        (460, 170, 148, 52),
        (460, 170, 772, 52),
        (460, 170, 88, 170),
        (460, 170, 832, 170),
        (460, 170, 168, 310),
        (460, 170, 752, 310),
    ]
    if include_daze:
        lines.append((460, 170, 460, 38))
    line_html = "".join(
        f'<line class="hud-net-line" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}"/>'
        for x1, y1, x2, y2 in lines
    )
    nodes = [(460, 170), (148, 52), (772, 52), (88, 170), (832, 170), (168, 310), (752, 310)]
    if include_daze:
        nodes.append((460, 38))
    node_html = "".join(
        f'<circle class="hud-net-node" cx="{x}" cy="{y}" r="2.5"/>' for x, y in nodes
    )
    return (
        '<svg class="hud-network" viewBox="0 0 920 360" preserveAspectRatio="none" '
        'xmlns="http://www.w3.org/2000/svg">'
        f"{line_html}{node_html}</svg>"
    )


def _orb_classes(*, ai_brief_active: bool, voice_state: str) -> str:
    voice = (voice_state or "offline").strip().lower()
    if voice in {"wake", "listening"}:
        return "hud-orb-core hud-orb-core-listening"
    if voice == "thinking":
        return "hud-orb-core hud-orb-core-thinking"
    if voice == "speaking":
        return "hud-orb-core hud-orb-core-speaking"
    if voice == "idle":
        return "hud-orb-core hud-orb-core-voice-idle"
    if ai_brief_active:
        return "hud-orb-core hud-orb-core-active"
    return "hud-orb-core"


def _voice_pill(voice_state: str, detail: str) -> str:
    voice = (voice_state or "offline").strip().lower()
    if voice == "offline":
        return ""
    labels = {
        "idle": ("idle", "Hands-free · listening"),
        "wake": ("listen", "Wake word"),
        "listening": ("listen", detail or "Listening"),
        "thinking": ("think", detail or "Thinking"),
        "speaking": ("speak", detail or "Speaking"),
    }
    if voice not in labels:
        return ""
    cls, label = labels[voice]
    return f'<span class="hud-voice-pill {cls}">{escape(label)}</span>'


def _status_strip(
    *,
    metrics: dict,
    recall_metrics: dict,
    recall_declined_metrics: dict,
) -> str:
    bits = []
    reviews = int(metrics.get("review_count", 0))
    if reviews:
        bits.append(f"{reviews:,} reviews")
    open_recalls = int(recall_metrics.get("open_recalls", 0))
    if open_recalls:
        bits.append(f"{open_recalls:,} open recalls")
    declined = float(recall_declined_metrics.get("gross_declined_dollars", 0))
    if declined:
        bits.append(f"{_fmt_money(declined)} declined")
    pending = int(metrics.get("pending_outcome_count", 0))
    if pending:
        bits.append(f"{pending} pending OEM")
    if not bits:
        return "Awaiting data sync"
    return " · ".join(bits)


def render_command_center(
    *,
    metrics: dict,
    recall_metrics: dict | None = None,
    recall_declined_metrics: dict | None = None,
    popps_daze: str = "",
    brief_text: str = "",
    ai_brief_active: bool = False,
    voice_state: str = "offline",
    voice_detail: str = "",
    data_pulse: bool = False,
    include_brief: bool = True,
) -> None:
    """Cinematic home view — central orb with floating KPI widgets + morning brief."""
    recall_metrics = recall_metrics or {}
    recall_declined_metrics = recall_declined_metrics or {}

    cards: list[tuple[str, str, str, str, bool]] = [
        ("tl", "Reviews", _fmt_int(metrics.get("review_count", 0)), "RO Guard scope", False),
        ("tr", "Protected", _fmt_money(metrics.get("protected_value", 0)), "hard-stop value", False),
        ("l", "First-pass", _fmt_pct(metrics.get("first_pass_pct_resolved", 0)), "resolved claims", False),
        ("r", "Pending OEM", _fmt_int(metrics.get("pending_outcome_count", 0)), "awaiting outcome", False),
        (
            "bl",
            "Open recalls",
            _fmt_int(recall_metrics.get("open_recalls", 0)),
            "RecallPulse follow-up",
            False,
        ),
        (
            "br",
            "Declined $",
            _fmt_money(recall_declined_metrics.get("gross_declined_dollars", 0)),
            f"{_fmt_int(recall_declined_metrics.get('line_count', 0))} lines",
            False,
        ),
    ]
    has_daze = bool(popps_daze)
    if has_daze:
        cards.append(("tc", "POPPS DAZE", popps_daze, "dealership · May", True))

    float_html = "".join(
        _float_card(pos, label, value, sub, accent=accent) for pos, label, value, sub, accent in cards
    )

    orb_cls = _orb_classes(ai_brief_active=ai_brief_active, voice_state=voice_state)
    brief_cls = "hud-command-brief hud-command-brief-ai" if ai_brief_active else "hud-command-brief"
    brief_badge = (
        '<span class="hud-brief-badge">AI brief active</span>' if ai_brief_active else ""
    )
    status = _status_strip(
        metrics=metrics,
        recall_metrics=recall_metrics,
        recall_declined_metrics=recall_declined_metrics,
    )
    voice_pill = _voice_pill(voice_state, voice_detail)
    wrap_cls = "hud-command-wrap hud-command-wrap-pulse" if data_pulse else "hud-command-wrap"

    # No leading spaces on any line — Streamlit markdown treats 4-space indent as code.
    html = (
        f'<div class="{wrap_cls}">'
        '<div class="hud-panel-title" style="text-align:center;margin-bottom:0.35rem">'
        f"Command Center · {datetime.now().strftime('%A, %B %d')}{voice_pill}"
        "</div>"
        f'<div class="hud-status-strip">{escape(status)}</div>'
        '<div class="hud-command-scene">'
        f"{_network_svg(include_daze=has_daze)}"
        f"{float_html}"
        '<div class="hud-command-core">'
        '<div class="hud-constellation"></div>'
        '<div class="hud-orb-ring"></div>'
        '<div class="hud-orb-ring hud-orb-ring-2"></div>'
        f'<div class="{orb_cls}"></div>'
        "</div></div>"
    )
    if include_brief:
        html += (
            f'<div class="{brief_cls}">'
            f"{brief_badge}"
            '<div class="hud-panel-title">Morning Brief</div>'
            f'<div class="hud-brief">{escape(brief_text)}</div>'
            "</div>"
        )
    html += "</div>"
    st.markdown(html, unsafe_allow_html=True)


def render_command_brief_panel(
    *,
    brief_text: str,
    ai_brief_active: bool = False,
) -> None:
    brief_cls = "hud-command-brief hud-command-brief-ai" if ai_brief_active else "hud-command-brief"
    brief_badge = (
        '<span class="hud-brief-badge">AI brief active</span>' if ai_brief_active else ""
    )
    st.markdown(
        f'<div class="{brief_cls}">{brief_badge}'
        '<div class="hud-panel-title">Morning Brief</div>'
        f'<div class="hud-brief">{escape(brief_text)}</div></div>',
        unsafe_allow_html=True,
    )


def render_command_center_full(
    *,
    metrics: dict,
    recall_metrics: dict | None = None,
    recall_declined_metrics: dict | None = None,
    popps_daze: str = "",
    brief_text: str = "",
    ai_brief_active: bool = False,
    voice_state: str = "offline",
    voice_detail: str = "",
    data_pulse: bool = False,
) -> None:
    """Orb scene + tappable KPI row + morning brief (single import for chat UI)."""
    render_command_center(
        metrics=metrics,
        recall_metrics=recall_metrics,
        recall_declined_metrics=recall_declined_metrics,
        popps_daze=popps_daze,
        brief_text=brief_text,
        ai_brief_active=ai_brief_active,
        voice_state=voice_state,
        voice_detail=voice_detail,
        data_pulse=data_pulse,
        include_brief=False,
    )
    render_command_center_kpi_nav(
        metrics=metrics,
        recall_metrics=recall_metrics,
        recall_declined_metrics=recall_declined_metrics,
        popps_daze=popps_daze,
    )
    render_command_brief_panel(brief_text=brief_text, ai_brief_active=ai_brief_active)


def jump_to_dashboard(section: str) -> None:
    """Navigate to a dashboards sub-section from a command-center KPI."""
    section = (section or "ro_guard").strip().lower()
    if section not in {"ro_guard", "popps", "recall", "declined"}:
        section = "ro_guard"
    st.session_state["jarvis_main_tab"] = "dashboards"
    st.session_state["jarvis_main_tab_radio"] = "Dashboards"
    st.session_state["jarvis_dash_section"] = section
    st.session_state["jarvis_from_command_center"] = True
    st.rerun()


def render_command_center_kpi_nav(
    *,
    metrics: dict,
    recall_metrics: dict | None = None,
    recall_declined_metrics: dict | None = None,
    popps_daze: str = "",
) -> None:
    """Tappable KPI row — opens the matching dashboard section."""
    recall_metrics = recall_metrics or {}
    recall_declined_metrics = recall_declined_metrics or {}

    items: list[tuple[str, str, str, str]] = [
        ("reviews", "Reviews", _fmt_int(metrics.get("review_count", 0)), "ro_guard"),
        ("protected", "Protected", _fmt_money(metrics.get("protected_value", 0)), "ro_guard"),
        ("first_pass", "First-pass", _fmt_pct(metrics.get("first_pass_pct_resolved", 0)), "ro_guard"),
        ("pending_oem", "Pending OEM", _fmt_int(metrics.get("pending_outcome_count", 0)), "ro_guard"),
        (
            "open_recalls",
            "Open recalls",
            _fmt_int(recall_metrics.get("open_recalls", 0)),
            "recall",
        ),
        (
            "declined",
            "Declined $",
            _fmt_money(recall_declined_metrics.get("gross_declined_dollars", 0)),
            "declined",
        ),
    ]
    if popps_daze:
        items.append(("popps_daze", "POPPS DAZE", popps_daze, "popps"))

    st.markdown('<div class="hud-kpi-nav-marker"></div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="hud-kpi-nav-hint">Tap a metric to open its dashboard</div>',
        unsafe_allow_html=True,
    )

    row_size = 3
    for row_start in range(0, len(items), row_size):
        cols = st.columns(row_size)
        for col, (key, label, value, section) in zip(cols, items[row_start : row_start + row_size]):
            with col:
                if st.button(
                    f"{label}\n{value}",
                    key=f"hud_kpi_nav_{key}",
                    use_container_width=True,
                    help=f"Open {label} dashboard",
                ):
                    jump_to_dashboard(section)
