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
