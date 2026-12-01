"""Invoice <-> PO matching. Every decision is backed by a list of checks."""
import re
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher

import db
from read_po import find_purchase_order, purchase_orders

# ---- Business rules (state these as assumptions in your demo) ----
TOLERANCE_PASS = Decimal("0.02")    # <= 2% over  -> pass
TOLERANCE_REVIEW = Decimal("0.10")  # 2-10% over  -> manual review, >10% -> reject
TAX_TOLERANCE = Decimal("1.00")     # rounding allowance on subtotal + tax = total
APPROVED_VENDORS = ["ABC Technologies", "XYZ Supplies", "Global Traders"]

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"
SUFFIXES = {"pvt", "ltd", "limited", "inc", "llc", "co", "corp", "private", "company"}


# ---------- helpers ----------
def _check(name, status, detail):
    return {"name": name, "status": status, "detail": detail}


def _dec(value):
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value).replace(",", "").replace("₹", "").strip())
    except InvalidOperation:
        return None


def _normalize(name):
    words = re.sub(r"[^a-z0-9 ]", " ", (name or "").lower()).split()
    return " ".join(w for w in words if w not in SUFFIXES)


def vendor_similarity(a, b):
    na, nb = _normalize(a), _normalize(b)
    if not na or not nb:
        return 0.0
    score = SequenceMatcher(None, na, nb).ratio()
    # "ABC Tech Pvt Ltd" vs "ABC Technologies": abbreviation of the same name
    if na.startswith(nb) or nb.startswith(na):
        score = max(score, 0.9)
    return score


def _best_approved_vendor(vendor):
    best = max(APPROVED_VENDORS, key=lambda v: vendor_similarity(vendor, v))
    return best, vendor_similarity(vendor, best)


def _infer_po(vendor, amount):
    """No PO on invoice: find POs for this vendor with room for this amount."""
    candidates = []
    for _, row in purchase_orders.iterrows():
        if vendor_similarity(vendor, row["vendor_name"]) < 0.85:
            continue
        po_total = Decimal(str(row["total_amount"]))
        remaining = po_total - Decimal(str(db.billed_so_far(row["po_number"])))
        if remaining > 0 and abs(amount - remaining) / remaining <= TOLERANCE_PASS:
            candidates.append(row["po_number"])
    return candidates


def _decide(checks):
    fails = [c for c in checks if c["status"] == FAIL]
    warns = [c for c in checks if c["status"] == WARN]
    if fails:
        return "REJECTED", "; ".join(c["detail"] for c in fails)
    if warns:
        return "MANUAL REVIEW", "; ".join(c["detail"] for c in warns)
    return "APPROVED", f"All {len(checks)} checks passed"


