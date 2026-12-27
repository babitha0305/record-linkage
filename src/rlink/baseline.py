"""Rule-based baselines: exact match on chosen columns."""
import pandas as pd


def exact_pairs(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    d = df.dropna(subset=cols)[["unique_id"] + cols]
    m = d.merge(d, on=cols, suffixes=("_l", "_r"))
    m = m[m["unique_id_l"] < m["unique_id_r"]]
    return m[["unique_id_l", "unique_id_r"]]
