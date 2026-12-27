"""Pair-level comparison on the development half only."""
import json

import duckdb

from .pipeline import MODEL, OUT, inputs, predict


def select_cases(db):
    # Count names before the model's geographical prefilter.
    db.execute("""
        CREATE TEMP TABLE hard AS
        WITH counts AS (
            SELECT nm, count(*) AS n FROM active
            WHERE nm IN (SELECT nm FROM charities) GROUP BY nm
        )
        SELECT a.unique_id AS aid, t.unique_id AS target, a.nm,
               CASE WHEN a.nm <> t.nm THEN 'different' ELSE 'shared' END AS kind
        FROM charities a JOIN labels k USING(unique_id)
        JOIN active t ON t.company=k.true_company_number
        LEFT JOIN counts c ON c.nm=a.nm
        WHERE a.nm IS NOT NULL AND t.nm IS NOT NULL
          AND (a.nm <> t.nm OR c.n > 1)
    """)


def compare(db, scores, cut):
    db.execute("""CREATE TEMP TABLE predictions AS
        SELECT 'exact' AS method, h.aid, b.unique_id AS bid
        FROM hard h JOIN active b USING(nm)
        UNION ALL
        SELECT 'splink', unique_id_l, unique_id_r FROM scores
        WHERE match_probability >= ?""", [cut])
    return db.execute("""
        WITH totals AS (
            SELECT coalesce(kind,'all') AS cohort, m.method,
                   count(distinct h.aid) AS records, count(p.bid) AS predicted,
                   count(*) FILTER (WHERE p.bid=h.target) AS correct
            FROM hard h CROSS JOIN (VALUES ('exact'), ('splink')) AS m(method)
            LEFT JOIN predictions p ON p.aid=h.aid AND p.method=m.method
            GROUP BY GROUPING SETS ((kind,m.method), (m.method))
        )
        SELECT *, correct/nullif(predicted,0) AS precision, correct/records AS recall,
               2*correct/(records+predicted) AS f1 FROM totals ORDER BY cohort, method
    """).fetchdf()


def main():
    model = json.loads(MODEL.read_text())
    with duckdb.connect(config={"threads": 4, "memory_limit": "3GB"}) as db:
        tables = inputs(db, "A")
        db.execute("""
            CREATE VIEW active AS SELECT * FROM '.registers/active.parquet';
            CREATE VIEW labels AS SELECT * FROM '.registers/keyA.parquet';
        """)
        select_cases(db)
        scores = predict(tables, model)
        result = compare(db, scores, model["cut"])
        result.to_csv(OUT / "A_hard.csv", index=False)
        print(result.to_string(index=False))


if __name__ == "__main__":
    main()
