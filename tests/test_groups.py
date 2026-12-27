import duckdb
import pytest

from rlink_registers.groups import group_and_cascade


@pytest.fixture
def decisions():
    with duckdb.connect() as db:
        db.execute("""
            CREATE TABLE active AS SELECT * FROM (VALUES
                (10,'oak','A'), (11,'oak','B'), (12,'oak','B'),
                (13,'ash','C'), (14,NULL,NULL)
            ) t(unique_id,nm,postcode);
            CREATE TABLE charities AS SELECT * FROM (VALUES
                (1,'ash','X'), (2,'oak','A'), (3,'oak','B'), (4,'oak',NULL),
                (5,'elm','C'), (6,NULL,NULL)
            ) t(unique_id,nm,postcode)
        """)
        group_and_cascade(db)
        return {i: (g, b) for i, g, b in db.execute("SELECT * FROM groups_by_name").fetchall()}


def test_unique_name_ignores_postcode_mismatch(decisions):
    assert decisions[1] == ("Easy", 13)


def test_ambiguous_requires_one_local_company(decisions):
    assert decisions[2] == ("Ambiguous", 10)
    assert decisions[3] == decisions[4] == ("Ambiguous", None)


def test_no_exact_name_including_missing(decisions):
    assert decisions[5] == decisions[6] == ("Name differs", None)