# ---------- main entry ----------
def match_invoice_with_po(invoice):
    checks = []
    vendor = getattr(invoice, "vendor", None)
    invoice_number = getattr(invoice, "invoice_number", None)
    po_number = getattr(invoice, "po_number", None)
    total = _dec(getattr(invoice, "total_amount", None))
    subtotal = _dec(getattr(invoice, "subtotal", None))
    tax = _dec(getattr(invoice, "tax", None))
    matched_po_number = po_number

    # 1. Required fields
    missing = [n for n, v in [("invoice number", invoice_number),
                              ("vendor", vendor),
                              ("total amount", total)] if not v]
    if missing:
        checks.append(_check("Required fields", FAIL if "total amount" in missing else WARN,
                             f"Missing: {', '.join(missing)}"))
    else:
        checks.append(_check("Required fields", PASS, "Invoice number, vendor and total present"))

    if total is None:  # nothing else can be evaluated meaningfully
        status, summary = _decide(checks)
        return {"status": status, "summary": summary, "reason": summary,
                "po_number": po_number, "checks": checks}

    # 2. Approved vendor
    if vendor:
        best, score = _best_approved_vendor(vendor)
        if score >= 0.85:
            checks.append(_check("Approved vendor", PASS, f"'{vendor}' matches approved vendor '{best}'"))
        else:
            checks.append(_check("Approved vendor", FAIL, f"'{vendor}' is not on the approved vendor list"))

    # 3. Duplicate detection
    dup = db.find_duplicate(vendor, invoice_number)
    if dup:
        checks.append(_check("Duplicate check", FAIL,
                             f"Invoice {invoice_number} from {vendor} already processed "
                             f"(run #{dup['id']}, {dup['status']})"))
    elif invoice_number:
        checks.append(_check("Duplicate check", PASS, "No earlier invoice with this vendor + number"))
    else:
        checks.append(_check("Duplicate check", WARN, "Cannot check duplicates without an invoice number"))

    # 4. Resolve PO (explicit, or infer when missing)
    if not po_number:
        candidates = _infer_po(vendor, total) if vendor else []
        if len(candidates) == 1:
            matched_po_number = candidates[0]
            checks.append(_check("PO reference", WARN,
                                 f"No PO on invoice; inferred {matched_po_number} from vendor + amount. "
                                 "Confirm with buyer"))
        elif len(candidates) > 1:
            checks.append(_check("PO reference", WARN,
                                 f"No PO on invoice; {len(candidates)} possible POs ({', '.join(candidates)})"))
        else:
            checks.append(_check("PO reference", WARN, "No PO on invoice and none could be inferred"))
    else:
        checks.append(_check("PO reference", PASS, f"Invoice cites {po_number}"))

    po = find_purchase_order(matched_po_number) if matched_po_number else None
    if matched_po_number and po is None:
        checks.append(_check("PO lookup", WARN, f"{matched_po_number} not found in purchase orders"))

    # 5-6. Vendor vs PO, amount vs PO (only if a PO was resolved)
    if po is not None:
        sim = vendor_similarity(vendor, po["vendor_name"])
        if sim >= 0.95:
            checks.append(_check("Vendor vs PO", PASS, f"Vendor matches PO vendor '{po['vendor_name']}'"))
        elif sim >= 0.80:
            checks.append(_check("Vendor vs PO", WARN,
                                 f"'{vendor}' is similar to PO vendor '{po['vendor_name']}' ({sim:.0%})"))
        else:
            checks.append(_check("Vendor vs PO", FAIL,
                                 f"Vendor '{vendor}' differs from PO vendor '{po['vendor_name']}'"))

        po_total = Decimal(str(po["total_amount"]))
        billed = Decimal(str(db.billed_so_far(po["po_number"])))
        remaining = po_total - billed

        if remaining <= 0:
            checks.append(_check("Amount vs PO", FAIL,
                                 f"{po['po_number']} is already fully billed ({billed} of {po_total})"))
        elif total <= remaining:
            if total >= remaining * (1 - TOLERANCE_PASS):
                checks.append(_check("Amount vs PO", PASS,
                                     f"{total} matches remaining PO balance {remaining}"))
            else:
                left = remaining - total
                checks.append(_check("Amount vs PO", PASS,
                                     f"Partial billing: {total} of {remaining} remaining; {left} left after this"))
        else:
            over_pct = (total - remaining) / remaining
            msg = f"Invoice {total} exceeds remaining PO balance {remaining} by {over_pct:.1%}"
            if over_pct <= TOLERANCE_PASS:
                checks.append(_check("Amount vs PO", PASS, msg + " (within 2% tolerance)"))
            elif over_pct <= TOLERANCE_REVIEW:
                checks.append(_check("Amount vs PO", WARN, msg + " (2-10%: needs review)"))
            else:
                checks.append(_check("Amount vs PO", FAIL, msg + " (over 10%: rejected)"))

    # 7. Tax arithmetic
    if subtotal is not None and total is not None:
        expected = subtotal + (tax or Decimal("0"))
        if abs(expected - total) <= TAX_TOLERANCE:
            checks.append(_check("Tax arithmetic", PASS, f"{subtotal} + {tax or 0} = {total}"))
        else:
            checks.append(_check("Tax arithmetic", WARN,
                                 f"Subtotal {subtotal} + tax {tax or 0} = {expected}, but total is {total}"))
    else:
        checks.append(_check("Tax arithmetic", WARN, "Subtotal missing; cannot verify tax math"))

    status, summary = _decide(checks)
    return {
        "status": status,
        "summary": summary,
        "reason": summary,  # kept for backward compatibility
        "po_number": matched_po_number,
        "checks": checks,
    }
