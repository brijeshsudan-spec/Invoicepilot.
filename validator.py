from pydantic import BaseModel, Field
from decimal import Decimal
from typing import Optional


class Invoice(BaseModel):

    invoice_number: str = Field(min_length=1)
    vendor: str = Field(min_length=1)

    po_number: Optional[str] = None

    subtotal: Optional[Decimal] = None
    tax: Optional[Decimal] = None

    total_amount: Decimal = Field(gt=0)


def validate_invoice(invoice_data):

    invoice = Invoice.model_validate(invoice_data)

    return invoice


if __name__ == "__main__":

    sample_data = {
        "invoice_number": "INV-101",
        "vendor": "ABC Technologies",
        "po_number": "PO-101",
        "subtotal": "250000",
        "tax": 45000,
        "total_amount": 295000
    }

    try:

        validated_invoice = validate_invoice(sample_data)

        print("\n--- VALIDATED INVOICE ---")

        print(validated_invoice.model_dump())

    except Exception as e:

        print("Validation failed:", e)