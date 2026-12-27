import pytest

from rlink_registers.prepare import normalizers


@pytest.fixture(scope="module")
def db():
    with normalizers() as connection:
        yield connection


def test_noise_and_punctuation(db):
    assert db.execute("SELECT clean_name('The North-East Charity Trust Ltd.')").fetchone()[0] == "north east"


def test_whole_words(db):
    assert db.execute("SELECT clean_name('Theatre Trustworthy CIC Limited')").fetchone()[0] == "theatre trustworthy"


def test_postcode(db):
    assert db.execute("SELECT pc(' sw1a  1aa ')").fetchone()[0] == "SW1A1AA"


def test_blanks_do_not_match(db):
    assert db.execute("SELECT pc('  '), clean_name('...')").fetchone() == (None, None)


def test_expanded_block_keeps_frozen_test_separate():
    from rlink_registers.pipeline import run

    with pytest.raises(ValueError, match="development-only"):
        run("B", name_block=True)


def test_name_block_recovers_missing_postcode_without_duplicates():
    import duckdb
    from rlink_registers.pipeline import fit

    with duckdb.connect() as conn:
        conn.execute("""
            CREATE TABLE charities AS SELECT 1 unique_id, 'oak' nm, 'oak' firstword,
                'AB1' prefix3, 'AB123' postcode, 'road' addr;
            CREATE TABLE companies AS SELECT * FROM charities UNION ALL
                SELECT 2, 'oak', 'oak', NULL, NULL, 'road';
            CREATE TABLE labels AS SELECT 1 unique_id, 2 target;
        """)
        assert fit(conn)["prior"] == 0
        assert fit(conn, name_block=True)["prior"] == .5


def test_hard_cases_are_disjoint_and_keep_misses():
    import duckdb
    import pandas as pd
    from rlink_registers.hard_cases import compare, select_cases

    with duckdb.connect() as conn:
        conn.execute("""
            CREATE TABLE charities AS SELECT * FROM (VALUES
                (1,'oak'), (2,'oak'), (3,'elm'), (4,'oak'), (5,NULL)
            ) c(unique_id,nm);
            CREATE TABLE labels AS SELECT * FROM (VALUES
                (1,'a'), (2,'c'), (3,'c'), (4,'missing'), (5,'a')
            ) k(unique_id,true_company_number);
            CREATE TABLE active AS SELECT * FROM (VALUES
                (10,'a','oak'), (11,'b','oak'), (12,'c','elm')
            ) t(unique_id,company,nm);
        """)
        select_cases(conn)
        assert conn.execute("SELECT aid,kind FROM hard ORDER BY aid").fetchall() == [
            (1, "shared"), (2, "different")]
        scores = pd.DataFrame(dict(unique_id_l=[1, 2], unique_id_r=[10, 12],
                                   match_probability=[.5, .4]))
        rows = compare(conn, scores, .5).set_index(["cohort", "method"])
        assert rows.loc[("all", "exact"), "predicted"] == 4
        assert rows.loc[("all", "splink"), "recall"] == .5
        assert rows.loc[("different", "splink"), "predicted"] == 0
