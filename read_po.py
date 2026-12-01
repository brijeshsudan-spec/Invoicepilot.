
import pandas as pd
from pathlib import Path

# Locate the project folder
project_folder = Path(__file__).resolve().parent

# Load purchase order database
po_path = project_folder / "purchase_orders.csv"

purchase_orders = pd.read_csv(po_path)


# Function to find a purchase order
def find_purchase_order(po_number):

    # Search for matching PO number
    matched_po = purchase_orders[
        purchase_orders["po_number"] == po_number
    ]

    # Check whether PO exists
    if matched_po.empty:
        return None

    # Convert matching row into dictionary
    return matched_po.iloc[0].to_dict()


# Test the function
if __name__ == "__main__":

    result = find_purchase_order("PO-1001")

    if result:
        print("Purchase Order Found!")
        print(result)

    else:
        print("Purchase Order Not Found!")