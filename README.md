# record-linkage

Finding the same person across messy records, and measuring how well it works.

The task: 50,578 records describe 5,156 real people. Names are misspelt or shortened, dates of birth are
wrong or missing, and titles such as "sir" end up in name fields. Which records belong to the same person?
This repo builds a probabilistic matcher, scores it against a known answer key, and reads its mistakes to
improve it.

## Data

`data/historical_figures_with_errors_50k.parquet` comes from the
[splink_datasets](https://github.com/moj-analytical-services/splink_datasets) repository (MIT licence).
Record IDs are Wikidata IDs, so the underlying people are real historical figures. The duplicates and
spelling errors are **artificially added** (the file name says "with errors" and the postcode column is
called `postcode_fake`). So this is a real-names benchmark with synthetic noise. It is not raw
administrative data, and the results below say how well the method handles this noise, not how it would do
on a particular government dataset.

Each record has: first name, surname, date of birth, birth place, fake postcode, gender, occupation.
Missing values are common (date of birth missing in 23%, surname in 9%).

## Method

1. **Blocking.** Comparing every pair would mean 1.28 billion comparisons. Five blocking rules (same surname;
   same postcode; same date of birth and first initial; same first name and birth place; same first name and
   first two letters of surname) cut that to about 1.06 million candidate pairs (a 99.9% reduction).
2. **Scoring.** Splink's Fellegi-Sunter model compares name, date of birth and other fields with graded
   levels (exact, close spelling, different). Match weights are fitted by expectation-maximisation
   **without using the answer key** (the starting match rate assumes 80% of true pairs share a first name and surname). Birth-place matches count for more when the place is rare.
3. **Grouping.** Pairs scoring at least 0.9 are joined into groups, each group being one person.
4. **Evaluation.** Pair-level precision, recall and F1 against the answer key (Wikidata IDs).
5. **Error analysis, then cleaning.** I read the pairs the model got wrong (`results/*_sample.csv`) and
   added cleaning rules in `src/rlink/clean.py`: honorifics and ordinals parsed into name fields
   ("sir", "bt.", "1st") become missing; impossible dates ("1796-05-82", "1847-13-18") become missing;
   a small hand-written nickname list maps "tom" to "thomas" and similar.

## Results

Pairs are scored against 303,961 true pairs. Reproduce with `PYTHONPATH=src python -m rlink.pipeline`
(about 12 seconds; the run is deterministic).

| Method | Pairs predicted | Precision | Recall | F1 |
|---|---|---|---|---|
| Exact match: first name + surname | 243,656 | 36.7% | 29.4% | 0.327 |
| Exact match: first name + surname + dob | 37,852 | 99.7% | 12.4% | 0.221 |
| Splink, raw data, pair prob >= 0.5 | 230,222 | 96.7% | 73.2% | 0.833 |
| Splink, raw data, pair prob >= 0.9 | 206,082 | 99.1% | 67.2% | 0.801 |
| Splink, raw data, pair prob >= 0.99 | 182,190 | 99.8% | 59.8% | 0.748 |
| Splink, raw data, grouped into people (p >= 0.9) | 446,584 | 60.3% | 88.6% | 0.717 |
| Splink, cleaned data, pair prob >= 0.5 | 221,679 | 98.8% | 72.0% | 0.833 |
| Splink, cleaned data, pair prob >= 0.9 | 200,371 | 99.6% | 65.6% | 0.791 |
| Splink, cleaned data, pair prob >= 0.99 | 176,891 | 99.8% | 58.1% | 0.735 |
| Splink, cleaned data, grouped into people (p >= 0.9) | 273,908 | 95.5% | 86.1% | 0.905 |

What this shows:

- **Exact matching is a poor fit.** Matching on first name and surname finds 29% of true pairs and
  is wrong 63% of the time. Adding date of birth makes it precise (99.7%) but it finds only 12%.
- **The probabilistic model is far better**: F1 0.83 at pair level, against 0.33 for the best name rule.
- **Cleaning mattered most when grouping records into people.** On raw data, a few wrong links chained
  different people together (titles like "sir baronet" look identical across unrelated people), so
  grouping precision was 60% (F1 0.72). After cleaning it was 95.5% precision and 86.1% recall (F1 0.905).
  At pair level, cleaning raised precision (99.1% to 99.6% at 0.9) but slightly lowered recall.
- **Blocking caps recall at 81%**: 19% of true pairs share no blocking field (for example, a different
  first name and a missing surname), so no scoring model can recover them.

## Limits

- **The noise is synthetic.** Real errors are less regular than injected ones.
- **The cleaning rules were designed by reading this dataset's errors.** There is no separate test set, so
  the cleaned-data figures are likely optimistic for any other dataset. The nickname list is short and was
  written by hand.
- **The blocking rules were chosen by counting recall against the answer key**, so the 81% is a design
  target set with labels, not an unbiased estimate.
- **The grouping step found 8,953 groups for 5,156 people.** It splits many people into several groups
  (recall 86%), which is the main remaining error. Many missed pairs have no date of birth and a changed or
  misspelt name, or a name field that holds a title instead of a name (see `false_negatives_sample.csv`).
- **Some "false positives" may not be errors.** For example, two records for "irwin bevan", born 1852, are
  labelled as different people, which could be a labelling quirk in the benchmark. I could not check it.
- The 0.9 threshold is a choice. Lower thresholds raise recall and lower precision (see the table).

## Tests

`PYTHONPATH=src pytest -q` (6 tests: date validation including dates before 1677, title and nickname
cleaning, exact-match baseline, scoring and truth labelling). CI runs the tests and the full pipeline.

## Linking charities to Companies House

Can we recover the registered company number from a charity's name and contact details?
On the held-out half, the model returned one company for 12,022 of 15,553 records.
**11,939 were correct, 83 were wrong and 3,531 had no accepted match.**

### Data and split

Both extracts are dated 27 December 2026. I kept 31,146 Charity Commission records
with a company number, excluding blanks and the all-zero placeholder. This includes
removed charities. I kept all 5,182,426 Companies House rows with status `Active`,
across all company categories. The charity field `charity_company_registration_number`
is stored separately as `true_company_number`, padded to eight characters. Neither
registration number is a matching feature.

The first byte of SHA-256 of the registered charity number assigns values below 128
to A (15,593 records) and the rest to B (15,553). Related rows sharing that number
stay together. The unit of evaluation is a charity record. Different charities can
share a company, and both halves search the same companies.

### Method

1. Lowercase names, replace punctuation with spaces and remove whole words
   `limited`, `ltd`, `the`, `cic`, `charity` and `trust` unless that empties the name.
   Uppercase postcodes and remove whitespace. Use the first address line on each side.
2. Splink links charities to companies only. A pair needs the same postcode or
   the same first name word and first three postcode characters.
3. Compare names and addresses with Jaro-Winkler (exact, 0.95, 0.85, lower)
   and postcodes by equality. Estimate the match rate and comparison probabilities
   from labelled candidates in A, adding one count per comparison level.
   Missing comparisons contribute no evidence. A review of A showed some unrelated
   trading and registered names, so I did not add organisation-specific aliases.
4. Choose the threshold with the highest top-match F1 on A (0.50). Commit
   `240e55d` freezes the model and threshold before a single scoring run on B.
   All rows below use those same B scores. Pair counts every accepted candidate.
   Top keeps the highest score per record, breaking ties by company number.

### Held-out results

| Method | Threshold | Predicted | Correct | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|
| pair | 0.00 | 8,330,998 | 12,487 | 0.15% | 80.29% | 0.0030 |
| pair | 0.50 | 12,070 | 11,972 | 99.19% | 76.98% | 0.8668 |
| pair | 0.75 | 12,068 | 11,971 | 99.20% | 76.97% | 0.8668 |
| pair | 0.90 | 12,068 | 11,971 | 99.20% | 76.97% | 0.8668 |
| pair | 0.95 | 12,068 | 11,971 | 99.20% | 76.97% | 0.8668 |
| pair | 0.99 | 11,819 | 11,724 | 99.20% | 75.38% | 0.8566 |
| top | 0.00 | 14,708 | 12,342 | 83.91% | 79.35% | 0.8157 |
| top | 0.50 | 12,022 | 11,939 | 99.31% | 76.76% | 0.8659 |
| top | 0.75 | 12,021 | 11,938 | 99.31% | 76.76% | 0.8659 |
| top | 0.90 | 12,021 | 11,938 | 99.31% | 76.76% | 0.8659 |
| top | 0.95 | 12,021 | 11,938 | 99.31% | 76.76% | 0.8659 |
| top | 0.99 | 11,774 | 11,693 | 99.31% | 75.18% | 0.8558 |

**Blocking recall was 80.29%** (12,487 true links in 8,330,998 candidates).
Of the 3,066 links lost before scoring, 983 had no active company with that number
and 2,083 failed both blocking rules. Among the 14,570 records with an active target,
blocking recall was 85.70%. The table keeps all 15,553 records in the recall denominator.

Contact and registered offices can differ. Shared offices generate many candidates,
and a missing postcode prevents both blocks. The company number may itself be stale.
Precision here measures agreement with that field. These results may not transfer
to charities without a company number. The scores use discrete comparison levels,
so several thresholds return the same predictions.

### Reproduce

Download the charity text ZIP from the [Charity Commission](https://register-of-charities.charitycommission.gov.uk/register/full-register-download)
and the single BasicCompanyData ZIP from [Companies House](https://download.companieshouse.gov.uk/en_output.html).
Extract `publicextract.charity.txt` and one `BasicCompanyData*.csv` into `.registers/`
at the repository root. Later releases will give different results. The CSV reader
pads short rows with nulls. Raw data, keys and intermediate files stay local.

With requirements installed, run from PowerShell on a fresh copy of the extracts.

```powershell
$env:PYTHONPATH = "src"
python -m rlink_registers.prepare
python -m rlink_registers.pipeline A
python -m rlink_registers.pipeline B
```

[Development metrics](results/registers/A.csv) and [held-out metrics](results/registers/B.csv)
include unrounded values. The register run is separate from the small benchmark in CI.
