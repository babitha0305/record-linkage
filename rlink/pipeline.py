"""End to end run: exact-match baselines, Splink model on raw and on cleaned data, error analysis."""
import json
from pathlib import Path

import pandas as pd

from . import baseline, clean, data, evaluate, model

OUT = Path(__file__).resolve().parents[2] / "results"
THRESH = 0.9


def run_model(df: pd.DataFrame, label: str, n_true: int, all_pairs: int):
    linker = model.train(df)
    pred_sdf = linker.inference.predict()
    pred = evaluate.with_truth(
        pred_sdf.as_pandas_dataframe()[["unique_id_l", "unique_id_r", "match_probability"]], df)
    info = {"candidate_pairs": len(pred), "blocking_recall": pred.is_match.sum() / n_true,
            "reduction_ratio": 1 - len(pred) / all_pairs}
    rows = []
    for t in [0.5, 0.9, 0.99]:
        s = pred[pred.match_probability >= t]
        rows.append({"method": f"{label}, pair prob >= {t}",
                     **evaluate.scores(len(s), int(s.is_match.sum()), n_true)})
    # Group records into people: connected components over pairs above the threshold.
    cl = linker.clustering.cluster_pairwise_predictions_at_threshold(
        pred_sdf, threshold_match_probability=THRESH).as_pandas_dataframe()
    n_pred = int((cl.groupby("cluster_id").size().pipe(lambda n: n * (n - 1) // 2)).sum())
    n_ok = int((cl.groupby(["cluster_id", "cluster"]).size().pipe(lambda n: n * (n - 1) // 2)).sum())
    rows.append({"method": f"{label}, grouped into people (p >= {THRESH})",
                 **evaluate.scores(n_pred, n_ok, n_true)})
    info["people_found"] = int(cl.cluster_id.nunique())
    return pred, info, rows


def sample_pairs(df, pairs):
    d = df.set_index("unique_id")[["first_name", "surname", "dob", "birth_place"]]
    l = d.loc[pairs.unique_id_l].reset_index(drop=True).add_suffix("_l")
    r = d.loc[pairs.unique_id_r].reset_index(drop=True).add_suffix("_r")
    return pd.concat([pairs.reset_index(drop=True)[["match_probability"]], l, r], axis=1)


def main():
    OUT.mkdir(exist_ok=True)
    raw = data.load()
    cln = clean.apply(raw)
    n, n_true = len(raw), data.true_pair_count(raw)
    all_pairs = n * (n - 1) // 2
    summary = {"records": n, "real_people": int(raw.cluster.nunique()), "true_pairs": n_true,
               "all_possible_pairs": all_pairs}

    rows = []
    for name, cols in [("Exact match: first name + surname", ["first_name", "surname"]),
                       ("Exact match: first name + surname + dob", ["first_name", "surname", "dob"])]:
        p = evaluate.with_truth(baseline.exact_pairs(raw, cols), raw)
        rows.append({"method": name, **evaluate.scores(len(p), int(p.is_match.sum()), n_true)})

    _, info_raw, r1 = run_model(raw, "Splink, raw data", n_true, all_pairs)
    pred, info_cln, r2 = run_model(cln, "Splink, cleaned data", n_true, all_pairs)
    summary["raw"], summary["cleaned"] = info_raw, info_cln
    table = pd.DataFrame(rows + r1 + r2)
    table.to_csv(OUT / "metrics.csv", index=False)

    s = pred[pred.match_probability >= THRESH]
    fp = s[~s.is_match]
    sample_pairs(cln, fp.sample(min(20, len(fp)), random_state=1)).to_csv(OUT / "false_positives_sample.csv", index=False)
    fn = pred[pred.is_match & (pred.match_probability < THRESH)]
    summary["cleaned"]["true_pairs_scored_below_threshold"] = int(len(fn))
    sample_pairs(cln, fn.sample(min(20, len(fn)), random_state=1)).to_csv(OUT / "false_negatives_sample.csv", index=False)

    json.dump(summary, open(OUT / "summary.json", "w"), indent=2, default=float)
    pd.set_option("display.width", 220)
    print(json.dumps(summary, indent=2, default=float))
    print(table.round(4).to_string(index=False))


if __name__ == "__main__":
    main()
