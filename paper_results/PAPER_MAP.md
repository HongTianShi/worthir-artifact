# Input and output map

Run `python paper_results/run.py`. Inputs are under `paper_results/data/`. CSV outputs under `paper_results/reproduced/paper/` follow the revised numbering. Match rows by their labels. One point equals 0.01 in raw utility. The file `validation.json` lists the outputs checked against the rounded manuscript values in `data/reported.json`. Table 2 checks route names. Numerical checks specify decimal places followed by values in output order. A null skips an unreported comparison.

| Item | Source and computation |
|---|---|
| Tables 2–3 | For both DL19 and DL20, Table 2 selects the best fixed routes by mean nDCG@10 and mean utility on 6,980 MS MARCO development queries (`msmarco_dev.parquet`, see `table2_development.csv`). Table 3 uses held-out topics in `topics.parquet` for disagreement rates, bootstrap intervals and regret. FiQA uses the eight saved route means in `fiqa.csv`. |
| Table 4 | FEVER uses action vectors from `fever.npz`. The other tasks use stored policy summaries in `other_policies.csv`. |
| Table 5 | `huo.parquet` pairs two depth policies within each ranking, input and query set. The replay computes utility at λ = 0.08 and resamples paired queries 10,000 times. `when.parquet` supplies the separate binary TREC comparison. |
| Tables 6A, 7 | `fever.py` evaluates the recorded choices against each claim's five route outcomes, resamples the 1,042 groups and summarizes five ARR seeds. Relative intervals recompute the reference mean for each draw. See also `fever_headline.csv`, `paired_policies.csv` and `arr_seeds.csv`. |
| Table 6B | The December binary refit uses the same 4090 outcomes. The default replay pairs `binary_frozen_decisions` with `binary_evaluator`. Optional refitting uses `binary_development`, `development_folds.csv` and `binary_routing`. |
| Table 8 | `nfcorpus.parquet` gives per-query nDCG, reciprocal rank and route and router times. Replay uses the ARR utility definition. |
| Table 9 | `generated.parquet` includes subquestion generation in elapsed time. Resampling uses 165 groups. The supplied-subquestion analysis uses 179 groups separately. |
| Tables 10A–B | `depth` and `compiled` contain selected actions on 2,000 questions. `wiki_contrasts.csv` also covers the nDCG@4 control and the separate supplied-candidate comparison in `structured`. The bootstrap seeds are 20260730 for corpus retrieval and 20261117 for supplied candidates. |
| Table 11 | FEVER uses claim-level utility and oracle choices. Other rows use saved fixed, adaptive and oracle summaries in `other_gaps.csv`. `depth_recovery.csv` gives the separate corpus retrieval result. |
| Table 12 | Saved route correlations from `route_correlations.csv`. The separate `structured_diagnostic.csv` computes AUC and recovery for 200 switches from `diagnostic.parquet`. |
| Table B.2 | Mean recorded elapsed times from `fever.npz` and `runtime.parquet`. FEVER uses 13,332 claims per route. 2Wiki uses 40 questions per fold per policy. |
| Table D.3 | Paired ARR means from `topic_arr` and `topics`. The reference text retains the published intervals. |
| Tables E.1–E.4 | FEVER expected-cost comparisons and near-tie sensitivity are recomputed. Other tasks use saved contrasts and tolerance summaries. Hard budgets and recurrence use `hard_budget.csv` and `recurrence.csv`. |
| Figures 2–5 | CSV outputs cover route means, FEVER permutations, utility contributions and sensitivity to λ. FEVER uses claim records. Other tasks use stored route means, group totals or curves. PNGs for Figures 1–5 are the manuscript images, copied without redrawing. Figure 2 has two image files. |

Table 1 and Tables A.1, A.2, B.1, D.1 and D.2 are reference text for the experimental settings. Copying a text or image file is not counted as a numerical check.
