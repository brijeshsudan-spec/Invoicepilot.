import json
from pathlib import Path

from graph import app_graph
from validator import validate_invoice


def run_pipeline(pdf_path, filename=None):
    """Generator of UI events produced by the LangGraph workflow.

    Event: {"stage", "status": running|ok|warn|error, "detail", "seconds"}
    Last event: {"stage": "done", "status": "done", "result": {...}}
    """
    filename = filename or Path(pdf_path).name
    final = {}
    inputs = {"pdf_path": str(pdf_path), "filename": filename, "timings": {}}

    for mode, chunk in app_graph.stream(inputs, stream_mode=["custom", "updates"]):
        if mode == "custom":
            yield chunk  # live stage event
        else:  # "updates": {node_name: state_update}
            for update in chunk.values():
                if update:
                    final.update(update)

    yield {"stage": "done", "status": "done", "result": final["result"]}


def process_invoice(pdf_path):
    """Backward-compatible helper: returns the validated invoice or raises."""
    for event in run_pipeline(pdf_path):
        if event["status"] == "error" and event["stage"] != "Decision":
            raise ValueError(event.get("detail"))
        if event["stage"] == "done":
            return validate_invoice(event["result"]["invoice"])


if __name__ == "__main__":
    import sys

    pdf = sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent / "INVOICE.pdf"
    for ev in run_pipeline(str(pdf)):
        if ev["stage"] == "done":
            print("\n=== RESULT ===")
            print(json.dumps(ev["result"]["decision"], indent=2))
        elif ev["status"] != "running":
            print(f"[{ev['status'].upper():5}] {ev['stage']}: {ev.get('detail', '')}")
