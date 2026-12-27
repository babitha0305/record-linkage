"""Post-hoc audit. Only aggregate results leave .registers/."""
import json

import duckdb
import pandas as pd

from .pipeline import MODEL, OUT, inputs, predict


def audit():
    db = duckdb.connect(config={"threads": 4, "memory_limit": "3GB"})
    tables = inputs(db, "B")
    model = json.loads(MODEL.read_text())
    scores = predict(tables, model)
    db.execute("""
        CREATE VIEW active AS SELECT * FROM '.registers/active.parquet';
        CREATE TABLE truth AS SELECT a.*, k.true_company_number, t.unique_id AS target
        FROM charities a JOIN '.registers/keyB.parquet' k USING(unique_id)
        LEFT JOIN active t ON t.company=k.true_company_number;
    """)
    total, available = db.execute("SELECT count(*),count(target) FROM truth").fetchone()
    db.execute("""CREATE TABLE accepted AS
        SELECT unique_id_l, unique_id_r, match_probability, company
        FROM scores JOIN active ON unique_id_r=unique_id WHERE match_probability>=?
    """, [model["cut"]])
    db.execute("""CREATE TABLE ranked AS
        SELECT *, row_number() OVER (PARTITION BY unique_id_l
            ORDER BY match_probability DESC, company) AS rn FROM accepted""")
    rows = []
    for method, query in [
        ("name", "SELECT a.unique_id, b.company FROM truth a JOIN active b USING(nm)"),
        ("name_postcode", "SELECT a.unique_id, b.company FROM truth a JOIN active b USING(nm, postcode)"),
        ("pair", "SELECT unique_id_l, company FROM ranked"),
        ("top", "SELECT unique_id_l, company FROM ranked WHERE rn=1"),
    ]:
        n, hits = db.execute(f"""SELECT count(*), count(*) FILTER (WHERE company=true_company_number)
            FROM ({query}) p(id,company) JOIN truth ON id=unique_id""").fetchone()
        rows.append(dict(method=method, predicted=n, correct=hits, precision=hits/n,
                         recall=hits/total, active_recall=hits/available, f1=2*hits/(total+n)))
    metrics = pd.DataFrame(rows)
    frozen = pd.read_csv(OUT / "B.csv")
    for r in metrics.iloc[-2:].itertuples():
        old = frozen[(frozen["mode"] == r.method) & (frozen.threshold == model["cut"])].iloc[0]
        assert (r.predicted, r.correct) == (old.predicted, old.correct)
    metrics.to_csv(OUT / "comparison.csv", index=False)
    print(metrics.to_string(index=False))
    errors = db.execute("""SELECT a.unique_id, a.nm AS charity, b.nm AS chosen, t.nm AS expected,
            a.postcode=b.postcode AS pc, a.addr=b.addr AS address,
            t.unique_id IS NOT NULL AS available,
            EXISTS (SELECT 1 FROM accepted x WHERE x.unique_id_l=a.unique_id
                AND x.unique_id_r=a.target) AS target_accepted
        FROM ranked r JOIN truth a ON r.unique_id_l=a.unique_id
        JOIN active b ON b.unique_id=r.unique_id_r
        LEFT JOIN active t ON t.unique_id=a.target
        WHERE rn=1 AND r.company<>a.true_company_number ORDER BY a.unique_id""").fetchdf()
    errors.to_csv(".registers/errors.csv", index=False)


if __name__ == "__main__":
    audit()
