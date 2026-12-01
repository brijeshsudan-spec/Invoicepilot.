from validator import validate_invoice
from matching import match_invoice_with_po

sample_data = {
    "invoice_number": "INV-101",
    "vendor": "ABC Technologies",
    "po_number": "PO-1001",
    "subtotal": "250000",
    "tax": "0",
    "total_amount": "250000"
}

invoice = validate_invoice(sample_data)

result = match_invoice_with_po(invoice)

print(result)