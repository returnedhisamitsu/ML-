"""Build and validate a deterministic 1% cashback portfolio."""

import argparse
import json
import subprocess
import sys
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from .portfolio_report import write_report


def build_portfolio(data: Path) -> tuple[pd.DataFrame, dict, list]:
    rules = json.loads((data / "offer_rules.json").read_text(encoding="utf-8"))
    categories = pd.read_csv(data / "categories.csv", sep=";")
    eligible = categories.loc[categories["eligible"].eq(1)]
    users = pd.read_csv(data / "users.csv", sep=";", usecols=["user_id"])
    if 1 not in rules["rate_grid_pct"]:
        raise ValueError("The rate grid must allow 1%.")

    group_totals = []
    for transactions in pd.read_csv(
        data / "transactions.csv",
        sep=";",
        usecols=["user_id", "ts", "amount_rub", "category_id"],
        chunksize=200_000,
    ):
        purchases = transactions.loc[
            transactions["ts"].lt("2025-01-01")
            & transactions["amount_rub"].gt(0)
            & transactions["category_id"].isin(eligible["category_id"])
        ].copy()
        purchases["annual_kopecks"] = (purchases["amount_rub"] * 100).round().astype("int64")
        group_totals.append(purchases.groupby(["user_id", "category_id"])["annual_kopecks"].sum())

    if not group_totals:
        group_totals.append(pd.Series(
            dtype="int64", index=pd.MultiIndex.from_arrays([[], []], names=["user_id", "category_id"])
        ))
    annual = pd.concat(group_totals).groupby(level=["user_id", "category_id"]).sum()
    budget_share = Decimal(str(rules["budget_share_of_organic_spend"]))
    horizon = rules["evaluation_horizon_months"]
    max_categories = rules["max_categories_per_client_month"]
    total_annual = int(annual.sum())
    # At a single rate the cost and budget share the same horizon and
    # monthly averaging factors, so compare annual purchase bases exactly.
    annual_limit = int(total_annual * budget_share * 100)
    candidates = annual.reset_index().merge(
        eligible[["category_id", "r_max_pct", "m_c"]], on="category_id", validate="many_to_one"
    )
    candidates = candidates.loc[
        candidates["user_id"].isin(users["user_id"]) & candidates["r_max_pct"].ge(1)
    ].copy()
    candidates["priority"] = candidates["annual_kopecks"] * candidates["m_c"]
    ordering = ["priority", "annual_kopecks", "user_id", "category_id"]
    directions = [False, False, True, True]
    candidates = candidates.sort_values(ordering, ascending=directions)
    candidates["round"] = candidates.groupby("user_id").cumcount() + 1
    candidates = candidates.sort_values(["round", *ordering], ascending=[True, *directions])

    selections = []
    annual_used = 0
    selected_counts: dict[int, int] = {}
    for offer in candidates.itertuples(index=False):
        count = selected_counts.get(offer.user_id, 0)
        if count < max_categories and annual_used + offer.annual_kopecks <= annual_limit:
            selections.append((offer.user_id, int(offer.category_id), 1))
            annual_used += offer.annual_kopecks
            selected_counts[offer.user_id] = count + 1

    submission = pd.DataFrame(selections, columns=["user_id", "category_id", "rate_pct"])
    nominal_cost = Decimal(annual_used) * horizon / 120_000
    nominal_budget = Decimal(total_annual) * budget_share * horizon / 1_200
    summary = {
        "offers": len(submission),
        "clients": submission["user_id"].nunique(),
        "total_clients": users["user_id"].nunique(),
        "categories": submission["category_id"].nunique(),
        "cost": nominal_cost,
        "budget": nominal_budget,
    }
    counts = submission["category_id"].value_counts()
    category_names = categories.set_index("category_id")["name"]
    category_counts = [(category_names.loc[key], count) for key, count in counts.items()]
    return submission, summary, category_counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="Directory with the input CSV and JSON files")
    parser.add_argument("--output-dir", type=Path, default=Path("submission"))
    parser.add_argument("--demo", action="store_true", help="Use synthetic inputs without the official validator")
    args = parser.parse_args()
    validator = args.data / "check_submission.py"
    if not args.demo and not validator.is_file():
        parser.error(f"Official validator is missing: {validator}")

    submission, summary, category_counts = build_portfolio(args.data)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output_dir, prefix=".cashback-") as staging:
        csv_path = Path(staging) / "submission.csv"
        report_path = Path(staging) / "report.html"
        submission.to_csv(csv_path, sep=";", index=False)
        if not args.demo:
            subprocess.run(
                [sys.executable, str(validator), str(csv_path), "--data", str(args.data)],
                check=True,
            )
        write_report(report_path, summary, category_counts, demo=args.demo)
        csv_path.replace(args.output_dir / csv_path.name)
        report_path.replace(args.output_dir / report_path.name)
    print(f"CSV: {args.output_dir / 'submission.csv'}")
    print(f"HTML: {args.output_dir / 'report.html'}")


if __name__ == "__main__":
    main()
