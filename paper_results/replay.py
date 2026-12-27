"""Current manuscript. Compute from frozen actions and outcomes without retraining."""

from pathlib import Path
import json
import shutil
import sys

import numpy as np
import pandas as pd

import fever

DATA = Path(__file__).resolve().parent / "data"
OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
PAPER = OUT / "paper"
PAPER.mkdir(exist_ok=True)
results = {}


def save(key, rows):
    frame = pd.DataFrame(rows)
    frame.to_csv(PAPER / (key + ".csv"), index=False)
    results[key] = frame


def load(name):
    return pd.read_parquet(DATA / (name + ".parquet"))


def pair(frame, first, second, seed=20260730):
    values = frame.pivot(index="query_uid", columns="method", values="utility")
    groups = (
        frame.drop_duplicates("query_uid")
        .set_index("query_uid")
        .loc[values.index, "group"]
    )
    diff = (values[first] - values[second]).to_numpy()
    assert np.isfinite(diff).all()
    return dict(
        first=first,
        second=second,
        queries=len(diff),
        groups=groups.nunique(),
        **fever.contrast(diff, groups.to_numpy(), seed),
    )


def trec():
    # Table 2 selects both fixed routes once, before evaluating either test set.
    dev = load("msmarco_dev")
    assert dev.query_uid.nunique() == 6980 and dev.route_id.nunique() == 4
    assert not dev.duplicated(["query_uid", "route_id"]).any() and len(dev) == 6980 * 4
    dev["utility"] = dev.raw_ndcg_at_10 - 0.08 * dev.C_op
    dev_means = dev.groupby("route_id")[["raw_ndcg_at_10", "C_op", "utility"]].mean()
    dev_means = dev_means.sort_values("C_op")
    save("table2_development", dev_means.reset_index())
    best_quality = dev_means.raw_ndcg_at_10.idxmax()
    best_utility = dev_means.utility.idxmax()

    data = load("topics")
    fixed, disagreement = [], []
    for year, q in data.groupby("year"):
        # Equal gains favor the cheaper route.
        means = (
            q.groupby("route_id")[["raw_ndcg_at_10", "C_op"]].mean().sort_values("C_op")
        )
        quality = q.pivot(
            index="query_uid", columns="route_id", values="raw_ndcg_at_10"
        )[means.index]
        utility = quality - 0.08 * means.C_op
        hit = (quality.idxmax(axis=1) != utility.idxmax(axis=1)).to_numpy()
        best_e = quality.to_numpy().argmax(1)
        loss = (
            utility.max(axis=1).to_numpy()
            - utility.to_numpy()[np.arange(len(hit)), best_e]
        )
        rng = np.random.default_rng(20260730)
        rates = hit[rng.integers(0, len(hit), (10000, len(hit)))].mean(1)
        lo, hi = np.quantile(100 * rates, [0.025, 0.975])
        fixed.append([year, best_quality, best_utility])
        disagreement.append(
            [year, len(hit), hit.sum(), 100 * hit.mean(), lo, hi, 100 * loss.mean()]
        )
        if year == 2019:
            save("figure2A", means.reset_index())
    fiqa = pd.read_csv(DATA / "fiqa.csv")
    save("figure2B", fiqa)
    fixed.append(
        [
            "FiQA-Compression260",
            fiqa.view[fiqa.raw_ndcg_at_10.idxmax()],
            fiqa.view[fiqa.utility_lambda_0p08.idxmax()],
        ]
    )
    save(
        "table2",
        pd.DataFrame(fixed, columns=["task", "best_effectiveness", "best_utility"]),
    )
    save(
        "table3",
        pd.DataFrame(
            disagreement,
            columns=[
                "year",
                "topics",
                "disagreements",
                "rate_pct",
                "low_pct",
                "high_pct",
                "regret_points",
            ],
        ),
    )
    binary = load("when")
    binary["utility"] = binary.quality - 0.08 * binary.cost
    save(
        "binary_trec", binary.groupby(["year", "method"], as_index=False).utility.mean()
    )
    arr = load("topic_arr").merge(
        data,
        left_on=["query_uid", "route"],
        right_on=["query_uid", "route_id"],
        validate="m:1",
    )
    ref = data[data.route_id.eq("cross_encoder")].set_index("query_uid")
    arr["delta_E"] = arr.raw_ndcg_at_10 - arr.query_uid.map(ref.raw_ndcg_at_10)
    arr["delta_C"] = arr.C_op - arr.query_uid.map(ref.C_op)
    arr["delta_U"] = arr.delta_E - 0.08 * arr.delta_C
    save(
        "tableD.3_means",
        arr.groupby(["year", "policy"], as_index=False)[
            ["delta_E", "delta_C", "delta_U"]
        ].mean(),
    )
    a = load("huo")
    a["utility"] = a.quality - 0.08 * a.selected_depth / 1000
    rows = []
    for key, q in a.groupby(["case", "arm", "sample"]):
        v = q.pivot(index="query_id", columns="method", values="utility").sort_index()
        d = (v.worthir_et - v.huo_utility).to_numpy()
        idx = np.random.default_rng(20261117).integers(0, len(d), (10000, len(d)))
        lo, hi = np.quantile(d[idx].mean(axis=1), [0.025, 0.975])
        rows.append([*key, len(d), d.mean(), lo, hi])
    save(
        "table5",
        pd.DataFrame(
            rows, columns=["case", "input", "sample", "queries", "delta", "low", "high"]
        ),
    )


