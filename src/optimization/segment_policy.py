"""Choose a shared policy for each behavioral segment within the official budget."""

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp


def build_candidates(
    annual: pd.Series, profiles: pd.DataFrame, curve: pd.DataFrame, categories: pd.DataFrame,
    *, horizon: int,
) -> pd.DataFrame:
    segment_sizes = profiles.groupby("segment_id")["user_id"].size().rename("clients")
    base = annual.reset_index().merge(
        profiles[["user_id", "segment_id"]], on="user_id", validate="many_to_one"
    ).groupby(["segment_id", "category_id"])["annual_spend"].sum().mul(horizon / 12)
    candidates = curve.merge(base.rename("quarter_base"), on=["segment_id", "category_id"]).merge(
        categories[["category_id", "name", "m_c", "r_max_pct"]], on="category_id", validate="many_to_one"
    ).merge(segment_sizes, on="segment_id", validate="many_to_one")
    candidates = candidates.loc[candidates["rate_pct"].le(candidates["r_max_pct"])].copy()
    rate = candidates["rate_pct"] / 100
    candidates["nominal_cost"] = candidates["quarter_base"] * rate
    candidates["incremental_turnover"] = candidates["quarter_base"] * candidates["scenario_lift"]
    candidates["expected_payout"] = (candidates["quarter_base"] + candidates["incremental_turnover"]) * rate
    candidates["incremental_margin"] = candidates["incremental_turnover"] * candidates["m_c"]
    return candidates.sort_values(["segment_id", "category_id", "rate_pct"], ignore_index=True)


def choose_policy(
    candidates: pd.DataFrame, *, budget: float, max_categories: int, min_offers: int, weight: float,
) -> pd.DataFrame:
    """Maximize bank revenue less the given weight of expected cashback payouts."""
    objective = candidates["incremental_margin"] - weight * candidates["expected_payout"]
    if min_offers == 0:
        # With only upper bounds, zero or negative contributions are never needed.
        positive = objective.gt(0)
        candidates = candidates.loc[positive]
        objective = objective.loc[positive]
        if candidates.empty:
            return candidates.assign(objective_value=objective)
    if candidates.empty:
        raise ValueError("No offer rates have adequate campaign history.")
    by_segment = pd.get_dummies(candidates["segment_id"], dtype=float).to_numpy().T
    pairs = candidates["segment_id"] + "/" + candidates["category_id"].astype(str)
    by_pair = pd.get_dummies(pairs, dtype=float).to_numpy().T
    rows = np.vstack([candidates["nominal_cost"] / budget, candidates["clients"], by_segment, by_pair])
    lower = np.r_[-np.inf, min_offers, np.full(len(by_segment) + len(by_pair), -np.inf)]
    upper = np.r_[1.0, np.inf, np.full(len(by_segment), max_categories), np.ones(len(by_pair))]
    result = milp(
        -objective.to_numpy(),
        integrality=np.ones(len(candidates)),
        bounds=Bounds(0, 1),
        constraints=LinearConstraint(rows, lower, upper),
        options={"mip_rel_gap": 0.0},
    )
    if not result.success:
        raise ValueError(f"Could not choose a valid segment policy: {result.message}")
    selected = candidates.loc[result.x > 0.5].copy()
    selected["objective_value"] = objective.loc[selected.index]
    if selected["nominal_cost"].sum() > budget * (1 + 1e-9):
        raise ValueError("Selected policy exceeds the official budget.")
    return selected


def expand_policy(policy: pd.DataFrame, profiles: pd.DataFrame, *, max_categories: int) -> pd.DataFrame:
    submission = profiles[["user_id", "segment_id"]].merge(
        policy[["segment_id", "category_id", "rate_pct"]], on="segment_id"
    )[["user_id", "category_id", "rate_pct"]]
    if submission.duplicated(["user_id", "category_id"]).any():
        raise ValueError("Policy contains duplicate client/category pairs.")
    if submission.groupby("user_id").size().gt(max_categories).any():
        raise ValueError("Policy contains too many categories per client.")
    return submission.sort_values(["user_id", "category_id"], ignore_index=True)
