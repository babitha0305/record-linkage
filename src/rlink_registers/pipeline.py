"""Fit on A and evaluate the frozen model on B in separate invocations."""
import argparse
import json
from pathlib import Path

import duckdb
import pandas as pd
import splink.comparison_library as cl
from splink import DuckDBAPI, Linker, SettingsCreator, block_on

OUT = Path("results/registers")
MODEL = OUT / "model.json"
CUTS = [0, .5, .75, .9, .95, .99]


def inputs(db, half, name_block=False):
    # Reduce the right table without discarding any possible blocking hit.
    fields = """unique_id, nm, postcode, addr, split_part(nm,' ',1) AS firstword,
                left(postcode,3) AS prefix3"""
    db.execute(f"CREATE TABLE charities AS SELECT {fields} FROM '.registers/left{half}.parquet'")
    extra = "OR nm IN (SELECT nm FROM charities)" if name_block else ""
    db.execute(f"""CREATE TABLE companies AS
        SELECT * FROM (SELECT {fields} FROM '.registers/active.parquet')
        WHERE postcode IN (SELECT postcode FROM charities)
           OR (firstword || ' ' || prefix3) IN (SELECT firstword || ' ' || prefix3 FROM charities) {extra}""")
    return [db.table(t).df() for t in ("charities", "companies")]


def predict(tables, model, name_block=False):
    comparisons = [cl.JaroWinklerAtThresholds("nm", [.95, .85]),
                   cl.ExactMatch("postcode"),
                   cl.JaroWinklerAtThresholds("addr", [.95, .85])]
    for comp, params in zip(comparisons, model.get("params", [])):
        comp.configure(**params)
    blocks = [block_on("postcode"), block_on("firstword", "prefix3")]
    if name_block:
        blocks.append(block_on("nm"))
    settings = SettingsCreator(
        link_type="link_only", comparisons=comparisons,
        probability_two_random_records_match=model.get("prior", .01),
        blocking_rules_to_generate_predictions=blocks,
        retain_matching_columns=False, retain_intermediate_calculation_columns=True)
    engine = duckdb.connect(config={"threads": 4, "memory_limit": "3GB"})
    api = DuckDBAPI(engine)
    frames = [api.register(t, dataset_display_name=n, table_name=n)
              for t, n in zip(tables, ("charities", "companies"))]
    linker = Linker(frames, settings)
    result = linker.inference.predict()
    return engine.execute(f"""SELECT unique_id_l, unique_id_r, match_probability
        FROM {result.physical_name} WHERE source_dataset_l='charities'""").fetchdf()


def fit(db, name_block=False):
    # Compute comparison levels on A only, using the same union as Splink.
    # Exact names imply equal first words. Include missing postcodes here.
    extra = """UNION ALL
        SELECT a.unique_id, b.unique_id FROM charities a JOIN companies b USING(nm)
        WHERE (a.prefix3=b.prefix3) IS NOT TRUE""" if name_block else ""
    db.execute(f"""
        CREATE TEMP TABLE training AS
        WITH candidates AS (
            SELECT a.unique_id AS aid, b.unique_id AS bid
            FROM charities a JOIN companies b USING(postcode)
            UNION ALL
            SELECT a.unique_id, b.unique_id
            FROM charities a JOIN companies b USING(firstword, prefix3)
            WHERE a.postcode <> b.postcode
            {extra}
        )
        SELECT coalesce(bid=target,false) AS correct,
               a.postcode=b.postcode AS pc,
               jaro_winkler_similarity(a.nm,b.nm) AS nm,
               jaro_winkler_similarity(a.addr,b.addr) AS addr
        FROM candidates JOIN labels ON aid=labels.unique_id
        JOIN charities a ON aid=a.unique_id JOIN companies b ON bid=b.unique_id
    """)
    params = []
    for field in ("nm", "pc", "addr"):
        expr = "pc::int" if field == "pc" else f"""CASE
            WHEN {field}=1 THEN 3 WHEN {field}>=.95 THEN 2
            WHEN {field}>=.85 THEN 1 ELSE 0 END"""
        counts = db.execute(f"""SELECT correct, {expr}, count(*)
            FROM training WHERE {field} IS NOT NULL GROUP BY 1,2""").fetchall()
        param = {}
        for key, label in [("m_probabilities", True), ("u_probabilities", False)]:
            bins = [1] * (2 if field == "pc" else 4)
            for match, level, n in counts:
                if match == label:
                    bins[-1-level] += n
            param[key] = [v / sum(bins) for v in bins]
        params.append(param)
    prior = db.execute("SELECT avg(correct::int) FROM training").fetchone()[0]
    db.execute("DROP TABLE training")
    return {"prior": prior, "params": params}


def evaluate(pairs, total):
    ranked = pairs.sort_values(["match_probability", "company"], ascending=[False, True])
    rows = []
    for mode, data in [("pair", ranked), ("top", ranked.drop_duplicates("unique_id_l"))]:
        for cut in CUTS:
            accepted = data[data.match_probability >= cut]
            n, hits = len(accepted), int(accepted.correct.sum())
            rows.append(dict(mode=mode, threshold=cut, predicted=n, correct=hits,
                             precision=hits / n if n else 0, recall=hits / total,
                             f1=2 * hits / (total + n)))
    return pd.DataFrame(rows)


def run(half, name_block=False):
    if name_block and half != "A":
        raise ValueError("The expanded block is development-only for this release.")
    stem = "A_name" if name_block else half
    model_file = OUT / "model_name.json" if name_block else MODEL
    OUT.mkdir(exist_ok=True)
    db = duckdb.connect(config={"threads": 4, "memory_limit": "3GB"})
    tables = inputs(db, half, name_block)
    model = {} if half == "A" else json.loads(MODEL.read_text())
    db.execute(f"""CREATE TABLE labels AS SELECT k.*, c.unique_id AS target
        FROM '.registers/key{half}.parquet' k LEFT JOIN '.registers/active.parquet' c
        ON true_company_number=company""")

    def labelled(scores):
        return db.execute("""SELECT s.*, c.company, c.company=l.true_company_number AS correct
            FROM scores s JOIN labels l ON s.unique_id_l=l.unique_id
            JOIN '.registers/active.parquet' c ON s.unique_id_r=c.unique_id""").fetchdf()

    if half == "A":
        model = fit(db, name_block)
    scores = predict(tables, model, name_block)
    pairs = labelled(scores)
    total, available = db.execute("SELECT count(*), count(target) FROM labels").fetchone()
    assert total == len(tables[0]) and len(pairs) == len(scores)
    metrics = evaluate(pairs, total)
    if half == "A":
        top = metrics[metrics["mode"] == "top"]
        model["cut"] = float(top.loc[top.f1.idxmax(), "threshold"])
        model_file.write_text(json.dumps(model, indent=2))
    blocked = int(pairs.correct.sum())
    summary = dict(records=total, active_targets=available, candidates=len(pairs),
                   blocked_true=blocked, blocking_recall=blocked / total,
                   conditional_blocking_recall=blocked / available, cut=model["cut"])
    (OUT / f"{stem}.json").write_text(json.dumps(summary, indent=2))
    metrics.to_csv(OUT / f"{stem}.csv", index=False)
    print(summary)
    print(metrics.to_string(index=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("half", choices=["A", "B"])
    parser.add_argument("--name-block", action="store_true")
    args = parser.parse_args()
    run(args.half, args.name_block)
