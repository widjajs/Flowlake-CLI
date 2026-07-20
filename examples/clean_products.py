"""
Pipeline step: products -> products_clean

The runner calls the function named in pipeline.yaml, passing the input table
as a DataFrame and writing whatever comes back as the output table.
"""

# how the raw feed spells availability -> how we want it displayed
AVAILABILITY_LABELS = {
    "in_stock": "In Stock",
    "pre_order": "Pre-Order",
    "out_of_stock": "Out of Stock",
    "discontinued": "Discontinued",
}

# columns that should never leave the raw table
INTERNAL_COLUMNS = ["Internal ID"]


# drop unusable rows, hide internal columns, and normalize availability
def clean(df):
    # a product with no name or no price is unusable downstream
    df = df.dropna(subset=["Name", "Price"])
    df = df[df["Name"].str.strip() != ""]

    df = df.drop(columns=[c for c in INTERNAL_COLUMNS if c in df.columns])
    df["Availability"] = df["Availability"].map(AVAILABILITY_LABELS).fillna("Unknown")

    return df.reset_index(drop=True)
