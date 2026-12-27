"""Pairwise evaluation against the known cluster labels."""
import pandas as pd


def with_truth(pairs: pd.DataFrame, df: pd.DataFrame) -> pd.DataFrame:
    c = df.set_index("unique_id")["cluster"]
    out = pairs.copy()
    out["is_match"] = (out["unique_id_l"].map(c).values == out["unique_id_r"].map(c).values)
    return out


def scores(n_pred: int, n_correct: int, n_true: int) -> dict:
    p = n_correct / n_pred if n_pred else 0.0
    r = n_correct / n_true if n_true else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"predicted": n_pred, "correct": n_correct, "precision": p, "recall": r, "f1": f}
