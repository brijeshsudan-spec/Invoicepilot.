"""Invoice field extraction.

Provider via env var LLM_PROVIDER:
  "ollama" (default, local, free) | "groq" (hosted, free tier) | "none" (regex only, no LLM)
Safety nets: JSON retry, regex fallback for key fields, and a grounding check that
nulls out any invoice/PO number the model returned that isn't actually in the text.
"""
import json
import os
import re

FIELDS = ["invoice_number", "vendor", "po_number", "subtotal", "tax", "total_amount"]

PROMPT = """You are an invoice data extraction assistant.

Extract these fields from the invoice text: invoice_number, vendor (the company ISSUING
the invoice, not the one billed), po_number, subtotal, tax, total_amount.

Rules:
- Return ONLY valid JSON, no commentary.
- If a field is missing, use null. Never invent values.
- Amounts: digits only (e.g. "250000.00"), no currency symbols.

Invoice text:
{raw_text}

Expected JSON:
{{"invoice_number": null, "vendor": null, "po_number": null,
  "subtotal": null, "tax": null, "total_amount": null}}
"""


# ---------- LLM call ----------
def _call_llm(prompt):
    provider = os.getenv("LLM_PROVIDER", "ollama").lower()

    if provider == "none":
        raise RuntimeError("LLM disabled (LLM_PROVIDER=none); using regex extraction only")

    if provider == "groq":
        import requests

        resp = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"},
            json={
                "model": os.getenv("GROQ_MODEL", "llama-3.1-8b-instant"),
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0,
                "response_format": {"type": "json_object"},
            },
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]

    import ollama

    response = ollama.chat(
        model=os.getenv("OLLAMA_MODEL", "qwen2.5:3b"),
        messages=[{"role": "user", "content": prompt}],
        format="json",
        options={"temperature": 0},
    )
    return response.message.content


def _parse_json(text):
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            return json.loads(match.group(0))
        raise


# ---------- regex fallback ----------
_AMOUNT = r"(?:INR|Rs\.?|₹)?\s*([\d,]+(?:\.\d{1,2})?)"
_PATTERNS = {
    "invoice_number": r"Invoice\s*(?:No\.?|Number|#)\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-/]*)",
    "po_number": r"\b(PO-\d+)\b",
    "subtotal": r"Sub\s*-?\s*total\s*[:\-]?\s*" + _AMOUNT,
    "tax": r"Tax[^\n:]*[:\-]?\s*" + _AMOUNT,
    "total_amount": r"(?<![A-Za-z])(?:Grand\s+)?Total(?:\s+Amount)?(?:\s+Due)?\s*[:\-]?\s*" + _AMOUNT,
}


def regex_fallback(text):
    found = {}
    for field, pattern in _PATTERNS.items():
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            found[field] = m.group(1).replace(",", "") if field in ("subtotal", "tax", "total_amount") else m.group(1)
    # Vendor: explicit "Vendor:" line, else the first non-empty line (invoice letterhead)
    m = re.search(r"Vendor\s*[:\-]\s*(.+)", text, re.IGNORECASE)
    if m:
        found["vendor"] = m.group(1).strip()
    else:
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if lines and lines[0].upper() != "INVOICE":
            found["vendor"] = lines[0]
    return found


# ---------- grounding ----------
def _squash(s):
    return re.sub(r"\s+", "", str(s)).lower()


def _grounded(value, raw_text):
    return value is not None and _squash(value) in _squash(raw_text)


# ---------- public ----------
def extract_invoice_data(raw_text, max_attempts=2):
    data = {}
    for _ in range(max_attempts):
        try:
            data = _parse_json(_call_llm(PROMPT.format(raw_text=raw_text)))
            if isinstance(data, dict):
                break
        except Exception:  # noqa: BLE001 - bad JSON / transient API error -> retry
            data = {}

    data = {f: (data.get(f) if isinstance(data, dict) else None) for f in FIELDS}

    # Fill gaps (or LLM failure) from regex
    fallback = regex_fallback(raw_text)
    for field, value in fallback.items():
        if data.get(field) in (None, "", "null"):
            data[field] = value

    # Anti-hallucination: IDs must literally appear in the document
    for field in ("invoice_number", "po_number"):
        if data[field] is not None and not _grounded(data[field], raw_text):
            data[field] = None

    return data


if __name__ == "__main__":
    sample = """
    Invoice Number: INV-101
    Vendor: ABC Technologies
    PO Number: PO-1001
    Subtotal: 250000
    Tax: 0
    Total Amount: 250000
    """
    print(json.dumps(extract_invoice_data(sample), indent=2))
