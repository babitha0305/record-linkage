"""Prepare the two unzipped extracts in .registers/."""
import hashlib
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(".registers")


def split(number):
    return "A" if hashlib.sha256(number.encode()).digest()[0] < 128 else "B"


def normalizers():
    db = duckdb.connect(config={"threads": 4, "memory_limit": "3GB"})
    db.execute("""
        CREATE MACRO words(s) AS nullif(trim(regexp_replace(
          lower(s), '[^[:alnum:]]+', ' ', 'g')), '');
        CREATE MACRO clean_name(s) AS coalesce(nullif(trim(regexp_replace(
          regexp_replace(words(s), '\\b(limited|ltd|the|cic|charity|trust)\\b', '', 'g'),
          ' +', ' ', 'g')), ''), words(s));
        CREATE MACRO pc(s) AS nullif(upper(regexp_replace(s, '\\s+', '', 'g')), '');
    """)
    return db


def prepare():
    db = normalizers()
    path, = ROOT.glob("BasicCompanyData*.csv")
    db.execute(f"""
        COPY (SELECT row_number() over () AS unique_id, trim("CompanyNumber") AS company,
            clean_name(CompanyName) AS nm, pc("RegAddress.PostCode") AS postcode,
            words("RegAddress.AddressLine1") AS addr
            FROM read_csv('{path.as_posix()}', null_padding=true, parallel=false, all_varchar=true, header=true,
                          delim=',', quote='"', escape='"')
            WHERE CompanyStatus='Active') TO '.registers/active.parquet'
    """)
    fields = ["registered_charity_number", "charity_company_registration_number",
              "charity_name", "charity_contact_postcode", "charity_contact_address1"]
    df = pd.read_csv(ROOT / "publicextract.charity.txt", sep="\t", dtype=str,
                     usecols=fields, keep_default_na=False)
    df["half"] = df.registered_charity_number.map(split)
    df["true_company_number"] = (df.pop(fields[1]).str.strip().str.upper()
                                 .replace("", "0").str.zfill(8))
    df = df[df.true_company_number != "00000000"].copy()
    df["unique_id"] = df.index
    for half in ("A", "B"):
        part = df[df.half == half]
        part[["unique_id", "true_company_number"]].to_parquet(
            ROOT / f"key{half}.parquet", index=False)
        db.execute(f"""
            COPY (SELECT unique_id, clean_name(charity_name) AS nm,
                pc(charity_contact_postcode) AS postcode, words(charity_contact_address1) AS addr
                FROM part) TO '.registers/left{half}.parquet'
        """)


if __name__ == "__main__":
    prepare()
