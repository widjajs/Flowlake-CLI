"""
Pipeline step: products_enriched -> restock_list

The runner calls the function named in pipeline.yaml, passing the input table
as a DataFrame and writing whatever comes back as the output table.
"""

# a discontinued product is never worth restocking
SKIP_AVAILABILITY = ["Discontinued"]

# only the columns someone placing an order needs
REPORT_COLUMNS = ["Name", "Brand", "Category", "Stock", "Price", "PriceTier", "Availability"]


# keep low-stock products still worth carrying, most urgent first
def restock(df):
    df = df[(df["StockLevel"] == "Low") & (~df["Availability"].isin(SKIP_AVAILABILITY))]
    df = df[[c for c in REPORT_COLUMNS if c in df.columns]]

    return df.sort_values("Stock").reset_index(drop=True)
