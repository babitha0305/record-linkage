"""Cleaning rules found by reading the model's misses (see README, error analysis)."""
import datetime

import pandas as pd

# Small hand-written nickname map. Only unambiguous, common forms.
NICKNAMES = {
    "tom": "thomas", "tommy": "thomas", "bob": "robert", "bobby": "robert", "rob": "robert",
    "bill": "william", "billy": "william", "will": "william", "willie": "william",
    "fred": "frederick", "freddie": "frederick", "ed": "edward", "eddie": "edward", "ned": "edward",
    "jim": "james", "jimmy": "james", "harry": "henry", "hal": "henry", "dick": "richard",
    "rick": "richard", "jack": "john", "johnny": "john", "joe": "joseph", "mike": "michael",
    "dave": "david", "steve": "stephen", "tony": "anthony", "charlie": "charles", "chas": "charles",
    "peggy": "margaret", "meg": "margaret", "maggie": "margaret", "kate": "catherine",
    "katie": "catherine", "liz": "elizabeth", "betty": "elizabeth", "polly": "mary",
    "nick": "nicholas", "sam": "samuel", "ben": "benjamin", "alex": "alexander", "andy": "andrew",
    "geoff": "geoffrey", "jeff": "jeffrey", "phil": "philip", "pat": "patrick", "walt": "walter",
}

# Honorifics, ordinals and suffixes that were parsed into the name fields.
TITLE_TOKENS = {
    "sir", "dr", "dr.", "lord", "lady", "baron", "baronet", "bt", "bt.", "bart", "bart.", "mr",
    "mrs", "miss", "rev", "rev.", "hon", "hon.", "esq", "esq.", "1st", "2nd", "3rd", "4th", "5th",
    "6th", "7th", "8th", "9th", "10th", "earl", "duke", "viscount", "marquess", "count",
}


def clean_name(s: pd.Series, nicknames: bool) -> pd.Series:
    s = s.where(~s.isin(TITLE_TOKENS), pd.NA)
    if nicknames:
        s = s.replace(NICKNAMES)
    return s


def _valid_date(v) -> bool:
    if v is None or v is pd.NA:
        return False
    try:
        y, m, d = (int(x) for x in str(v).split("-"))
        datetime.date(y, m, d)
    except (ValueError, TypeError):
        return False
    return 1000 <= y <= 2000


def clean_dob(s: pd.Series) -> pd.Series:
    """Keep only dates that exist and fall in a plausible range; others become missing.

    Uses datetime.date, not pandas Timestamps, because Timestamps cannot hold dates before 1677.
    """
    ok = {v: _valid_date(v) for v in s.dropna().unique()}
    return s.where(s.map(ok).eq(True), pd.NA)


def apply(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["first_name"] = clean_name(out["first_name"], nicknames=True)
    out["surname"] = clean_name(out["surname"], nicknames=False)
    out["dob"] = clean_dob(out["dob"])
    return out
