"""
Hana Recruiter Dashboard
HashHire — AI Conversational Screening by Hana

Reads live data from Google Sheets (6 tabs).
Auth: Google Application Default Credentials (gcloud auth application-default login)
Run: streamlit run app.py
"""

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import gspread
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from datetime import datetime

# ── Config ────────────────────────────────────────────────────────────────────

SHEET_ID = "1nimz2B0XH0pap13qhUHQwRTPeKngWihGqSCw5tCI95I"
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.file",
]

SIGNAL_STRENGTH_ORDER = ["strong", "moderate", "weak"]
SIGNAL_STRENGTH_COLORS = {
    "strong":   "#22c55e",
    "moderate": "#f59e0b",
    "weak":     "#ef4444",
}
CONFIDENCE_COLORS = {
    "high":   "#22c55e",
    "medium": "#f59e0b",
    "low":    "#ef4444",
}

# ── Auth & Data ───────────────────────────────────────────────────────────────

def _get_google_config():
    """Load Google OAuth config from st.secrets or environment variables."""
    import os
    try:
        g = st.secrets["google"]
        return {
            "client_id":     g["client_id"],
            "client_secret": g["client_secret"],
            "refresh_token": g["refresh_token"],
            "token_uri":     g.get("token_uri", "https://oauth2.googleapis.com/token"),
        }
    except Exception:
        # Fallback to environment variables (Cloud Run)
        return {
            "client_id":     os.environ["GOOGLE_CLIENT_ID"],
            "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
            "refresh_token": os.environ["GOOGLE_REFRESH_TOKEN"],
            "token_uri":     os.environ.get("GOOGLE_TOKEN_URI", "https://oauth2.googleapis.com/token"),
        }


@st.cache_resource(ttl=3600)
def get_gspread_client():
    """Authenticate with Google using OAuth credentials."""
    g = _get_google_config()
    creds = Credentials(
        token=None,
        refresh_token=g["refresh_token"],
        token_uri=g["token_uri"],
        client_id=g["client_id"],
        client_secret=g["client_secret"],
        scopes=SCOPES,
    )
    creds.refresh(Request())
    return gspread.authorize(creds)


@st.cache_data(ttl=60)
def load_all_data():
    """Load all 5 tabs from Google Sheets directly."""
    gc = get_gspread_client()
    sh = gc.open_by_key(SHEET_ID)

    tab_map = {
        "sessions":     "Sessions",
        "messages":     "Messages",
        "signals":      "Extracted Signals",
        "implications": "Placement Implications",
        "summaries":    "Summaries",
    }
    data = {}
    for key, tab_name in tab_map.items():
        try:
            ws = sh.worksheet(tab_name)
            records = ws.get_all_records()
            data[key] = pd.DataFrame(records) if records else pd.DataFrame()
        except Exception as e:
            data[key] = pd.DataFrame()
            st.warning(f"Could not load '{tab_name}': {e}")
    return data


# ── Helpers ───────────────────────────────────────────────────────────────────

def badge(text, color="#6366f1"):
    """Inline colored badge."""
    return f'<span style="background:{color};color:#fff;padding:2px 8px;border-radius:999px;font-size:12px;font-weight:600">{text}</span>'


def status_badge(status):
    colors = {
        "active":  "#3b82f6",
        "closed":  "#6b7280",
        "pending": "#f59e0b",
    }
    return badge(status, colors.get(status, "#6b7280"))


def summary_badge(val):
    if val == "done":
        return badge("✓ Ready", "#22c55e")
    elif val == "pending":
        return badge("⏳ Pending", "#f59e0b")
    else:
        return badge(str(val), "#6b7280")


def format_session_id_ts(session_id):
    """Extract timestamp from session_id (chat_id_timestamp)."""
    try:
        ts_ms = int(session_id.split("_")[1])
        return datetime.fromtimestamp(ts_ms / 1000).strftime("%d %b %Y, %H:%M")
    except Exception:
        return "—"


# ── Pages ─────────────────────────────────────────────────────────────────────

