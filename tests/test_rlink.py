import pandas as pd
from rlink import baseline, clean, data, evaluate


def test_dates_before_1677_are_kept_and_impossible_dates_dropped():
    s = pd.Series(["1630-08-01", "1796-05-82", "1847-13-18", "1000-18-29", None, "1850-02-28"], dtype="string")
    out = clean.clean_dob(s)
    assert out.tolist()[0] == "1630-08-01"
    assert out.tolist()[-1] == "1850-02-28"
    assert out.isna().tolist() == [False, True, True, True, True, False]


def test_titles_become_missing_and_nicknames_are_mapped():
    first = pd.Series(["sir", "tom", "Bob".lower(), "arthur"], dtype="string")
    out = clean.clean_name(first, nicknames=True)
    assert out.isna().tolist() == [True, False, False, False]
    assert out.tolist()[1:] == ["thomas", "robert", "arthur"]


def test_surname_titles_removed_but_surnames_not_mapped():
    sur = pd.Series(["baronet", "bt.", "will"], dtype="string")
    out = clean.clean_name(sur, nicknames=False)
    assert out.tolist()[2] == "will"
    assert out.isna().tolist() == [True, True, False]


def test_exact_pairs_skips_missing_and_counts_each_pair_once():
    df = pd.DataFrame({"unique_id": ["a", "b", "c", "d"],
                       "first_name": ["ann", "ann", "ann", None],
                       "surname": ["x", "x", "y", "x"]})
    p = baseline.exact_pairs(df, ["first_name", "surname"])
    assert p.values.tolist() == [["a", "b"]]


def test_true_pair_count_and_scores():
    df = pd.DataFrame({"cluster": ["q1", "q1", "q1", "q2", "q2", "q3"]})
    assert data.true_pair_count(df) == 4  # 3 pairs in q1, 1 in q2
    s = evaluate.scores(n_pred=5, n_correct=4, n_true=8)
    assert s["precision"] == 0.8 and s["recall"] == 0.5
    assert round(s["f1"], 4) == 0.6154


def test_with_truth_labels_pairs():
    df = pd.DataFrame({"unique_id": ["a", "b", "c"], "cluster": ["q1", "q1", "q2"]})
    pairs = pd.DataFrame({"unique_id_l": ["a", "a"], "unique_id_r": ["b", "c"]})
    assert evaluate.with_truth(pairs, df).is_match.tolist() == [True, False]
