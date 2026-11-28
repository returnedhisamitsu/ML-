"""Aggregate the official budget base and campaign outcomes from raw operations."""

from pathlib import Path

import numpy as np
import pandas as pd


def aggregate_transactions(path: Path, allowed: pd.Series) -> tuple[pd.Series, pd.DataFrame, dict]:
    budget_chunks = []
    monthly_chunks = []
    audit = {"transaction_rows": 0, "failed_rows": 0, "refund_rows": 0}
    for chunk in pd.read_csv(
        path,
        sep=";",
        chunksize=250_000,
        usecols=["user_id", "ts", "amount_rub", "category_id", "error"],
    ):
        audit["transaction_rows"] += len(chunk)
        audit["failed_rows"] += int(chunk["error"].notna().sum())
        audit["refund_rows"] += int(chunk["amount_rub"].lt(0).sum())
        history = chunk["ts"].lt("2025-01-01")
        official = chunk.loc[
            history & chunk["amount_rub"].gt(0) & chunk["category_id"].isin(allowed)
        ]
        kopecks = official["amount_rub"].mul(100).round().astype("int64")
        budget_chunks.append(
            official.assign(base=kopecks).groupby(["user_id", "category_id"])["base"].sum()
        )

        monthly = chunk.loc[chunk["error"].isna() & chunk["category_id"].notna()].copy()
        monthly["month"] = monthly["ts"].str.slice(0, 7)
        monthly = monthly.loc[monthly["month"].between("2024-01", "2025-09")]
        monthly["spend"] = monthly["amount_rub"].clip(lower=0)
        monthly["refund"] = -monthly["amount_rub"].clip(upper=0)
        monthly["purchases"] = monthly["amount_rub"].gt(0).astype(np.int32)
        monthly_chunks.append(monthly.groupby(
            ["user_id", "category_id", "month"]
        )[["spend", "refund", "purchases"]].sum())

    annual = pd.concat(budget_chunks).groupby(level=[0, 1]).sum().div(100).rename("annual_spend")
    monthly = pd.concat(monthly_chunks).groupby(level=[0, 1, 2]).sum().reset_index()
    monthly["category_id"] = monthly["category_id"].astype(int)
    return annual, monthly, audit
