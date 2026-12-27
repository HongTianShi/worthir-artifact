"""Replay released FEVER decisions, paired contrasts, and cost sensitivity."""

import numpy as np
import pandas as pd

ROUTES = np.array(["BM25", "Bi-200", "CE-20", "CE-100", "Hybrid"])


def draws(sums, counts, seed, n=10_000):
    """Sample whole groups with replacement. Each query has equal weight."""
    rng = np.random.default_rng(seed)
    values = []
    for _ in range(n // 250):
        pick = rng.integers(0, len(counts), (250, len(counts)), dtype=np.int32)
        values.append(sums[pick].sum(axis=1) / counts[pick].sum(axis=1))
    return np.concatenate(values)


def contrast(d, groups, seed=20261117, reference=None):
    totals = np.bincount(groups, weights=d)
    counts = np.bincount(groups)
    diffs = draws(totals, counts, seed)
    low, high = np.quantile(diffs, [0.025, 0.975])
    result = dict(delta=np.mean(d), low=low, high=high)
    if reference is not None:
        baseline = draws(np.bincount(groups, weights=reference), counts, seed)
        bounds = np.quantile(100 * diffs / baseline, [0.025, 0.975])
        result.update(
            relative_pct=100 * np.mean(d) / np.mean(reference),
            relative_low=bounds[0],
            relative_high=bounds[1],
        )
    return result


def cost_matched(costs, target):
    """Maximum entropy distribution at the same expected mean cost."""
    left, right = -2000.0, 2000.0
    for _ in range(60):
        scores = costs * ((left + right) / 2)
        p = np.exp(scores - scores.max())
        p /= p.sum()
        if p @ costs < target:
            left = (left + right) / 2
        else:
            right = (left + right) / 2
    np.testing.assert_allclose(p @ costs, target, atol=1e-12)
    return p


def binary(data, save):
    a = pd.read_parquet(data / "binary_frozen_decisions.parquet").merge(
        pd.read_parquet(data / "binary_evaluator.parquet"),
        on="query_uid",
        validate="1:1",
    )
    g = pd.factorize(a.group, sort=True)[0]
    assert len(a) == 13332 and len(np.unique(g)) == 1042
    np.testing.assert_array_equal(a.ce100_quote, a.ce100_C)
    u = {}
    rows = []
    for name in ["CE-100", "Ridge", "ExtraTrees"]:
        yes = True if name == "CE-100" else a[name + "_choice"].eq("ce100")
        y = np.where(yes, a.ce100_E, a.bm25_E)
        c = np.where(yes, a.ce100_C, a.bm25_C)
        u[name] = y - 0.08 * c
        rows.append(
            dict(
                policy=name,
                ndcg10=y.mean(),
                cost=c.mean(),
                utility=u[name].mean(),
                **contrast(u[name] - u["CE-100"], g),
            )
        )
    save("table6B", rows)
    save(
        "binary_difference",
        [
            dict(
                contrast="ExtraTrees - Ridge",
                **contrast(u["ExtraTrees"] - u["Ridge"], g),
            )
        ],
    )


def replay(data, save):
    binary(data, save)
    with np.load(data / "fever.npz") as packed:
        a = dict(packed)
    y, cost, ms, g = (a[k] for k in ("y", "c", "ms", "g"))
    n = len(y)
    ix = np.arange(n)
    assert y.shape == (13332, 5) and len(np.unique(g)) == 1042
    u = y - 0.08 * cost
    base, oracle = u[:, 3], u.max(axis=1)
    chosen = {
        k: u[ix, v]
        for k, v in a.items()
        if k.startswith(("Fixed", "ET", "Huo", "QPP", "ARR"))
    }
    et = chosen["ET5"]
    np.testing.assert_array_equal(a["Fixed5"], 3)
    np.testing.assert_array_equal(a["QPP3"], a["QPP5"])
    np.testing.assert_array_equal(a["ET5"], (a["phat"] - 0.08 * a["chat"]).argmax(1))
    rows = []
    for k in ["Fixed5", "QPP5", "ET_scores", "ET5", "HuoScalar5", "HuoProxy5"]:
        rows.append(
            dict(
                policy=k,
                ndcg10=y[ix, a[k]].mean(),
                cost=cost[ix, a[k]].mean(),
                utility=chosen[k].mean(),
                **contrast(chosen[k] - base, g, reference=base),
            )
        )
    save("table6A", rows)
    save(
        "fever_headline",
        [
            dict(
                cost_reduction_pct=100 * (1 - rows[3]["cost"] / rows[0]["cost"]),
                ndcg_change_points=100 * (rows[3]["ndcg10"] - rows[0]["ndcg10"]),
                break_even=(et - base).mean() / 0.08,
            )
        ],
    )
    save(
        "paired_policies",
        [
            dict(first=k, second=j, **contrast(chosen[k] - chosen[j], g))
            for k, j in [
                ("ET5", "ET_scores"),
                ("ET5", "QPP5"),
                ("ET3", "QPP3"),
                ("ET5", "HuoScalar5"),
                ("ET5", "HuoProxy5"),
            ]
        ],
    )
    seeds, summary, perm = [], [], []
    for menu in [3, 5]:
        means = []
        for seed in range(20260807, 20260812):
            values = chosen[f"ARR{menu}_{seed}"]
            means.append(values.mean())
            seeds.append(
                dict(
                    routes=menu,
                    seed=seed,
                    utility=values.mean(),
                    **contrast(values - base, g),
                )
            )
        gains = 100 * (np.array(means) - base.mean())
        summary.append(
            dict(
                routes=menu,
                mean_U=np.mean(means),
                SD=np.std(means, ddof=1),
                mean_points=gains.mean(),
                min_points=gains.min(),
                max_points=gains.max(),
            )
        )
        for k in [f"ET{menu}", f"QPP{menu}", f"ARR{menu}_20260807"]:
            rng = np.random.default_rng(20261220)
            null = np.array(
                [(u[ix, rng.permutation(a[k])] - base).mean() for _ in range(1000)]
            )
            gain = (chosen[k] - base).mean()
            perm.append(
                dict(
                    routes=menu,
                    policy=k,
                    route_mix=null.mean(),
                    matching=gain - null.mean(),
                    delta=gain,
                    p=(1 + np.count_nonzero(null >= gain)) / 1001,
                )
            )
    save("arr_seeds", seeds)
    save("table7", summary)
    save("figure3", perm)
    fixed = pd.DataFrame(
        dict(route=ROUTES, cost=cost.mean(0), ndcg10=y.mean(0), mean_ms=ms.mean(0))
    )
    save(
        "figure2C",
        pd.concat(
            [
                fixed[["route", "cost", "ndcg10"]],
                pd.DataFrame(
                    [
                        dict(
                            route="ExtraTrees",
                            cost=rows[3]["cost"],
                            ndcg10=rows[3]["ndcg10"],
                        )
                    ]
                ),
            ]
        ),
    )
    save("tableB.2_fever", fixed[["route", "mean_ms"]].assign(claims=n))
    s0 = y.max(1) <= y[:, 0] + 1e-12
    s2 = oracle > u[:, 0] + 1e-12
    other = pd.read_csv(data / "other_strata.csv")
    strata = []
    for label, mask in zip(other.query_stratum.unique(), [s0, ~(s0 | s2), s2]):
        strata.append(
            [
                "FEVER",
                n,
                label,
                mask.sum(),
                mask.mean(),
                (et - base)[mask].mean(),
                (et - base)[mask].sum() / n,
                (et - base).mean(),
            ]
        )
    save("figure4", pd.concat([other, pd.DataFrame(strata, columns=other.columns)]))
    save(
        "fever_S2",
        [
            dict(
                queries=s2.sum(),
                oracle_match=np.mean((oracle - et)[s2] <= 1e-12),
                stopped=np.mean(a["ET5"][s2] == 0),
            )
        ],
    )
    recovery = []
    for eps in [0, 0.02, 0.05]:
        gap = np.maximum(oracle - base - eps, 0).mean()
        regret = np.maximum(oracle - et - eps, 0).mean()
        recovery.append(100 * (1 - regret / gap))
    other = pd.read_csv(data / "other_tolerances.csv")
    other.loc[len(other)] = ["FEVER", *recovery[1:]]
    save("tableE.4", other)
    gap_table = pd.read_csv(data / "other_gaps.csv")
    gap_table.loc[len(gap_table)] = [
        "FEVER",
        base.mean(),
        base.mean(),
        et.mean(),
        oracle.mean(),
        *(2 * [(et - base).mean()]),
        *(2 * [recovery[0]]),
    ]
    gap_table.columns = [
        "task",
        "F_dev",
        "F_test",
        "router",
        "oracle",
        "gain_dev_points",
        "gain_test_points",
        "recovery_dev_pct",
        "recovery_test_pct",
    ]
    gap_table[["gain_dev_points", "gain_test_points"]] *= 100
    save("table11", gap_table)
    names = ["QPP5", "ET5", "ARR5_20260807"]
    tests = []
    for j, k in enumerate(names * 2):
        null = base if j < 3 else u @ cost_matched(cost.mean(0), cost[ix, a[k]].mean())
        d = chosen[k] - null
        seed = 2027095539 + 10000 * j
        samples = draws(np.bincount(g, weights=d), np.bincount(g), seed, 20000)
        p = min(1.0, 2 * (1 + min((samples <= 0).sum(), (samples >= 0).sum())) / 20001)
        lo, hi = np.quantile(samples, [0.025, 0.975])
        method = ["qpp", "native", "arr_primary"][j % 3]
        tests.append(
            [
                "fever",
                method + ("_vs_fixed" if j < 3 else "_vs_expected_cost_null"),
                d.mean(),
                lo,
                hi,
                p,
                1042,
                20000,
                seed,
                0.0,
                6,
            ]
        )
    other = pd.read_csv(data / "other_holm.csv")
    tests = pd.DataFrame(tests, columns=other.columns)
    order = tests.raw_p.sort_values().index
    tests.loc[order, "holm_p_within_task_family"] = np.minimum(
        1,
        np.maximum.accumulate(tests.raw_p.loc[order].to_numpy() * np.arange(6, 0, -1)),
    )
    family = pd.concat([other, tests], ignore_index=True)
    save("holm_tests", family)
    matched = family[family.contrast.str.endswith("_expected_cost_null")].copy()
    matched[["estimate", "ci_low", "ci_high"]] *= 100
    save(
        "tableE.1",
        matched.rename(
            columns={
                "estimate": "points",
                "ci_low": "low_points",
                "ci_high": "high_points",
            }
        ),
    )
    other = pd.read_csv(data / "other_policies.csv")
    task_rows = []
    for name, frame in other.groupby("task"):
        delta = 100 * frame.set_index("policy").delta_utility_vs_fixed
        arr = delta[delta.index.str.startswith("arr_seed_")]
        task_rows.append(
            [
                name,
                delta.qpp,
                delta.native_adaptive,
                arr.min(),
                arr.max(),
                delta.uniform_random_analytic,
            ]
        )
    task_rows.append(
        [
            "fever",
            100 * rows[1]["delta"],
            100 * rows[3]["delta"],
            summary[1]["min_points"],
            summary[1]["max_points"],
            100 * (u.mean() - base.mean()),
        ]
    )
    save(
        "table4",
        pd.DataFrame(
            task_rows,
            columns=[
                "task",
                "QPP_points",
                "router_points",
                "ARR_min_points",
                "ARR_max_points",
                "uniform_points",
            ],
        ),
    )
    curve = []
    for j in range(65):
        lam = j / 200
        route = (a["phat"] - lam * a["chat"]).argmax(1)
        ref = np.lexsort((np.arange(5), a["val_c"], -(a["val_e"] - lam * a["val_c"])))[
            0
        ]
        values = y - lam * cost
        d = values[ix, route] - values[:, ref]
        row = dict(
            task="FEVER",
            cost_profile="operator work",
            delta=d.mean(),
            reference=ROUTES[ref],
        )
        row["lambda"] = lam
        if j in (0, 4, 8, 16, 32, 64):
            row.update(contrast(d, g))
        curve.append(row)
    others = pd.read_csv(data / "other_curves.csv")
    totals = pd.read_csv(data / "supplied_groups.csv")
    assert len(totals) == 179 and totals.n.sum() == 2417
    for col in totals.columns[1:]:
        panel, weight = col.split("_")
        sel = (
            (others.task == "MuSiQue")
            & (others["lambda"] == float(weight))
            & others.cost_profile.str.startswith(
                "query" if panel == "C" else "development"
            )
        )
        np.testing.assert_allclose(
            others.loc[sel, "delta"].item(), totals[col].sum() / 2417, atol=1e-10
        )
        samples = draws(totals[col].to_numpy(), totals.n.to_numpy(), 20260734)
        others.loc[sel, ["low", "high"]] = np.quantile(samples, [0.025, 0.975])
    save("figure5", pd.concat([pd.DataFrame(curve), others], ignore_index=True))
