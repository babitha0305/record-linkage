"""Probabilistic (Fellegi-Sunter) record linkage with Splink."""
import pandas as pd
from splink import DuckDBAPI, Linker, SettingsCreator, block_on
import splink.comparison_library as cl

BLOCKS = [
    block_on("surname"),
    block_on("postcode_fake"),
    block_on("dob", "substr(first_name, 1, 1)"),
    block_on("first_name", "birth_place"),
    block_on("first_name", "substr(surname, 1, 2)"),
]


def settings() -> SettingsCreator:
    return SettingsCreator(
        link_type="dedupe_only",
        unique_id_column_name="unique_id",
        blocking_rules_to_generate_predictions=BLOCKS,
        comparisons=[
            cl.NameComparison("first_name"),
            cl.NameComparison("surname"),
            cl.DateOfBirthComparison("dob", input_is_string=True),
            cl.ExactMatch("birth_place").configure(term_frequency_adjustments=True),
            cl.ExactMatch("postcode_fake"),
            cl.ExactMatch("gender"),
            cl.ExactMatch("occupation"),
        ],
        retain_intermediate_calculation_columns=False,
    )


def train(df: pd.DataFrame, seed: int = 1) -> Linker:
    db = DuckDBAPI()
    linker = Linker(db.register(df), settings())
    linker.training.estimate_probability_two_random_records_match(
        [block_on("first_name", "surname")], recall=0.8)
    linker.training.estimate_u_using_random_sampling(max_pairs=2e6, seed=seed)
    linker.training.estimate_parameters_using_expectation_maximisation(block_on("surname", "dob"))
    linker.training.estimate_parameters_using_expectation_maximisation(block_on("first_name", "postcode_fake"))
    return linker
