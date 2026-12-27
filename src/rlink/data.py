"""Load and lightly standardise the historical-figures benchmark."""
from pathlib import Path
import pandas as pd

DATA = Path(__file__).resolve().parents[2] / "data" / "historical_figures_with_errors_50k.parquet"

KEEP = ["unique_id", "cluster", "first_name", "surname", "dob", "birth_place",
        "postcode_fake", "gender", "occupation"]


def load(path: Path = DATA) -> pd.DataFrame:
    df = pd.read_parquet(path)[KEEP].copy()
    for c in ["first_name", "surname", "birth_place", "postcode_fake", "gender", "occupation"]:
        df[c] = df[c].astype("string").str.strip().str.lower().replace("", pd.NA)
    df["dob"] = df["dob"].astype("string").replace("", pd.NA)
    return df


def true_pair_count(df: pd.DataFrame) -> int:
    """Number of record pairs that belong to the same real person."""
    n = df.groupby("cluster").size()
    return int((n * (n - 1) // 2).sum())
