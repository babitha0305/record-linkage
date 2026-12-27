"""Observable name groups and one suggestion per charity."""
import argparse
import json

import duckdb
import numpy as np
import pandas as pd

from .pipeline import OUT, inputs, predict


def group_and_cascade(db):
    db.execute("""
        CREATE TEMP TABLE groups_by_name AS
        WITH counts AS (
            SELECT a.unique_id AS aid, count(b.unique_id) AS n,
                   count(b.unique_id) FILTER (WHERE a.postcode=b.postcode) AS same_pc,
                   min(b.unique_id) FILTER (WHERE a.postcode=b.postcode) AS local_id,
                   min(b.unique_id) AS only_id
            FROM charities a LEFT JOIN active b ON a.nm=b.nm GROUP BY a.unique_id
        )
        SELECT aid, CASE WHEN n=1 THEN 'Easy' WHEN n>1 THEN 'Ambiguous'
                         ELSE 'Name differs' END AS cohort,
               CASE WHEN same_pc=1 THEN local_id WHEN n=1 THEN only_id END AS baseline
        FROM counts
    """)


def prepare(db, half):
    tables = inputs(db, half, name_block=True)
    db.execute("CREATE VIEW active AS SELECT * FROM '.registers/active.parquet'")
    group_and_cascade(db)
    model = json.loads((OUT / "model_name.json").read_text())
    scores = predict(tables, model, name_block=True)
    db.execute("""CREATE TEMP TABLE candidates AS
        SELECT unique_id_l AS aid, unique_id_r AS bid, match_probability AS prob
        FROM scores""")
    db.execute("""CREATE TEMP TABLE original AS
        SELECT aid, bid FROM candidates JOIN active ON bid=unique_id
        WHERE prob>=? QUALIFY row_number() OVER
        (PARTITION BY aid ORDER BY prob DESC, company)=1""", [model["cut"]])
    # Only non-easy cases need extra features. Keep all exact names and
    # plausible alternatives under either geographical rule.
    db.execute("""CREATE TEMP TABLE features AS
        SELECT c.*, g.cohort, a.nm AS lhs, b.nm AS rhs, b.company,
               coalesce(a.postcode=b.postcode,false) AS pc,
               coalesce(jaro_winkler_similarity(a.addr,b.addr),0) AS address,
               jaro_winkler_similarity(a.nm,b.nm) AS jw
        FROM candidates c JOIN groups_by_name g USING(aid)
        JOIN charities a ON a.unique_id=aid JOIN active b ON b.unique_id=bid
        WHERE g.cohort <> 'Easy' AND (a.nm=b.nm OR
              (g.cohort='Name differs' AND (a.firstword=split_part(b.nm,' ',1)
               OR jaro_winkler_similarity(a.nm,b.nm)>=0.65)))""")
    db.execute(f"""CREATE TEMP TABLE cases AS
        SELECT g.*, o.bid AS original, t.unique_id AS target
        FROM groups_by_name g LEFT JOIN original o USING(aid)
        JOIN '.registers/key{half}.parquet' k ON g.aid=k.unique_id
        LEFT JOIN active t ON k.true_company_number=t.company""")
    return db.table("cases").df().set_index("aid"), db.table("features").df()


def metrics(cases, predictions, method):
    rows = []
    for cohort, group in cases.groupby("cohort"):
        chosen = predictions.reindex(group.index)
        n = int(chosen.notna().sum())
        correct = int((chosen == group.target).sum())
        rows.append(dict(cohort=cohort, method=method, records=len(group),
                         predicted=n, correct=correct, precision=correct/n if n else None,
                         recall=correct/len(group), f1=2*correct/(len(group)+n)))
    return rows


def tokens(name, expand):
    aliases = {"st": "saint", "co": "company", "assn": "association",
               "ctr": "centre", "pcc": "parochial church council"}
    words = name.split()
    if expand:
        words = " ".join(aliases.get(w, w) for w in words).split()
    return set(words)


def similarity(features, stage):
    # Continuous ranking scores, not calibrated probabilities.
    if stage == "postcode":
        return features.jw + .15 * features.pc
    score = features.jw + .15 * features.pc + .08 * features.address
    if stage == "address":
        return score
    left = [tokens(x, stage == "aliases") for x in features.lhs]
    right = [tokens(x, stage == "aliases") for x in features.rhs]
    dice = np.array([2 * len(a & b) / (len(a) + len(b)) for a, b in zip(left, right)])
    score = score + .25 * dice
    if stage == "first":
        score += .04 * (features.lhs.str.split().str[0] == features.rhs.str.split().str[0])
    return score


def rank(features, stage):
    ranked = features.assign(score=similarity(features, stage)).sort_values(
        ["aid", "score", "company"], ascending=[True, False, True])
    best = ranked.drop_duplicates("aid").set_index("aid")
    return best


def search(cases, features):
    rows = []
    for cohort in ("Ambiguous", "Name differs"):
        group = cases[cases.cohort == cohort]
        subset = features[features.cohort == cohort]
        for stage in ("postcode", "address", "words", "first", "aliases"):
            if cohort == "Ambiguous" and stage not in ("postcode", "address"):
                continue  # Exact names have identical tokens.
            best = rank(subset, stage)
            hits = best.bid.eq(group.target.reindex(best.index)).fillna(False)
            trials = []
            for step in range(65, 155):
                mask = best.score >= step / 100
                n = int(mask.sum())
                correct = int((mask & hits).sum())
                trials.append((2*correct/(len(group)+n), step/100, n, correct))
            f1, cut, n, correct = max(trials)
            rows.append(dict(cohort=cohort, stage=stage, cut=cut, predicted=n,
                             correct=correct, f1=f1))
    return pd.DataFrame(rows)


def evaluate_groups(half, cases, features):
    policy = OUT / "group_policy.json"
    if half == "A":
        trials = search(cases, features)
        trials.to_csv(OUT / "A_trials.csv", index=False)
        winners = trials.loc[trials.groupby("cohort").f1.idxmax()]
        rules = {r.cohort: [r.stage, r.cut] for r in winners.itertuples()}
        policy.write_text(json.dumps(rules, indent=2))
    else:
        rules = json.loads(policy.read_text())
    # Easy retains the unique name match. Only hard cases are reranked.
    final = cases.baseline.where(cases.cohort == "Easy").astype("Int64")
    for cohort, (stage, cut) in rules.items():
        best = rank(features[features.cohort == cohort], stage)
        accepted = best[best.score >= cut]
        final.loc[accepted.index] = accepted.bid
    rows = []
    for method, predictions in [("cascade", cases.baseline),
                                ("name_block", cases.original), ("final", final)]:
        rows.extend(metrics(cases, predictions, method))
    result = pd.DataFrame(rows)
    result.to_csv(OUT / f"{half}_groups.csv", index=False)
    print(result.to_string(index=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("half", choices=["A", "B"])
    half = parser.parse_args().half
    with duckdb.connect(config={"threads": 4, "memory_limit": "3GB"}) as connection:
        evaluate_groups(half, *prepare(connection, half))