def page_overview(data):
    st.title("🧠 Hana Recruiter Dashboard")
    st.caption("HashHire · AI Conversational Screening · Live from Google Sheets")

    sessions = data["sessions"]
    signals  = data["signals"]
    summaries = data["summaries"]

    if sessions.empty:
        st.info("No sessions yet. Candidates will appear here once they message Hana.")
        return

    # ── KPI Row ──
    total      = len(sessions)
    active     = len(sessions[sessions.get("session_status", pd.Series()) == "active"]) if "session_status" in sessions.columns else 0
    closed     = len(sessions[sessions.get("session_status", pd.Series()) == "closed"]) if "session_status" in sessions.columns else 0
    summarised = len(sessions[sessions.get("summary_complete", pd.Series()) == "done"]) if "summary_complete" in sessions.columns else 0

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Candidates", total)
    c2.metric("Active Sessions", active)
    c3.metric("Completed", closed)
    c4.metric("Summaries Ready", summarised)

    st.divider()

    # ── Role breakdown chart ──
    if "role_name" in sessions.columns and not sessions["role_name"].eq("").all():
        role_counts = sessions[sessions["role_name"] != ""]["role_name"].value_counts().reset_index()
        role_counts.columns = ["Role", "Count"]
        fig = px.bar(
            role_counts, x="Role", y="Count",
            color="Role",
            color_discrete_sequence=["#6366f1", "#22d3ee", "#f59e0b"],
            title="Candidates by Role",
        )
        fig.update_layout(showlegend=False, height=300, margin=dict(t=40, b=0, l=0, r=0))
        st.plotly_chart(fig, use_container_width=True)

    st.divider()

    # ── Candidate table ──
    st.subheader("All Candidates")

    # Merge signal counts
    if not signals.empty and "session_id" in signals.columns:
        sig_counts = signals.groupby("session_id").size().reset_index(name="signals")
    else:
        sig_counts = pd.DataFrame(columns=["session_id", "signals"])

    display = sessions.copy()
    display = display.merge(sig_counts, on="session_id", how="left")
    display["signals"] = display["signals"].fillna(0).astype(int)

    # Timestamp from session_id
    display["started"] = display["session_id"].apply(format_session_id_ts)

    # Build display rows
    cols_to_show = []
    for _, row in display.iterrows():
        name    = row.get("candidate_name", "—") or "—"
        role    = row.get("role_name", "—") or "—"
        status  = row.get("session_status", "—")
        sig_n   = row.get("signals", 0)
        summary = row.get("summary_complete", "—")
        started = row.get("started", "—")
        session_id = row.get("session_id", "")
        cols_to_show.append({
            "Session ID": session_id,
            "Candidate": name,
            "Role": role,
            "Started": started,
            "Status": status,
            "Signals": sig_n,
            "Summary": summary,
        })

    df_display = pd.DataFrame(cols_to_show)

    # Filter controls
    col_f1, col_f2 = st.columns([1, 1])
    with col_f1:
        role_filter = st.selectbox(
            "Filter by Role",
            ["All"] + sorted(df_display["Role"].unique().tolist()),
        )
    with col_f2:
        status_filter = st.selectbox(
            "Filter by Status",
            ["All"] + sorted(df_display["Status"].unique().tolist()),
        )

    filtered = df_display.copy()
    if role_filter != "All":
        filtered = filtered[filtered["Role"] == role_filter]
    if status_filter != "All":
        filtered = filtered[filtered["Status"] == status_filter]

    if filtered.empty:
        st.info("No candidates match the current filters.")
        return

    # Render table with clickable rows
    for _, row in filtered.iterrows():
        with st.container():
            c1, c2, c3, c4, c5, c6 = st.columns([3, 2, 1.5, 1, 1, 1.5])
            c1.markdown(f"**{row['Candidate']}**\n\n`{row['Session ID']}`", unsafe_allow_html=True)
            c2.markdown(row["Role"])
            c3.markdown(row["Started"])
            c4.markdown(f"🔵 {row['Signals']} signals")
            c5.markdown(row["Status"])
            c6.markdown(row["Summary"])
            if c6.button("View →", key=f"view_{row['Session ID']}"):
                st.session_state["selected_session"] = row["Session ID"]
                st.session_state["page"] = "detail"
                st.rerun()
            st.divider()


