"""Retrain the two seven-score policies, write decisions, then evaluate with paired component bootstrap."""

from pathlib import Path
from datetime import datetime, timezone
import argparse, json, platform
import pandas as pd
import numpy as np
import sklearn
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.ensemble import ExtraTreesRegressor

source = Path(__file__).resolve().parent / "data"
parser = argparse.ArgumentParser()
parser.add_argument(
    "--output", type=Path, default=source.parent / "reproduced" / "binary_refit"
)
out = parser.parse_args().output.resolve()
out.mkdir(parents=True, exist_ok=False)
lam = 0.08
seed_model = 20260730
seed_boot = 20261117
n_draws = 10000
feat = [
    "bm25_top1",
    "bm25_margin_1_2",
    "bm25_margin_1_10",
    "bm25_top10_mean",
    "bm25_top10_std",
    "bm25_top10_entropy",
    "bm25_score_unique_10",
]
dev = pd.read_parquet(source / "binary_development.parquet").set_index("query_uid")
route = pd.read_parquet(source / "binary_routing.parquet").set_index("query_uid")
assert list(route) == feat + ["ce100_quote"]
x = dev[feat].to_numpy(dtype=float)
target = (dev.ce100_E - dev.bm25_E).to_numpy()
cost = (dev.ce100_C - dev.bm25_C).to_numpy()
base = dev.bm25_E.to_numpy()
threshold = lam * cost
# Reuse the original server GroupKFold assignment for tied group sizes.
split = (
    pd.read_csv(source / "development_folds.csv", dtype={"query_uid": str})
    .set_index("query_uid")
    .loc[dev.index]
)
assert split.group.equals(dev.group) and split.fold.value_counts().to_dict() == {
    k: 1200 for k in range(5)
}
ids = split.fold.to_numpy()
folds = [(np.flatnonzero(ids != k), np.flatnonzero(ids == k)) for k in range(5)]
fold_table = dev[["group"]].copy()
fold_table["fold"] = -1
for j, (tr, va) in enumerate(folds):
    fold_table.loc[dev.index[va], "fold"] = j
assert fold_table.groupby("group").fold.nunique().max() == 1
print(
    "Training",
    len(x),
    "components",
    dev.group.nunique(),
    "validation counts",
    fold_table.fold.value_counts().to_dict(),
)
decisions = route[["ce100_quote"]].copy()
params = {
    "lambda": lam,
    "bootstrap_draws": n_draws,
    "bootstrap_seed": seed_boot,
    "forest_seed": seed_model,
    "python": platform.python_version(),
    "scikit_learn": sklearn.__version__,
    "numpy": np.__version__,
    "pandas": pd.__version__,
    "utc_started": datetime.now(timezone.utc).isoformat(),
    "feature_order": feat,
    "split": "5-fold GroupKFold, no shuffle",
    "threshold": "predicted nDCG@10 gain > lambda * ce100_quote",
    "selected": {},
}


def regressor(label, v):
    if label == "Ridge":
        return make_pipeline(StandardScaler(), Ridge(alpha=v))
    return ExtraTreesRegressor(
        n_estimators=400,
        max_features=0.7,
        min_samples_leaf=v,
        random_state=seed_model,
        n_jobs=4,
    )


reports = []
for label, values in [("Ridge", [0.1, 1, 10]), ("ExtraTrees", [5, 20])]:
    scores = []
    for val in values:
        pred = np.empty(len(x))
        for tr, va in folds:
            pred[va] = regressor(label, val).fit(x[tr], target[tr]).predict(x[va])
        u = float((base + (pred > threshold) * (target - threshold)).mean())
        scores.append((u, val))
        fold_table[label + "_" + str(val)] = pred
        reports.append({"method": label, "value": val, "oof_utility": u})
    best = max(scores)[1]
    params["selected"][label] = best
    print(label, "validation", scores, "selected", best)
    model = regressor(label, best).fit(x, target)
    pred = model.predict(route[feat].to_numpy(float))
    decisions[label + "_predicted_gain"] = pred
    decisions[label + "_choice"] = np.where(
        pred > lam * route.ce100_quote.to_numpy(), "ce100", "bm25"
    )

