"""SQLite storage: run history, duplicate detection, cumulative billing per PO."""
import json
import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "invoicepilot.db"


def _conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with _conn() as c:
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT,
                filename TEXT,
                invoice_number TEXT,
                vendor TEXT,
                po_number TEXT,
                total_amount REAL,
                status TEXT,
                summary TEXT,
                invoice_json TEXT,
                checks_json TEXT,
                timings_json TEXT
            )
            """
        )


def save_run(filename, invoice, decision, timings):
    """invoice: dict or None. decision: dict from matching. Returns run id."""
    init_db()
    invoice = invoice or {}
    with _conn() as c:
        cur = c.execute(
            """
            INSERT INTO runs (created_at, filename, invoice_number, vendor,
                po_number, total_amount, status, summary,
                invoice_json, checks_json, timings_json)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                datetime.now().isoformat(timespec="seconds"),
                filename,
                invoice.get("invoice_number"),
                invoice.get("vendor"),
                decision.get("po_number") or invoice.get("po_number"),
                float(invoice["total_amount"]) if invoice.get("total_amount") is not None else None,
                decision["status"],
                decision.get("summary"),
                json.dumps(invoice, default=str),
                json.dumps(decision.get("checks", []), default=str),
                json.dumps(timings),
            ),
        )
        return cur.lastrowid


def find_duplicate(vendor, invoice_number):
    """Earlier non-rejected run with same vendor + invoice number."""
    init_db()
    if not vendor or not invoice_number:
        return None
    with _conn() as c:
        row = c.execute(
            """
            SELECT * FROM runs
            WHERE lower(vendor)=lower(?) AND lower(invoice_number)=lower(?)
              AND status IN ('APPROVED','MANUAL REVIEW')
            ORDER BY id DESC LIMIT 1
            """,
            (vendor.strip(), invoice_number.strip()),
        ).fetchone()
    return dict(row) if row else None


def billed_so_far(po_number):
    """Sum of APPROVED invoices already booked against this PO."""
    init_db()
    with _conn() as c:
        row = c.execute(
            "SELECT COALESCE(SUM(total_amount),0) AS s FROM runs "
            "WHERE po_number=? AND status='APPROVED'",
            (po_number,),
        ).fetchone()
    return row["s"]


def list_runs(limit=200):
    init_db()
    with _conn() as c:
        rows = c.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def reset_db():
    """Wipe history (handy between demo rehearsals)."""
    init_db()
    with _conn() as c:
        c.execute("DELETE FROM runs")
