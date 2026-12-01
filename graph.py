import json
import time
from typing import Any, Optional, TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

import db
from llm_extractor import extract_invoice_data
from matching import match_invoice_with_po
from ocr import ocr_text_from_pdf
from pdf_extractor import extract_text_from_pdf
from validator import validate_invoice


class InvoiceState(TypedDict, total=False):
    pdf_path: str
    filename: str
    raw_text: str
    used_ocr: bool
    extracted: dict
    invoice: Any
    invoice_dict: dict
    decision: dict
    timings: dict
    error: Optional[str]
    error_stage: Optional[str]
    result: dict


# ---------- decorator: emits live "running / ok / error" events ----------
def stage(name, key):
    """Wrap a node fn that returns (state_update, detail, status)."""

    def deco(fn):
        def wrapper(state):
            write = get_stream_writer()
            write({"stage": name, "status": "running"})
            t0 = time.time()
            timings = dict(state.get("timings", {}))
            try:
                update, detail, status = fn(state)
            except Exception as e:  # noqa: BLE001 - we want every failure recorded
                timings[key] = round(time.time() - t0, 2)
                write({"stage": name, "status": "error", "detail": str(e), "seconds": timings[key]})
                return {"error": str(e), "error_stage": name, "timings": timings}
            timings[key] = round(time.time() - t0, 2)
            write({"stage": name, "status": status, "detail": detail, "seconds": timings[key]})
            update["timings"] = timings
            return update

        wrapper.__name__ = fn.__name__
        return wrapper

    return deco


# ---------- nodes ----------
@stage("Extract PDF text", "extract")
def extract_text(state):
    text = extract_text_from_pdf(state["pdf_path"])
    if not text.strip():
        return {"raw_text": "", "used_ocr": False}, "No text layer found, routing to OCR", "warn"
    return {"raw_text": text, "used_ocr": False}, f"{len(text)} characters read", "ok"


@stage("OCR fallback", "ocr")
def ocr(state):
    text = ocr_text_from_pdf(state["pdf_path"])
    if not text.strip():
        raise ValueError("OCR produced no text; document may be blank or unreadable")
    return {"raw_text": text, "used_ocr": True}, f"OCR recovered {len(text)} characters", "warn"


@stage("AI field extraction", "llm")
def llm_extract(state):
    data = extract_invoice_data(state["raw_text"])
    return {"extracted": data}, json.dumps(data), "ok"


@stage("Validate & normalise", "validate")
def validate(state):
    invoice = validate_invoice(state["extracted"])
    invoice_dict = json.loads(json.dumps(invoice.model_dump(), default=str))
    return {"invoice": invoice, "invoice_dict": invoice_dict}, "Amounts parsed, fields typed", "ok"


@stage("Match against PO & rules", "match")
def match(state):
    decision = match_invoice_with_po(state["invoice"])
    flagged = sum(c["status"] != "PASS" for c in decision["checks"])
    detail = f"{len(decision['checks'])} checks, {flagged} flagged"
    return {"decision": decision}, detail, ("ok" if flagged == 0 else "warn")


def finalize(state):
    write = get_stream_writer()
    if state.get("error"):
        decision = {
            "status": "ERROR",
            "summary": f"{state.get('error_stage')} failed: {state['error']}",
            "checks": [],
        }
    else:
        decision = state["decision"]
    timings = state.get("timings", {})
    run_id = db.save_run(state["filename"], state.get("invoice_dict"), decision, timings)
    write(
        {
            "stage": "Decision",
            "status": "error" if decision["status"] == "ERROR" else "ok",
            "detail": f"{decision['status']}: {decision['summary']}",
        }
    )
    return {
        "result": {
            "run_id": run_id,
            "invoice": state.get("invoice_dict"),
            "decision": decision,
            "timings": timings,
            "used_ocr": state.get("used_ocr", False),
        }
    }


# ---------- routers ----------
def after_extract(state):
    if state.get("error"):
        return "finalize"
    return "ocr" if not state.get("raw_text", "").strip() else "llm_extract"


def go_or_finalize(next_node):
    def router(state):
        return "finalize" if state.get("error") else next_node

    return router


def build_graph():
    g = StateGraph(InvoiceState)
    g.add_node("extract_text", extract_text)
    g.add_node("ocr", ocr)
    g.add_node("llm_extract", llm_extract)
    g.add_node("validate", validate)
    g.add_node("match", match)
    g.add_node("finalize", finalize)

    g.add_edge(START, "extract_text")
    g.add_conditional_edges(
        "extract_text", after_extract,
        {"ocr": "ocr", "llm_extract": "llm_extract", "finalize": "finalize"},
    )
    for src, nxt in [("ocr", "llm_extract"), ("llm_extract", "validate"), ("validate", "match"), ("match", "finalize")]:
        g.add_conditional_edges(src, go_or_finalize(nxt), {nxt: nxt, "finalize": "finalize"})
    g.add_edge("finalize", END)
    return g.compile()


app_graph = build_graph()


if __name__ == "__main__":
    # Paste this into https://mermaid.live to show your process map in the demo
    print(app_graph.get_graph().draw_mermaid())
