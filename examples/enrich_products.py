"""
Pipeline step: products_clean -> products_enriched

The runner calls the function named in pipeline.yaml, passing the input table
as a DataFrame and writing whatever comes back as the output table.
"""

import pandas as pd

# price boundaries -> tier label; right=False so each bound is exclusive
PRICE_BINS = [float("-inf"), 150, 400, float("inf")]
PRICE_LABELS = ["Budget", "Standard", "Premium"]

# at or below this many units a product is worth flagging for reorder
LOW_STOCK = 100


# add the PriceTier and StockLevel columns the raw feed doesn't carry
def enrich(df):
    df = df.copy()

    # astype(str) keeps the schema a plain string instead of a pandas category
    df["PriceTier"] = pd.cut(
        df["Price"], bins=PRICE_BINS, labels=PRICE_LABELS, right=False
    ).astype(str)

    df["StockLevel"] = pd.Series("Healthy", index=df.index).where(
        df["Stock"] > LOW_STOCK, "Low"
    )
    return df