pd.DataFrame(reports).to_csv(out / "development_utility.csv", index=False)
fold_table.to_parquet(out / "validation_predictions.parquet")
decisions.to_parquet(out / "frozen_decisions.parquet")
params["utc_decisions_saved"] = datetime.now(timezone.utc).isoformat()
(out / "settings.json").write_text(json.dumps(params, indent=2) + "\n")
print("Saved both action vectors before reading evaluation labels.")
z = pd.read_parquet(out / "frozen_decisions.parquet").join(
    pd.read_parquet(source / "binary_evaluator.parquet").set_index("query_uid"),
    validate="one_to_one",
)
assert z.notna().all().all() and len(z) == 13332 and z.group.nunique() == 1042
mismatches = int((z.ce100_quote != z.ce100_C).sum())
print("Held-out price discrepancies against measured 4090 work:", mismatches)
assert not mismatches
rows = []
for method in ["CE-100", "Ridge", "ExtraTrees"]:
    yes = (
        z[method + "_choice"].eq("ce100")
        if method != "CE-100"
        else np.ones(len(z), dtype=bool)
    )
    e = np.where(yes, z.ce100_E, z.bm25_E)
    c = np.where(yes, z.ce100_C, z.bm25_C)
    u = e - lam * c
    z[method + "_utility"] = u
    rows.append(
        {
            "method": method,
            "ce100_count": int(yes.sum()),
            "ndcg_at_10": e.mean(),
            "cost": c.mean(),
            "utility": u.mean(),
        }
    )
z.to_parquet(out / "scored_queries.parquet")
delta = pd.DataFrame(
    {
        m + "_minus_" + r: z[m + "_utility"] - z[r + "_utility"]
        for m, r in [
            ("Ridge", "CE-100"),
            ("ExtraTrees", "CE-100"),
            ("ExtraTrees", "Ridge"),
        ]
    }
)
grp = delta.groupby(z.group, sort=True)
tot = grp.sum().to_numpy()
size = grp.size().to_numpy()
rng = np.random.default_rng(seed_boot)
samples = []
for _ in range(n_draws // 250):
    ix = rng.integers(0, len(size), (250, len(size)), dtype=np.int32)
    samples.append(tot[ix].sum(1) / size[ix].sum(1, keepdims=True))
samples = np.concatenate(samples)
np.save(out / "bootstrap_differences.npy", samples)
l, h = np.quantile(samples, [0.025, 0.975], axis=0)
report = pd.DataFrame(
    dict(
        contrast=delta.columns, mean_delta=delta.mean().to_numpy(), ci_low=l, ci_high=h
    )
)
report.to_csv(out / "contrasts.csv", index=False)
print(report.to_string(index=False, float_format=lambda f: f"{f:.10f}"))
df = pd.DataFrame(rows)
df["gain_vs_fixed"] = [0, *report.mean_delta.iloc[:2]]
df["ci_low"] = [np.nan, *l[:2]]
df["ci_high"] = [np.nan, *h[:2]]
df.to_csv(out / "table6B.csv", index=False)
print(df.to_string(index=False, float_format=lambda f: f"{f:.10f}"))
diff = int((z.Ridge_choice != z.ExtraTrees_choice).sum())
print("Different decisions:", diff)
print("No. of development subjects:", len(dev), "No. of test subjects:", len(z))
print("COMPLETE", datetime.now(timezone.utc).isoformat())

expected = pd.read_parquet(source / "binary_frozen_decisions.parquet").set_index(
    "query_uid"
)
for field in ["Ridge_choice", "ExtraTrees_choice"]:
    pd.testing.assert_series_equal(
        z[field], expected.loc[z.index, field], check_dtype=False
    )
print("Both fitted policies match the released decisions.")
