
import pandas as pd
import json

# Step 1: Read CSV file
df = pd.read_csv("purchase_orders.csv")

# Step 2: Convert DataFrame into list of dictionaries
po_records = df.to_dict(orient="records")

# Step 3: Save records as JSON
with open("purchase_orders.json", "w") as file:
    json.dump(po_records, file, indent=4)

print("Purchase Orders successfully converted to JSON!")

print("\nConverted data:")
print(json.dumps(po_records, indent=4))
