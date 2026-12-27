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
