# InvoicePilot: assumptions & design notes

- Tolerance: up to 2% over remaining PO balance passes; 2-10% goes to manual review; >10% is rejected.
- Under-billing is treated as partial billing (valid). Remaining balance = PO total - APPROVED invoices.
- Duplicate = same vendor + invoice number already APPROVED or in MANUAL REVIEW.
- Approved vendor list is a fixed list; fuzzy matching tolerates suffixes (Pvt, Ltd, Inc) and abbreviations.
- Missing PO: inferred only if exactly one open PO for that vendor fits the amount; always routed to review.
- Unknown / unreadable data never auto-approves: it goes to MANUAL REVIEW or REJECTED with reasons.
- LLM output is grounded: invoice/PO numbers not literally present in the document are discarded.
- Scanned PDFs: no text layer -> OCR branch (Tesseract) -> same pipeline.
- Out of scope: multi-currency, line-item-level matching, email ingestion, human approval UI.
