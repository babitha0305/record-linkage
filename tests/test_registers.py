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
