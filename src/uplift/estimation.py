"""Compare offer months with observed references, preserving zero-purchase cells."""

import numpy as np
import pandas as pd

KEY = ["user_id", "month", "category_id"]
STRATUM = ["segment_id", "month", "category_id"]
CURVE = ["segment_id", "category_id", "rate_pct"]


def campaign_panel(
    monthly: pd.DataFrame, offers: pd.DataFrame, profiles: pd.DataFrame, categories: pd.DataFrame
) -> pd.DataFrame:
    if offers.duplicated(KEY).any():
        raise ValueError("Duplicate client/month/category in the offer log.")
    cohort = offers[["user_id", "month"]].drop_duplicates()
    panel = cohort.merge(categories[["category_id"]], how="cross").merge(
        offers[KEY + ["rate_pct"]], on=KEY, how="left", validate="one_to_one"
    ).merge(
        profiles[["user_id", "segment_id"]], on="user_id", validate="many_to_one"
    )
    actual = monthly.loc[monthly["month"].str.startswith("2025"), KEY + ["spend"]]
    prior = monthly.loc[monthly["month"].str.startswith("2024"), KEY + ["spend"]].copy()
    prior["month"] = "2025" + prior["month"].str.slice(4)
    panel = panel.merge(
        actual.rename(columns={"spend": "current"}), on=KEY, how="left", validate="one_to_one"
    ).merge(
        prior.rename(columns={"spend": "previous"}), on=KEY, how="left", validate="one_to_one"
    )
    panel[["current", "previous"]] = panel[["current", "previous"]].fillna(0)
    panel["change"] = panel["current"] - panel["previous"]
    return panel


def estimate_response(panel: pd.DataFrame, *, min_treated: int = 20, min_clients: int = 15) -> pd.DataFrame:
    references = panel.loc[panel["rate_pct"].isna()].groupby(STRATUM)["change"].agg(
        reference_change="mean", reference_cells="size"
    )
    # The case states random assignment. This comparison uses no-offer cells
    # from observed campaign participants because the eligibility protocol is unavailable.
    paired = panel.loc[panel["rate_pct"].notna()].merge(
        references.loc[references["reference_cells"].ge(10)],
        on=STRATUM, how="inner", validate="many_to_one",
    )
    paired["adjusted_baseline"] = paired["previous"] + paired["reference_change"]
    paired["difference_rub"] = paired["current"] - paired["adjusted_baseline"]
    curve = paired.groupby(CURVE).agg(
        offered_cells=("user_id", "size"),
        offered_clients=("user_id", "nunique"),
        previous=("previous", "mean"),
        current=("current", "mean"),
        adjusted_baseline=("adjusted_baseline", "mean"),
        difference_rub=("difference_rub", "mean"),
    ).reset_index()
    curve = curve.loc[
        curve["offered_cells"].ge(min_treated) & curve["offered_clients"].ge(min_clients)
        & curve["adjusted_baseline"].gt(0) & curve["previous"].gt(0)
    ].copy()
    curve["historical_lift"] = curve["current"] / curve["previous"] - 1
    curve["adjusted_lift"] = curve["difference_rub"] / curve["adjusted_baseline"]
    shrinkage = curve["offered_clients"] / (curve["offered_clients"] + 40)
    curve["scenario_lift"] = (curve["adjusted_lift"] * shrinkage).clip(lower=-1)
    curve["rate_pct"] = curve["rate_pct"].astype(int)
    return curve


def compare_methods(panel: pd.DataFrame) -> dict:
    train = estimate_response(panel.loc[panel["month"].le("2025-06")])
    holdout = estimate_response(panel.loc[panel["month"].gt("2025-06")], min_treated=10, min_clients=8)
    joined = train.merge(holdout, on=CURVE, suffixes=("_train", "_test"), validate="one_to_one")
    comparison = {"overlap": len(joined), "train_combinations": len(train), "test_combinations": len(holdout)}
    for method, estimate in [
        ("zero", np.zeros(len(joined))),
        ("historical", joined["historical_lift_train"]),
        ("adjusted", joined["adjusted_lift_train"]),
        ("shrunk", joined["scenario_lift_train"]),
    ]:
        comparison[method] = (
            float(np.average(abs(estimate - joined["adjusted_lift_test"]), weights=joined["offered_cells_test"]))
            if len(joined) else None
        )
    return comparison