def page_detail(data, session_id):
    sessions    = data["sessions"]
    signals     = data["signals"]
    implications = data["implications"]
    summaries   = data["summaries"]
    messages    = data["messages"]

    # Header
    if st.button("← Back to Dashboard"):
        st.session_state["page"] = "overview"
        st.session_state.pop("selected_session", None)
        st.rerun()

    # Session metadata
    sess_row = sessions[sessions["session_id"] == session_id]
    if sess_row.empty:
        st.error(f"Session `{session_id}` not found.")
        return

    row = sess_row.iloc[0]
    name   = row.get("candidate_name", "Unknown") or "Unknown"
    role   = row.get("role_name", "—") or "—"
    status = row.get("session_status", "—")
    started = format_session_id_ts(session_id)

    st.title(f"👤 {name}")
    st.markdown(
        f"**Role:** {role} &nbsp;|&nbsp; "
        f"**Status:** {status} &nbsp;|&nbsp; "
        f"**Started:** {started}",
        unsafe_allow_html=True,
    )
    st.divider()

    # ── Recruiter Summary ──────────────────────────────────────────────────────
    st.subheader("📋 Recruiter Summary")
    sess_summaries = summaries[summaries["session_id"] == session_id] if not summaries.empty and "session_id" in summaries.columns else pd.DataFrame()

    if sess_summaries.empty:
        st.info("Summary not yet generated. Run `/close` to trigger analysis.")
    else:
        summ = sess_summaries.iloc[0]
        st.markdown(summ.get("summary_text", "—"))
        gen_at = summ.get("generated_at", "")
        if gen_at:
            st.caption(f"Generated: {gen_at}")

    st.divider()

    # ── Signals ────────────────────────────────────────────────────────────────
    st.subheader("🔍 Extracted Signals")
    sess_signals = signals[signals["session_id"] == session_id] if not signals.empty and "session_id" in signals.columns else pd.DataFrame()

    if sess_signals.empty:
        st.info("No signals extracted yet.")
    else:
        # Group by signal_type
        if "signal_type" in sess_signals.columns:
            types = sess_signals["signal_type"].unique()
            for sig_type in sorted(types):
                type_sigs = sess_signals[sess_signals["signal_type"] == sig_type]
                st.markdown(f"**{sig_type.replace('_', ' ').title()}**")
                for _, sig in type_sigs.iterrows():
                    strength = str(sig.get("strength", "")).lower()
                    color = SIGNAL_STRENGTH_COLORS.get(strength, "#6b7280")
                    with st.expander(
                        f"{sig.get('signal_name', '—')}  ·  strength: {strength}"
                    ):
                        st.markdown(f"**Evidence:** {sig.get('evidence', '—')}")
                        st.markdown(f"**Observable Indicators:** {sig.get('observable_indicators', '—')}")
                        cols = st.columns(2)
                        cols[0].metric("Strength", strength.capitalize())
                        cols[1].metric("Signal Type", sig_type)
        else:
            st.dataframe(sess_signals, use_container_width=True)

    st.divider()

    # ── Placement Implications ─────────────────────────────────────────────────
    st.subheader("🎯 Placement Implications")
    sess_impl = implications[implications["session_id"] == session_id] if not implications.empty and "session_id" in implications.columns else pd.DataFrame()

    if sess_impl.empty:
        st.info("No placement implications yet.")
    else:
        for _, impl in sess_impl.iterrows():
            conf = str(impl.get("confidence", "")).lower()
            with st.expander(impl.get("implication", "—")):
                st.markdown(f"**Supporting Signals:** {impl.get('supporting_signals', '—')}")
                st.markdown(f"**Confidence:** {conf.capitalize()}")
                guardrail = impl.get("guardrail_notes", "")
                if guardrail:
                    st.warning(f"⚠️ Guardrail Note: {guardrail}")

    st.divider()

    # ── Message Count ──────────────────────────────────────────────────────────
    st.subheader("💬 Conversation")
    sess_msgs = messages[messages["session_id"] == session_id] if not messages.empty and "session_id" in messages.columns else pd.DataFrame()
    if sess_msgs.empty:
        st.info("No messages on record.")
    else:
        st.metric("Total messages", len(sess_msgs))
        with st.expander("View raw message log"):
            # Use whichever columns exist in the Messages tab
            possible_cols = ["sender", "message_text", "timestamp", "turn_number"]
            show_cols = [c for c in possible_cols if c in sess_msgs.columns]
            if not show_cols:
                show_cols = list(sess_msgs.columns)
            st.dataframe(sess_msgs[show_cols], use_container_width=True)


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    import os

    st.set_page_config(
        page_title="Hana · Recruiter Dashboard",
        page_icon="🧠",
        layout="wide",
        initial_sidebar_state="collapsed",
    )

    # ── Password gate ──────────────────────────────────────────────────────────
    pwd_required = os.environ.get("DASHBOARD_PASSWORD", "")
    if pwd_required and not st.session_state.get("authenticated"):
        st.title("🧠 Hana Recruiter Dashboard")
        st.caption("HashHire · AI Conversational Screening")
        st.divider()
        pwd = st.text_input("Password", type="password", placeholder="Enter dashboard password")
        if st.button("Sign in", type="primary"):
            if pwd == pwd_required:
                st.session_state["authenticated"] = True
                st.rerun()
            else:
                st.error("Incorrect password.")
        return

    # Custom CSS
    st.markdown("""
    <style>
    .block-container { padding-top: 2rem; max-width: 1100px; }
    .stMetric label { font-size: 13px; color: #6b7280; }
    .stExpander summary { font-weight: 600; }
    div[data-testid="stHorizontalBlock"] { align-items: center; }
    </style>
    """, unsafe_allow_html=True)

    # Load data
    with st.spinner("Loading candidate data..."):
        try:
            data = load_all_data()
        except Exception as e:
            st.error(f"Failed to load data from Google Sheets: {e}")
            return

    # Sidebar refresh
    with st.sidebar:
        st.header("Controls")
        if st.button("🔄 Refresh Data"):
            st.cache_data.clear()
            st.rerun()
        st.caption("Data auto-refreshes every 60 seconds.")

    # Route pages
    page = st.session_state.get("page", "overview")

    if page == "detail":
        session_id = st.session_state.get("selected_session")
        if session_id:
            page_detail(data, session_id)
        else:
            st.session_state["page"] = "overview"
            st.rerun()
    else:
        page_overview(data)


if __name__ == "__main__":
    main()
