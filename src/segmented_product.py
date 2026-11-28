"""Train and validate the shared-segment cashback portfolio."""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from .data_processing.transactions import aggregate_transactions
from .optimization.segment_policy import build_candidates, choose_policy, expand_policy
from .segmentation.clustering import segment_clients
from .segmented_report import write_dashboard
from .uplift.estimation import campaign_panel, compare_methods, estimate_response

CASE_PAYOUT_WEIGHT = 0.7
DEFAULT_OUTPUT_DIR = Path("submission/segmented")
PRESENTATION_DASHBOARD = Path("outputs/reports/cashback-report.html")


def build_portfolio(data: Path, output: Path, *, min_offers: int) -> None:
    rules = json.loads((data / "offer_rules.json").read_text(encoding="utf-8"))
    users = pd.read_csv(data / "users.csv", sep=";", usecols=["user_id", "segment", "income_rub_year"])
    categories = pd.read_csv(data / "categories.csv", sep=";")
    allowed = categories.loc[categories["eligible"].eq(1)].copy()
    offers = pd.read_csv(data / "offers_log.csv", sep=";")
    if not offers["user_id"].isin(users["user_id"]).all():
        raise ValueError("Unknown client in the campaign log.")
    checks = offers.merge(allowed[["category_id", "r_max_pct"]], on="category_id", how="left")
    if not (
        checks["rate_pct"].isin(rules["rate_grid_pct"]) & checks["rate_pct"].le(checks["r_max_pct"])
    ).all():
        raise ValueError("The campaign log contains categories or rates outside the case rules.")

    annual, monthly, audit = aggregate_transactions(data / "transactions.csv", allowed["category_id"])
    profiles, cluster_quality = segment_clients(users, monthly)
    panel = campaign_panel(monthly, offers, profiles, allowed)
    comparison = compare_methods(panel)
    curve = estimate_response(panel)
    horizon = rules["evaluation_horizon_months"]
    max_categories = rules["max_categories_per_client_month"]
    budget = float(annual.sum() * horizon / 12 * rules["budget_share_of_organic_spend"])
    alternative_weight = float(rules["lambda_client_value_weight"])
    candidates = build_candidates(annual, profiles, curve, allowed, horizon=horizon)
    candidates["net_after_payout"] = candidates["incremental_margin"] - candidates["expected_payout"]
    candidates["case_score"] = (
        candidates["incremental_margin"] - CASE_PAYOUT_WEIGHT * candidates["expected_payout"]
    )
    limits = {"budget": budget, "max_categories": max_categories, "min_offers": min_offers}
    policy = choose_policy(candidates, weight=1.0, **limits)
    scenarios = {
        "Максимум прибыли после выплат": policy,
        "Максимум дохода банка": choose_policy(candidates, weight=0.0, **limits),
        "Формула кейса (вес 0,7)": choose_policy(candidates, weight=CASE_PAYOUT_WEIGHT, **limits),
        f"Вариант с весом {alternative_weight:g}".replace(".", ","): choose_policy(
            candidates, weight=alternative_weight, **limits),
    }
    try:
        scenarios["Только 1%"] = choose_policy(
            candidates.loc[candidates["rate_pct"].eq(1)], weight=1.0, **limits,
        )
    except ValueError:
        # A feasible main policy may use only combinations supported at other rates.
        pass
    submission = expand_policy(policy, profiles, max_categories=max_categories)
    if len(submission) < min_offers:
        raise ValueError("Selected policy has too few offers after expanding to clients.")

    segments = profiles.groupby("segment_id").agg(
        clients=("user_id", "size"),
        mean_income_rub=("income_rub_year", "mean"),
        mean_annual_spend=("annual_spend", "mean"),
        mean_purchases=("purchases", "mean"),
        mean_active_months=("active_months", "mean"),
    ).reset_index()
    category_volume = monthly.loc[monthly["month"].str.startswith("2024")].merge(
        profiles[["user_id", "segment_id"]], on="user_id", validate="many_to_one"
    ).groupby(["segment_id", "category_id"])["spend"].sum().reset_index()
    most_used = category_volume.sort_values("spend", ascending=False).drop_duplicates("segment_id")
    most_used = most_used.merge(categories[["category_id", "name"]], on="category_id")
    segments = segments.merge(
        most_used[["segment_id", "name"]].rename(columns={"name": "top_category"}),
        on="segment_id", how="left",
    )

    summary = {
        **audit,
        "budget": budget,
        "objective": "bank_profit_after_payout",
        "case_score_weight": CASE_PAYOUT_WEIGHT,
        "alternative_score_weight": alternative_weight,
        "clients": len(profiles),
        "offers": len(submission),
        "reached_clients": int(submission["user_id"].nunique()),
        "assigned_cells": len(offers),
        "reference_cells": int(panel["rate_pct"].isna().sum()),
        "zero_spend_cells": int(panel["current"].eq(0).sum()),
        "observed_client_months": len(offers[["user_id", "month"]].drop_duplicates()),
        "supported_combinations": len(candidates),
        "clustering": cluster_quality,
        "comparison": comparison,
        "segments": json.loads(segments.to_json(orient="records")),
        "scenarios": [
            {
                "name": label,
                "offers": int(selected["clients"].sum()),
                **{name: float(selected[name].sum()) for name in [
                    "nominal_cost", "incremental_turnover", "incremental_margin", "expected_payout",
                    "net_after_payout", "case_score",
                ]},
            }
            for label, selected in scenarios.items()
        ],
    }
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output, prefix=".cashback-") as scratch:
        stage = Path(scratch)
        submission.to_csv(stage / "submission.csv", index=False, sep=";")
        subprocess.run(
            [sys.executable, str(data / "check_submission.py"), str(stage / "submission.csv"),
             "--data", str(data)],
            check=True,
        )
        profiles.to_csv(stage / "client_features_2024.csv", index=False)
        profiles[["user_id", "segment_id"]].to_csv(stage / "segment_assignments.csv", index=False)
        segments.to_csv(stage / "segment_profiles.csv", index=False)
        curve.to_csv(stage / "campaign_response.csv", index=False)
        policy.to_csv(stage / "segment_policy.csv", index=False)
        (stage / "analysis.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        write_dashboard(stage / "dashboard.html", summary, policy)
        for artifact in stage.iterdir():
            shutil.move(artifact, output / artifact.name)
    print(f"Результаты: {output}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--min-offers", type=int, default=0, help="Optional lower bound on submission rows")
    args = parser.parse_args()
    build_portfolio(args.data.resolve(), args.output_dir, min_offers=args.min_offers)
    if args.output_dir.resolve() == DEFAULT_OUTPUT_DIR.resolve():
        PRESENTATION_DASHBOARD.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=PRESENTATION_DASHBOARD.parent) as scratch:
            dashboard = Path(scratch) / PRESENTATION_DASHBOARD.name
            shutil.copyfile(args.output_dir / "dashboard.html", dashboard)
            dashboard.replace(PRESENTATION_DASHBOARD)
        print(f"Дашборд для показа: {PRESENTATION_DASHBOARD}")


if __name__ == "__main__":
    main()