def nfcorpus():
    f = load("nfcorpus")
    time_max = (
        f[f.method.isin(["fixed_bm25", "fixed_minilm_l6", "fixed_bge_v2_m3"])]
        .groupby("qid")
        .route_latency_ms.max()
    )
    f["time_ms"] = f.route_latency_ms + f.router_overhead_ms
    f["utility"] = 0.95 * (f.ndcg_at_10 + f.mrr_at_10) / 2 + 0.05 * (
        1 - f.time_ms / f.qid.map(time_max)
    )
    np.testing.assert_allclose(f.utility, f.total_utility)
    save(
        "table8",
        f[f.method != "fixed_development"]
        .groupby("method", as_index=False)[["ndcg_at_10", "time_ms", "utility"]]
        .mean(),
    )


def musique():
    a = load("generated")
    assert a.group.nunique() == 165 and a.query_uid.nunique() == 2417
    a["utility"] = a.ndcg_at_4 - 0.08 * a.total_execution_s / 0.022604484430139384
    rows = []
    for method in ["et_pre_priced", "et_pre_free", "et_post"]:
        q = a[a.method == method]
        rows.append(
            dict(
                generation_pct=100 * q.generated.mean(),
                mean_ms=1000 * q.total_execution_s.mean(),
                utility=q.utility.mean(),
                **pair(a, method, "fixed_development"),
            )
        )
    save("table9", rows)


