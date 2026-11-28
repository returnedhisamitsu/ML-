"""Create behavioral segments from successful purchases in 2024."""

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits


def segment_clients(users: pd.DataFrame, monthly: pd.DataFrame) -> tuple[pd.DataFrame, list]:
    history = monthly.loc[monthly["month"].str.startswith("2024") & monthly["spend"].gt(0)]
    month_totals = history.groupby(["user_id", "month"])["spend"].sum().unstack(
        fill_value=0
    ).reindex(columns=[f"2024-{month:02}" for month in range(1, 13)], fill_value=0)
    category_totals = history.groupby(["user_id", "category_id"])["spend"].sum().unstack(fill_value=0)
    total = month_totals.sum(axis=1)
    features = pd.DataFrame({
        "annual_spend": total,
        "purchases": history.groupby("user_id")["purchases"].sum(),
        "active_months": month_totals.gt(0).sum(axis=1),
        "categories": category_totals.gt(0).sum(axis=1),
        "spend_variability": month_totals.std(axis=1, ddof=0) / month_totals.mean(axis=1),
    })
    regular = features.loc[features["active_months"].ge(6)]
    if len(regular) < 3:
        raise ValueError("At least three clients active in six or more months are needed.")
    behavior = np.log1p(regular.drop(columns="active_months"))
    regularized = behavior.clip(behavior.quantile(0.02), behavior.quantile(0.98), axis=1)
    scaled = StandardScaler().fit_transform(regularized)
    shares = category_totals.loc[regular.index].div(total.loc[regular.index], axis=0)
    # Give all category shares together the same total weight as one feature block.
    matrix = np.column_stack([scaled, np.sqrt(shares) * np.sqrt(scaled.shape[1])])
    models = {}
    quality = []
    with threadpool_limits(limits=1):
        for k in (2, 3, 4, 5, 6, 8):
            if k >= len(regular):
                continue
            model = KMeans(n_clusters=k, n_init=15, random_state=42).fit(matrix)
            counts = pd.Series(model.labels_).value_counts()
            if len(counts) != k:
                continue
            quality.append({
                "k": k,
                "silhouette": float(silhouette_score(matrix, model.labels_)),
                "smallest_segment": int(counts.min()),
            })
            models[k] = model.labels_
    if not quality:
        raise ValueError("There are too few distinct purchase profiles for clustering.")
    support_floor = max(1, round(len(regular) * 0.08))
    comparable = [row for row in quality if row["smallest_segment"] >= support_floor]
    best = max(comparable, key=lambda row: (row["silhouette"], -row["k"])) if comparable else max(
        quality, key=lambda row: (row["smallest_segment"], row["silhouette"])
    )
    best["selected"] = True
    labels = pd.Series(models[best["k"]], index=regular.index)
    spending_order = regular["annual_spend"].groupby(labels).mean().sort_values().index
    features["segment_id"] = labels.map({
        label: f"S{rank:02}" for rank, label in enumerate(spending_order, start=2)
    }).reindex(features.index).fillna("S01")
    profiles = users.merge(features, on="user_id", how="left", validate="one_to_one")
    profiles["segment_id"] = profiles["segment_id"].fillna("S00")
    profiles[features.columns.difference(["segment_id"])] = profiles[
        features.columns.difference(["segment_id"])
    ].fillna(0)
    return profiles, quality
