import json
import os
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

import db
from main import run_pipeline
from read_po import purchase_orders

PROJECT = Path(__file__).resolve().parent
SAMPLES = PROJECT / "samples" if (PROJECT / "samples").exists() else PROJECT

STAGES = [
    "Extract PDF text",
    "OCR fallback",
    "AI field extraction",
    "Validate & normalise",
    "Match against PO & rules",
    "Decision",
]
ICON = {"pending": "⚪", "running": "⏳", "ok": "✅", "warn": "⚠️", "error": "❌"}
CHECK_ICON = {"PASS": "✅", "WARN": "⚠️", "FAIL": "❌"}
STATUS_ICON = {"APPROVED": "🟢", "MANUAL REVIEW": "🟡", "REJECTED": "🔴", "ERROR": "⚫"}

st.set_page_config(page_title="InvoicePilot", page_icon="📄", layout="wide")
db.init_db()

# ---------------- sidebar ----------------
with st.sidebar:
    st.title("📄 InvoicePilot")
    st.caption("PDF → extraction → PO matching → decision")
    st.divider()
    st.markdown("**Rules in force**")
    st.markdown(
        "- Amount ≤ 2% over PO balance: pass\n"
        "- 2–10% over: manual review\n"
        "- > 10% over: reject\n"
        "- Duplicate invoice: reject\n"
        "- Unapproved vendor: reject\n"
        "- Missing PO: infer or review\n"
        "- Partial billing tracked per PO"
    )
    st.divider()
    if st.button("🗑️ Reset run history", help="Clears history (use between demo rehearsals)"):
        db.reset_db()
        st.success("History cleared")
        st.rerun()


# ---------------- helpers ----------------
def render_stages(box, state):
    lines = []
    for name in STAGES:
        if name == "OCR fallback" and name not in state:
            continue  # only shown when the scanned-PDF branch fires
        status, detail, secs = state.get(name, ("pending", "", None))
        text = f"{ICON[status]} **{name}**"
        if secs is not None:
            text += f"  `{secs}s`"
        if detail and status != "running":
            text += f"  \n&nbsp;&nbsp;&nbsp;&nbsp;<small>{detail[:220]}</small>"
        lines.append(text)
    box.markdown("\n\n".join(lines), unsafe_allow_html=True)


def show_decision(decision):
    status = decision["status"]
    msg = f"{STATUS_ICON.get(status, '')} **{status}**: {decision.get('summary', '')}"
    if status == "APPROVED":
        st.success(msg)
    elif status == "MANUAL REVIEW":
        st.warning(msg)
    else:
        st.error(msg)


def show_checks(checks):
    if not checks:
        st.info("No checks were recorded for this run.")
        return
    df = pd.DataFrame(
        {
            "": [CHECK_ICON[c["status"]] for c in checks],
            "Check": [c["name"] for c in checks],
            "Result": [c["detail"] for c in checks],
        }
    )
    st.dataframe(df, hide_index=True, use_container_width=True)


# ---------------- tabs ----------------
tab_run, tab_dash, tab_po = st.tabs(["▶️ Process invoice", "📊 Dashboard", "📦 Purchase orders"])

# ===== TAB 1: process =====
with tab_run:
    st.subheader("Process an invoice")
    sample_files = sorted(SAMPLES.glob("*.pdf")) if SAMPLES.exists() else []

    source = st.radio(
        "Input", ["Upload a PDF", "Pick a sample"] if sample_files else ["Upload a PDF"],
        horizontal=True,
    )

    pdf_path, display_name, temp_path = None, None, None
    if source == "Upload a PDF":
        up = st.file_uploader("Invoice PDF", type=["pdf"])
        if up:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as f:
                f.write(up.getbuffer())
                temp_path = f.name
            pdf_path, display_name = temp_path, up.name
    else:
        choice = st.selectbox("Sample invoice", [p.name for p in sample_files])
        pdf_path, display_name = str(SAMPLES / choice), choice

    if st.button("🚀 Run process", type="primary", disabled=pdf_path is None):
        left, right = st.columns([1, 1.4])
        with left:
            st.markdown("#### Live run")
            stage_box = st.empty()
        state = {}
        render_stages(stage_box, state)

        result = None
        try:
            for ev in run_pipeline(pdf_path, filename=display_name):
                if ev["stage"] == "done":
                    result = ev["result"]
                    continue
                state[ev["stage"]] = (ev["status"], ev.get("detail", ""), ev.get("seconds"))
                render_stages(stage_box, state)
        finally:
            if temp_path and os.path.exists(temp_path):
                os.remove(temp_path)

        with right:
            st.markdown("#### Outcome")
            if result:
                show_decision(result["decision"])
                st.markdown("**Reasoning (checks)**")
                show_checks(result["decision"]["checks"])
                with st.expander("Extracted invoice data"):
                    st.json(result["invoice"] or {})
                st.caption(f"Saved as run #{result['run_id']}")

# ===== TAB 2: dashboard =====
with tab_dash:
    runs = db.list_runs()
    st.subheader("Dashboard")
    if not runs:
        st.info("No runs yet. Process an invoice first.")
    else:
        df = pd.DataFrame(runs)
        total = len(df)
        counts = df["status"].value_counts()

        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("Total runs", total)
        c2.metric("🟢 Approved", int(counts.get("APPROVED", 0)))
        c3.metric("🟡 Review", int(counts.get("MANUAL REVIEW", 0)))
        c4.metric("🔴 Rejected", int(counts.get("REJECTED", 0)))
        c5.metric("Auto-approval rate", f"{counts.get('APPROVED', 0) / total:.0%}")

        st.bar_chart(counts)

        st.markdown("#### Run history")
        view = df[["id", "created_at", "filename", "invoice_number", "vendor",
                   "po_number", "total_amount", "status", "summary"]].copy()
        view.insert(0, "", view["status"].map(lambda s: STATUS_ICON.get(s, "")))
        st.dataframe(view, hide_index=True, use_container_width=True)

        st.markdown("#### Run details")
        run_id = st.selectbox("Select a run", df["id"].tolist())
        row = df[df["id"] == run_id].iloc[0]
        show_decision({"status": row["status"], "summary": row["summary"]})
        show_checks(json.loads(row["checks_json"] or "[]"))
        d1, d2 = st.columns(2)
        with d1:
            st.markdown("**Extracted data**")
            st.json(json.loads(row["invoice_json"] or "{}"))
        with d2:
            st.markdown("**Stage timings (s)**")
            st.json(json.loads(row["timings_json"] or "{}"))

# ===== TAB 3: purchase orders =====
with tab_po:
    st.subheader("Purchase orders")
    po = purchase_orders.copy()
    po["billed_so_far"] = po["po_number"].map(db.billed_so_far)
    po["remaining"] = po["total_amount"] - po["billed_so_far"]
    st.dataframe(po, hide_index=True, use_container_width=True)
    st.caption("Billed = sum of APPROVED invoices matched to the PO.")
