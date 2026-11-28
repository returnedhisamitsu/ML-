import sys

import pandas as pd
import pytest

from src import segmented_product
from src.optimization.segment_policy import choose_policy, expand_policy
from src.uplift.estimation import campaign_panel, estimate_response


@pytest.mark.parametrize("custom_output", [False, True])
def test_default_run_refreshes_dashboard_used_for_presentation(tmp_path, monkeypatch, custom_output):
    monkeypatch.chdir(tmp_path)
    arguments = ["segmented_product", "--data", "."]
    if custom_output:
        arguments.extend(["--output-dir", "other-results"])
    monkeypatch.setattr(sys, "argv", arguments)
    presentation = tmp_path / segmented_product.PRESENTATION_DASHBOARD
    presentation.parent.mkdir(parents=True)
    presentation.write_text("previous report", encoding="utf-8")

    def generate_report(data, output, *, min_offers):
        output.mkdir(parents=True)
        (output / "dashboard.html").write_text("new report", encoding="utf-8")

    monkeypatch.setattr(segmented_product, "build_portfolio", generate_report)
    segmented_product.main()

    expected = "previous report" if custom_output else "new report"
    assert presentation.read_text(encoding="utf-8") == expected


def test_capped_portfolio_uses_same_categories_and_rates_for_all_members():
    candidates = pd.DataFrame([
        ("S01", 10, 1, 2, 20, 40, 20),
        ("S01", 10, 3, 2, 60, 150, 65),
        ("S01", 11, 1, 2, 25, 50, 25),
        ("S02", 10, 2, 2, 40, 90, 45),
    ], columns=[
        "segment_id", "category_id", "rate_pct", "clients", "nominal_cost",
        "incremental_margin", "expected_payout",
    ])
    policy = choose_policy(candidates, budget=100, max_categories=1, min_offers=4, weight=0.3)
    profiles = pd.DataFrame({"user_id": [1, 2, 3, 4], "segment_id": ["S01", "S01", "S02", "S02"]})
    submission = expand_policy(policy, profiles, max_categories=1)
    assert list(submission.itertuples(index=False, name=None)) == [
        (1, 10, 3), (2, 10, 3), (3, 10, 2), (4, 10, 2),
    ]
    assert policy["nominal_cost"].sum() == 100


def test_bank_revenue_objective_can_prefer_fewer_clients():
    candidates = pd.DataFrame([
        ("S01", 10, 1, 2, 100, 80, 60),
        ("S02", 10, 1, 100, 100, 70, 30),
    ], columns=[
        "segment_id", "category_id", "rate_pct", "clients", "nominal_cost",
        "incremental_margin", "expected_payout",
    ])
    limits = {"budget": 100, "max_categories": 3, "min_offers": 0}
    revenue = choose_policy(candidates, weight=0.0, **limits)
    net = choose_policy(candidates, weight=1.0, **limits)

    assert list(revenue["segment_id"]) == ["S01"]
    assert revenue["objective_value"].iloc[0] == 80
    assert list(net["segment_id"]) == ["S02"]
    assert net["objective_value"].iloc[0] == 40


def test_profit_portfolio_can_leave_category_slots_and_budget_unused():
    candidates = pd.DataFrame([
        ("S01", 10, 1, 10, 10, 50, 20),
        ("S01", 11, 1, 10, 10, 10, 10),
        ("S01", 12, 1, 10, 10, 10, 11),
        ("S02", 10, 1, 10, 10, 30, 20),
        ("S02", 11, 1, 10, 10, 25, 20),
        ("S02", 12, 1, 10, 10, 1, 20),
        ("S03", 10, 1, 10, 10, 5, 20),
    ], columns=[
        "segment_id", "category_id", "rate_pct", "clients", "nominal_cost",
        "incremental_margin", "expected_payout",
    ])
    limits = {"budget": 100, "max_categories": 3, "min_offers": 0, "weight": 1.0}
    policy = choose_policy(candidates, **limits)

    assert policy.groupby("segment_id").size().to_dict() == {"S01": 1, "S02": 2}
    assert policy["objective_value"].sum() == 45
    assert policy["nominal_cost"].sum() == 30
    assert choose_policy(candidates.loc[candidates["segment_id"].eq("S03")], **limits).empty


def test_campaign_estimate_retains_zero_purchases_and_removes_reference_drift():
    users = pd.DataFrame({"user_id": range(1, 12), "segment_id": "S01"})
    categories = pd.DataFrame({"category_id": [10, 11]})
    offers = pd.DataFrame(
        [(1, "2025-01", 10, 3)] + [(user, "2025-01", 11, 1) for user in range(2, 12)],
        columns=["user_id", "month", "category_id", "rate_pct"],
    )
    monthly = pd.DataFrame(
        [(1, "2024-01", 10, 100), (1, "2025-01", 10, 140), (2, "2025-01", 10, 50)],
        columns=["user_id", "month", "category_id", "spend"],
    )
    panel = campaign_panel(monthly, offers, users, categories)
    assert len(panel) == 22
    assert panel["current"].eq(0).sum() == 20
    estimate = estimate_response(panel, min_treated=1, min_clients=1).iloc[0]
    assert estimate["adjusted_baseline"] == 105
    assert estimate["difference_rub"] == 35
    assert estimate["adjusted_lift"] == pytest.approx(1 / 3)
