# 修订稿复算说明

在仓库根目录运行 `python paper_results/run.py`，完成后打开 `paper_results/reproduced/INDEX.md`。已有 NumPy、pandas 和 PyArrow 时可以加 `--use-current-python` 离线复算。默认程序读取 4090 保存的逐题结果和部分固定汇总，不需要显卡。旧稿数据保留在 `aug2026/`。

FEVER 五路 ExtraTrees 比固定 CE-100 提高 1.13 个效用点。50.21% 是算子工作量降幅。表 6B 的两种模型可用 `python paper_results/refit_binary.py` 单独重训，需要 scikit-learn 1.6.1。

# Replaying the revised WorthIR results

Run `python paper_results/run.py` at the root of the downloaded repository with Python 3.10–3.13. The first run installs the locked packages in a local virtual environment. With NumPy, pandas and PyArrow already installed, use `python paper_results/run.py --use-current-python` for offline replay.

Open [the result index](reproduced/INDEX.md) after the run. [PAPER_MAP.md](PAPER_MAP.md) identifies the input and computation for each table and figure. The replay uses saved actions and outcomes, including run `4090_full_20261125`. It needs no GPU or external corpus. It does not repeat model inference or measure new latencies.

At λ = 0.08, the FEVER five-route ExtraTrees gain over fixed CE-100 is **1.13 utility points** (95% CI 0.94 to 1.32). The 50.21% reduction measures operator work. CE-100 takes 176.56 ms on average in the recorded timing experiment. On 2Wiki-Retrieval, the depth policy gains 0.39 points with document-count cost and takes 143.39 ms versus 127.51 ms for fixed depth.

## Optional refit for Table 6B

With scikit-learn 1.6.1, NumPy, pandas and PyArrow installed, run:

```sh
python paper_results/refit_binary.py
```

The script uses the original five development folds, selects hyperparameters by utility, and refits QPP-Ridge and ExtraTrees on 6,000 claims. It saves the decisions before loading held-out outcomes and compares both action vectors with the recorded run on 13,332 claims. For another run, specify a fresh directory with `--output`.

The [August 2026 archive](aug2026/) preserves the previous submission. The current replay does not read that directory. For rebuilding retrieval routes with external resources, see [full_replay](full_replay/README.md).
