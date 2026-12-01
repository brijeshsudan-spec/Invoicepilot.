"""Generate demo invoices into ./samples. Run: python make_samples.py

pip install reportlab pymupdf
"""
from pathlib import Path

import pymupdf
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

OUT = Path(__file__).resolve().parent / "samples"
BILL_TO = "Acme Industries Pvt Ltd"


def make_invoice(path, vendor, inv_no, po, items, date="2026-11-20", tax=0):
    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4
    y = h - 60
    c.setFont("Helvetica-Bold", 18)
    c.drawString(50, y, vendor)
    c.setFont("Helvetica", 10)
    y -= 16
    c.drawString(50, y, "12 Industrial Estate, Mumbai, India")
    y -= 40
    c.setFont("Helvetica-Bold", 22)
    c.drawString(50, y, "INVOICE")
    c.setFont("Helvetica", 11)
    y -= 30
    c.drawString(50, y, f"Invoice Number: {inv_no}")
    y -= 16
    c.drawString(50, y, f"Date: {date}")
    if po:
        y -= 16
        c.drawString(50, y, f"PO Number: {po}")
    y -= 16
    c.drawString(50, y, f"Bill To: {BILL_TO}")

    y -= 40
    c.setFont("Helvetica-Bold", 11)
    for x, label in [(50, "Description"), (300, "Qty"), (360, "Unit Price"), (460, "Amount")]:
        c.drawString(x, y, label)
    c.setFont("Helvetica", 11)
    subtotal = 0
    for desc, qty, price in items:
        y -= 18
        amount = qty * price
        subtotal += amount
        c.drawString(50, y, desc)
        c.drawString(300, y, str(qty))
        c.drawString(360, y, f"{price:.2f}")
        c.drawString(460, y, f"{amount:.2f}")

    y -= 40
    c.drawString(360, y, f"Subtotal: {subtotal:.2f}")
    y -= 16
    c.drawString(360, y, f"Tax (GST): {tax:.2f}")
    y -= 20
    c.setFont("Helvetica-Bold", 12)
    c.drawString(360, y, f"Total Amount: {subtotal + tax:.2f}")
    c.save()


def to_scanned(src, dst):
    """Rasterise a PDF into an image-only PDF (no text layer) to force OCR."""
    doc = pymupdf.open(src)
    pix = doc[0].get_pixmap(dpi=150)
    out = pymupdf.open()
    page = out.new_page(width=doc[0].rect.width, height=doc[0].rect.height)
    page.insert_image(page.rect, pixmap=pix)
    out.save(dst)
    doc.close()
    out.close()


SAMPLES = [
    # file, vendor, invoice no, PO, items
    ("01_happy_path.pdf", "ABC Technologies", "INV-101", "PO-1001", [("Laptop", 5, 50000)]),
    ("02_duplicate_of_01.pdf", "ABC Technologies", "INV-101", "PO-1001", [("Laptop", 5, 50000)]),
    ("03a_partial_1_of_2.pdf", "XYZ Supplies", "INV-201", "PO-1002", [("Keyboard", 4, 800)]),
    ("03b_partial_2_of_2.pdf", "XYZ Supplies", "INV-202", "PO-1002", [("Keyboard", 6, 800)]),
    ("03c_overbill_po_closed.pdf", "XYZ Supplies", "INV-203", "PO-1002", [("Keyboard", 1, 800)]),
    ("04_missing_po.pdf", "Global Traders", "INV-301", None, [("Monitor", 4, 12000)]),
    ("05_five_percent_over.pdf", "ABC Technologies", "INV-401", "PO-1003",
     [("Mouse", 20, 500), ("Freight surcharge", 1, 500)]),
    ("06_unknown_vendor.pdf", "Shady Parts Co", "INV-501", "PO-1005", [("USB Cable", 50, 150)]),
    ("07_vendor_name_variant.pdf", "ABC Tech Pvt Ltd", "INV-402", "PO-1003", [("Mouse", 20, 500)]),
]


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for name, vendor, inv, po, items in SAMPLES:
        make_invoice(OUT / name, vendor, inv, po, items)

    # Scanned invoice -> forces the OCR branch
    tmp = OUT / "_tmp.pdf"
    make_invoice(tmp, "XYZ Supplies", "INV-601", "PO-1005", [("USB Cable", 50, 150)])
    to_scanned(tmp, OUT / "08_scanned_image_only.pdf")
    tmp.unlink()

    print(f"Created {len(SAMPLES) + 1} PDFs in {OUT}\n")
    print("Suggested demo order (reset history first):")
    print(" 1. 01_happy_path            -> APPROVED")
    print(" 2. 02_duplicate_of_01       -> REJECTED (duplicate)")
    print(" 3. 03a then 03b             -> both APPROVED (partial billing, PO-1002 closes)")
    print(" 4. 03c_overbill_po_closed   -> REJECTED (PO already fully billed)")
    print(" 5. 04_missing_po            -> MANUAL REVIEW (PO inferred)")
    print(" 6. 05_five_percent_over     -> MANUAL REVIEW (2-10% over)")
    print(" 7. 06_unknown_vendor        -> REJECTED")
    print(" 8. 07_vendor_name_variant   -> MANUAL REVIEW (fuzzy vendor)")
    print(" 9. 08_scanned_image_only    -> OCR branch -> APPROVED")