def wiki():
    rows = []
    for name in ["depth", "compiled", "ndcg4_control", "structured"]:
        a = load(name)
        if name == "ndcg4_control":
            a["cost_profile"] = "ndcg4_control"
        if name == "structured":
            a["cost_profile"] = "supplied_titles"
        a["utility"] = a.get("ndcg10", a.get("quality")) - 0.08 * a.cost
        for profile, q in a.groupby("cost_profile"):
            assert q.query_uid.nunique() == 2000 and q.group.nunique() == 1636
            first = (
                "original_published_reference" if name == "structured" else "extratrees"
            )
            ref = "fixed_ce100" if name == "compiled" else "fixed_development"
            for second in [ref, "huo_scalar"]:
                seed = 20261117 if name == "structured" else 20260730
                rows.append(dict(profile=profile, **pair(q, first, second, seed)))
            if profile == "document_work":
                assert (q.groupby("outer_fold").query_uid.nunique() == 400).all()
                np.testing.assert_allclose(q.selected_depth / 200, q.cost)
                summary = q.groupby("method")[
                    ["ndcg10", "cost", "utility", "selected_depth"]
                ].mean()
                save(
                    "table10A",
                    summary.loc[[ref, first, "huo_scalar", "huo_proxy"]].reset_index(),
                )
                gap = q.loc[q.method == ref, "regret"].mean()
                gain = summary.utility[first] - summary.utility[ref]
                save(
                    "depth_recovery",
                    [dict(gap=gap, gain=gain, recovery_pct=100 * gain / gap)],
                )
            elif name == "compiled":
                np.testing.assert_allclose(q.cost, q.operator_tokens / 102400)
                summary = q.groupby("method")[["ndcg10", "cost", "utility"]].mean()
                save(
                    "table10B",
                    summary.loc[
                        [
                            "fixed_bm25",
                            "fixed_ce20",
                            ref,
                            first,
                            "huo_scalar",
                            "huo_proxy",
                        ]
                    ].reset_index(),
                )
            elif name == "structured":
                policy = (
                    q[q.method.isin([first, ref])]
                    .groupby("method")[["quality", "cost"]]
                    .mean()
                )
                fixed = pd.read_csv(DATA / "structured_routes.csv").set_index("view")
                save(
                    "figure2D",
                    pd.concat([fixed, policy]).rename_axis("route").reset_index(),
                )
    save("wiki_contrasts", rows)
    timing = load("runtime")
    timing = timing[
        (timing.method == "extratrees")
        | ((timing.task == "depth") & (timing.method == "fixed_development"))
        | ((timing.task == "compiled") & (timing.method == "fixed_ce100"))
    ]
    assert (
        timing.groupby(["task", "method", "outer_fold"])
        .query_uid.nunique()
        .eq(40)
        .all()
    )
    save(
        "tableB.2_wiki",
        timing.groupby(["task", "method"], as_index=False).agg(
            questions=("query_uid", "size"), mean_ms=("total_ms", "mean")
        ),
    )
    diag = load("diagnostic").sort_values("query_uid")
    rows = []
    for name in ["logistic", "extra_trees"]:
        score = diag["effect_" + name]
        pos = diag.effect.eq(1)
        n = pos.sum()
        auc = (score.rank()[pos].sum() - n * (n + 1) / 2) / (n * (~pos).sum())
        chosen = score.nlargest(200, keep="first").index
        rows.append(
            dict(
                model=name,
                auc=auc,
                switches=len(chosen),
                recovery_pct=100 * diag.change.loc[chosen].sum() / diag.headroom.sum(),
            )
        )
    save("structured_diagnostic", rows)
    recurrence = pd.read_csv(DATA / "recurrence.csv")
    save("tableE.3", recurrence[recurrence.removed_top_candidate_fraction > 0])
    save("tableE.2", pd.read_csv(DATA / "hard_budget.csv"))
    save("table12", pd.read_csv(DATA / "route_correlations.csv"))


def validate():
    checks = json.loads((DATA / "reported.json").read_text(encoding="utf-8"))
    for table, columns in checks.items():
        frame = results[table]
        for column, expected in columns.items():
            if table == "table2":
                np.testing.assert_array_equal(frame[column], expected)
                continue
            digits, *values = expected
            selected = [i for i, v in enumerate(values) if v is not None]
            np.testing.assert_allclose(
                frame[column].iloc[selected],
                [values[i] for i in selected],
                rtol=0,
                atol=0.500001 * 10 ** (-digits),
                err_msg=table + " " + column,
            )
    return list(checks)


if __name__ == "__main__":
    (OUT / "validation.json").write_text('{"status":"RUNNING"}', encoding="utf8")
    trec()
    nfcorpus()
    musique()
    wiki()
    fever.replay(DATA, save)
    for path in [*DATA.glob("table*.txt"), *DATA.glob("figure*.png")]:
        shutil.copyfile(path, PAPER / path.name)
    validated = validate()
    lines = [
        "# WorthIR | Revised manuscript",
        "",
        "Utility differences use raw units unless the column specifies points (100 × difference).",
        "The table map explains which results use frozen summaries.",
        "",
    ]
    for path in sorted(
        [PAPER / (k + ".csv") for k in results]
        + list(DATA.glob("figure*.png"))
        + list(DATA.glob("table*.txt"))
    ):
        lines.append(f"- [{path.name}](paper/{path.name})")
    (OUT / "INDEX.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    (OUT / "validation.json").write_text(
        json.dumps(dict(status="PASS", checked=validated), indent=2), encoding="utf8"
    )
    print("PASS", OUT / "INDEX.md")
