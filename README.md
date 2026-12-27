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

The historical-figures benchmark uses one dataset for development and evaluation.
The [register project](#linking-charities-to-companies-house) below has a separate held-out test.

- **The noise is synthetic.** Real errors are less regular than injected ones.
- **The cleaning rules were designed by reading this dataset's errors.** For this benchmark,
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

`PYTHONPATH=src pytest -q` (including date validation including dates before 1677, title and nickname
cleaning, exact-match baseline, scoring, truth labelling and register checks). CI runs the tests and the historical-figures pipeline.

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
   `240e55d` freezes the model and threshold before the original test. **B was evaluated three times.**
   The first run saved aggregates. A replay of the unchanged model recovered the errors
   and reproduced both counts at 0.50. The third run tested the frozen group rules below.
   The original threshold sweep is unchanged.
   Pair counts every accepted candidate.
   Top keeps the highest score per record, breaking ties by company number.

### Held-out results

Exact cleaned name found **89.49%** of true links against **76.98%** for Splink pairs.
It had the highest F1. Splink returned 98 wrong pairs against 473 for name alone,
but also found 1,947 fewer correct pairs. Adding postcode to the exact baseline
gave similar precision to Splink and missed another 674 true links.

| Method | Precision | Recall | Recall with active target | F1 |
|---|---:|---:|---:|---:|
| Exact cleaned name | 96.71% | 89.49% | 95.53% | 0.9296 |
| Exact cleaned name and postcode | 99.29% | 72.64% | 77.54% | 0.8390 |
| Splink pairs at 0.50 | 99.19% | 76.98% | 82.17% | 0.8668 |
| Splink top at 0.50 | 99.31% | 76.76% | 81.94% | 0.8659 |

Both untuned baselines search all active companies and count every exact pair.
Missing fields cannot match. Compare them with the pair row. Overall recall uses
15,553 charity records. Active-target recall uses 14,570, giving 11,972 / 14,570
for Splink pairs. [Comparison counts and scores](results/registers/comparison.csv).

#### Original threshold sweep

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

### Review of all 83 wrong top matches

All 83 selected companies had the charity's exact cleaned name. In 67 cases the postcode also matched.
For 43, the recorded company number was absent from the active list.
For 34, two companies shared that cleaned name. The recorded company also passed the threshold in 33.
For the remaining six, the recorded company had a different cleaned name.
These are disagreements with the register. The fields alone cannot establish whether a number is stale.

### Hard cases on A (development only)

Of 14,585 A records with an active target, 1,022 had a shared or different cleaned
name. **Different** means the charity and its recorded company have different names.
**Shared** means their names agree but at least two active companies have that name.
Different takes precedence so each record counts once. Both names must be present.

| Cases | Records | Method | Correct / predicted pairs | Precision | Recall | F1 |
|---|---:|---|---:|---:|---:|---:|
| All hard cases | 1,022 | Exact cleaned name | 368 / 800 | 46.00% | 36.01% | 0.4040 |
| All hard cases | 1,022 | Splink | 311 / 371 | 83.83% | 30.43% | 0.4465 |
| Shared | 368 | Exact cleaned name | 368 / 767 | 47.98% | 100.00% | 0.6485 |
| Shared | 368 | Splink | 309 / 356 | 86.80% | 83.97% | 0.8536 |
| Different | 654 | Exact cleaned name | 0 / 33 | 0.00% | 0.00% | 0.0000 |
| Different | 654 | Splink | 2 / 15 | 13.33% | 0.31% | 0.0060 |

Splink's advantage was filtering ambiguous matches. On shared names it cut false
pairs from 399 to 47, losing 59 correct pairs. Exact matching returns every company
with that name, which guarantees full recall in this group. For different names,
exact matching cannot recover the recorded company and Splink found only two.

This compares all accepted pairs from the original two-block model at 0.50 with
exact name across the full active register. The answer key defines the groups
for evaluation only. A was also used for training and threshold selection.
Reproduce [these scores](results/registers/A_hard.csv) from the prepared files
with `PYTHONPATH=src python -m rlink_registers.hard_cases`.

### Adding an exact-name block on A

After seeing the original results, I added an alternative that also admits exact cleaned
names across postcodes, including missing postcodes. On A this added 2,441 candidates
and recovered 1,990 true links before scoring. Blocking recall rose from **80.15% to
92.91%**. After refitting on A, top-match recall at 0.50 rose from 76.44% to 87.62%,
while precision fell from 99.41% to 96.95%. These are [development results](results/registers/A_name.csv).
The third evaluation below includes this model at 0.50.

### Matching by observable name counts

**On B, the final rules recovered 446 links where no company had the exact
cleaned name.** For ambiguous names they found 49 more correct links than the
cascade, at the cost of 45 wrong suggestions. For automatic acceptance the cascade
was more precise. For a review queue the extra coverage may be worth the cost.

[Group definitions](src/rlink_registers/groups.py) count exact cleaned names in
the full active register before joining the answer key. Easy means one company,
Ambiguous means two or more, and Name differs means none (including missing names).
Unlike the earlier retrospective error groups, these include every labelled charity,
even when its recorded company is absent. Each method proposes at most one company.
Recall includes abstentions. A dash means precision is undefined because there were no proposals.

The cascade takes a unique exact name and postcode match, then a unique exact name,
then abstains. Splink uses the three blocks above and its A-selected 0.50 threshold.
The final rules reuse those candidates and replace the probability ranking on hard cases.
Their scores are weighted similarities and can exceed one.

#### Development on A

| Group | Method | Correct / proposed | Precision | Recall | F1 |
|---|---|---:|---:|---:|---:|
| Easy (13,692) | Cascade | 13,563 / 13,692 | 99.06% | 99.06% | 99.06% |
| Easy (13,692) | Splink + name block | 13,563 / 13,692 | 99.06% | 99.06% | 99.06% |
| Easy (13,692) | Final rules | 13,563 / 13,692 | 99.06% | 99.06% | 99.06% |
| Ambiguous (374) | Cascade | 256 / 257 | 99.61% | 68.45% | 81.14% |
| Ambiguous (374) | Splink + name block | 78 / 374 | 20.86% | 20.86% | 20.86% |
| Ambiguous (374) | Final rules | 319 / 374 | 85.29% | 85.29% | 85.29% |
| Name differs (1,527) | Cascade | 0 / 0 | ? | 0.00% | 0.00% |
| Name differs (1,527) | Splink + name block | 21 / 26 | 80.77% | 1.38% | 2.70% |
| Name differs (1,527) | Final rules | 463 / 539 | 85.90% | 30.32% | 44.82% |

- **Easy.** Keep the sole exact name match. All three methods agreed on the counts.
- **Ambiguous.** Keep exact names, prefer the same postcode and break ties by the
  smallest company number. This also chooses a company if no postcode agrees.
  The tie-break is arbitrary. Splink often ranked postcode disagreements higher.
  Prioritising postcode raised F1 from 20.86% to 85.29%. Adding first-line address
  similarity reduced it to 83.91%, so the final score uses name similarity plus
  0.15 for postcode agreement, with a minimum of 1.00.
- **Name differs.** Keep candidates with the same first word or Jaro-Winkler name
  similarity of at least 0.65. Name similarity plus 0.15 for postcode agreement
  gave 44.20% F1. Adding 0.08 times first-line address similarity gave 44.35%.
  Adding 0.25 times the Dice overlap of distinct name words gave 44.82%.
  The minimum score is 1.11. A first-word bonus reduced F1 to 44.62% and expanding
  abbreviations left it unchanged. Neither was retained. I stopped there without
  adding town or second address lines.

[Trial log](results/registers/A_trials.csv) and [A metrics](results/registers/A_groups.csv).
For each variant I maximised group F1 over 0.65 to 1.54 in steps of 0.01,
preferring the higher threshold on ties. Commit `1a95a3b` froze the rules and
[thresholds](results/registers/group_policy.json) before the final run.

#### Final comparison on B (27 December 2026 extracts)

**B was evaluated three times.** This was one run of the frozen group comparison
after the original evaluation and its audit replay. Earlier B errors had informed
the project, so these results have weaker independence than a new monthly release.

| Group | Method | Correct / proposed | Precision | Recall | F1 |
|---|---|---:|---:|---:|---:|
| Easy (13,754) | Cascade | 13,612 / 13,754 | 98.97% | 98.97% | 98.97% |
| Easy (13,754) | Splink + name block | 13,612 / 13,754 | 98.97% | 98.97% | 98.97% |
| Easy (13,754) | Final rules | 13,612 / 13,754 | 98.97% | 98.97% | 98.97% |
| Ambiguous (308) | Cascade | 214 / 214 | 100.00% | 69.48% | 81.99% |
| Ambiguous (308) | Splink + name block | 55 / 308 | 17.86% | 17.86% | 17.86% |
| Ambiguous (308) | Final rules | 263 / 308 | 85.39% | 85.39% | 85.39% |
| Name differs (1,491) | Cascade | 0 / 0 | ? | 0.00% | 0.00% |
| Name differs (1,491) | Splink + name block | 11 / 12 | 91.67% | 0.74% | 1.46% |
| Name differs (1,491) | Final rules | 446 / 508 | 87.80% | 29.91% | 44.62% |

[Full B metrics](results/registers/B_groups.csv). The main remaining weakness is
recall when names differ. The final rules missed 1,045 of 1,491 records in this
group. They still require a geographical block, and some recorded companies
are outside the active register.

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
# Optional frozen replay for the comparison and local error review
python -m rlink_registers.audit
# Separate development files, leaving the frozen results intact
python -m rlink_registers.pipeline A --name-block
# Development selects the rules. B reads the saved thresholds.
python -m rlink_registers.groups A
python -m rlink_registers.groups B
```

[Development metrics](results/registers/A.csv) and [held-out metrics](results/registers/B.csv)
include unrounded values. The register run is separate from the small benchmark in CI.
