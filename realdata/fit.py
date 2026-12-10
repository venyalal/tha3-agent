"""Fit the simulator's log-log demand model to Dominick's cookies data.

Usage:  python -I realdata/fit.py DATA_DIR
DATA_DIR holds wcoo.csv and upccoo.csv (see results.md). Writes
results.md and fig_holdout.png next to this script. Raw data is never
copied into the repo.

Per UPC, on store-week rows:
    ln(units) = store effect + elasticity * ln(unit price) + deal_coef * deal
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parent
DEAL_CODES = ["B", "C", "S"]


def load(data_dir):
    """Clean store-week rows. Returns them and the row counts."""
    cols = ["STORE", "UPC", "WEEK", "MOVE", "QTY", "PRICE", "SALE", "OK"]
    parts, counts = [], {"raw": 0, "kept": 0}
    for chunk in pd.read_csv(data_dir / "wcoo.csv", usecols=cols, chunksize=1_000_000):
        counts["raw"] += len(chunk)
        good = (chunk.OK != 0) & (chunk.PRICE > 0) & (chunk.MOVE > 0) & (chunk.QTY > 0)
        chunk = chunk[good]
        counts["kept"] += len(chunk)
        parts.append(
            pd.DataFrame(
                {
                    "store": chunk.STORE.astype("int16"),
                    "upc": chunk.UPC,
                    "week": chunk.WEEK.astype("int16"),
                    "units": chunk.MOVE.astype("int32"),
                    "price": chunk.PRICE / chunk.QTY,
                    "deal": chunk.SALE.isin(DEAL_CODES).astype("int8"),
                }
            )
        )
    return pd.concat(parts, ignore_index=True), counts


def split_by_week(rows):
    """First 80% of this UPC's weeks for training, the rest for testing."""
    weeks = np.sort(rows.week.unique())
    cut = weeks[int(len(weeks) * 0.8)]
    train, test = rows[rows.week < cut], rows[rows.week >= cut]
    # A store never seen in training has no store effect, so it is not scored.
    return train, test[test.store.isin(train.store.unique())]


def fit(train):
    """Least squares with store effects (by within-store demeaning).

    Returns coefficients, week-clustered SEs, naive SEs and store intercepts.
    """
    data = pd.DataFrame(
        {"store": train.store, "y": np.log(train.units), "lp": np.log(train.price), "deal": train.deal}
    )
    means = data.groupby("store")[["y", "lp", "deal"]].mean()
    within = data[["y", "lp", "deal"]] - means.loc[data.store].to_numpy()
    X, y = within[["lp", "deal"]].to_numpy(), within.y.to_numpy()

    bread = np.linalg.inv(X.T @ X)
    beta = bread @ X.T @ y
    resid = y - X @ beta
    n, k, g = len(y), 2, train.week.nunique()

    naive = np.sqrt(np.diag(bread) * (resid @ resid) / (n - k - len(means)))
    scores = pd.DataFrame(X * resid[:, None]).groupby(train.week.to_numpy()).sum().to_numpy()
    scale = g / (g - 1) * (n - 1) / (n - k)
    clustered = np.sqrt(np.diag(bread @ (scores.T @ scores) @ bread) * scale)

    intercepts = means.y - means[["lp", "deal"]].to_numpy() @ beta
    return beta, clustered, naive, intercepts


def predict(rows, beta, intercepts):
    log_units = intercepts.loc[rows.store].to_numpy() + beta[0] * np.log(rows.price) + beta[1] * rows.deal
    return np.exp(log_units).to_numpy()


def baseline(train, test):
    """Mean units in the store's non-deal training weeks."""
    plain = train[train.deal == 0]
    by_store = plain.groupby("store").units.mean()
    return test.store.map(by_store).fillna(plain.units.mean()).to_numpy()


def mape(actual, pred):
    return np.mean(np.abs(actual - pred) / actual) * 100


def r2(actual, pred):
    return 1 - np.sum((actual - pred) ** 2) / np.sum((actual - actual.mean()) ** 2)


def evaluate(rows):
    train, test = split_by_week(rows)
    beta, se, naive_se, intercepts = fit(train)
    actual = test.units.to_numpy().astype(float)
    model, base = predict(test, beta, intercepts), baseline(train, test)

    # Duan smearing: rescales exp(log prediction) towards the mean.
    smear = np.mean(train.units / predict(train, beta, intercepts))

    weekly = pd.DataFrame(
        {"week": test.week.to_numpy(), "actual": actual, "model": model, "base": base}
    ).groupby("week").sum()
    result = {
        "n_train": len(train),
        "n_test": len(test),
        "train_weeks": f"{train.week.min()}-{train.week.max()}",
        "test_weeks": f"{test.week.min()}-{test.week.max()}",
        "deal_train": train.deal.mean() * 100,
        "deal_test": test.deal.mean() * 100,
        "elast": beta[0],
        "elast_se": se[0],
        "elast_naive": naive_se[0],
        "deal": beta[1],
        "deal_se": se[1],
        "deal_naive": naive_se[1],
        "smear": smear,
        "smear_mape": mape(actual, model * smear),
        "smear_r2": r2(actual, model * smear),
    }
    for level, a, m, b in [
        ("store", actual, model, base),
        ("chain", weekly.actual, weekly.model, weekly.base),
    ]:
        result[f"{level}_mape"], result[f"{level}_base_mape"] = mape(a, m), mape(a, b)
        result[f"{level}_r2"], result[f"{level}_base_r2"] = r2(a, m), r2(a, b)
    return result, weekly


def table(header, lines):
    return "\n".join(
        ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
        + ["| " + " | ".join(str(c) for c in line) + " |" for line in lines]
    )


def plot(results, weeklies):
    fig, axes = plt.subplots(len(results), 1, figsize=(10, 14))
    for ax, r, weekly in zip(axes, results, weeklies):
        weeks = np.arange(weekly.index.min(), weekly.index.max() + 1)
        w = weekly.reindex(weeks)  # missing weeks show as gaps
        ax.plot(weeks, w.actual, color="black", lw=1.6, label="actual")
        ax.plot(weeks, w.model, color="#0072B2", lw=1.4, label="log-log model")
        ax.plot(weeks, w.base, color="#D55E00", lw=1.4, ls="--", label="no-promotion baseline")
        ax.set_title(f"{r['name']} (UPC {r['upc']})", fontsize=11)
        ax.set_ylabel("units per week")
        ax.set_ylim(bottom=0)
        ax.grid(alpha=0.25)
    axes[0].legend(fontsize=9)
    axes[-1].set_xlabel("Dominick's week number (holdout only)")
    fig.suptitle("Holdout: weekly units summed over scored stores", fontsize=13)
    fig.tight_layout(rect=(0, 0, 1, 0.98))
    fig.savefig(OUT / "fig_holdout.png", dpi=120)


def write_report(results, counts):
    wins = {}
    for level in ["store", "chain"]:
        wins[level + "_mape"] = sum(r[level + "_mape"] < r[level + "_base_mape"] for r in results)
        wins[level + "_r2"] = sum(r[level + "_r2"] > r[level + "_base_r2"] for r in results)

    def scores(level):
        return table(
            ["UPC", "model MAPE %", "baseline MAPE %", "model R2", "baseline R2"],
            [
                [r["upc"], f"{r[level + '_mape']:.1f}", f"{r[level + '_base_mape']:.1f}",
                 f"{r[level + '_r2']:.3f}", f"{r[level + '_base_r2']:.3f}"]
                for r in results
            ],
        )

    items = table(
        ["UPC", "item", "units (all weeks)", "train weeks", "test weeks", "train / test rows", "deal rows % train / test"],
        [
            [r["upc"], r["name"], f"{r['units']:,}", r["train_weeks"], r["test_weeks"],
             f"{r['n_train']:,} / {r['n_test']:,}", f"{r['deal_train']:.1f} / {r['deal_test']:.1f}"]
            for r in results
        ],
    )
    coefs = table(
        ["UPC", "price elasticity", "SE clustered (naive)", "deal coefficient", "SE clustered (naive)"],
        [
            [r["upc"], f"{r['elast']:.3f}", f"{r['elast_se']:.3f} ({r['elast_naive']:.3f})",
             f"{r['deal']:.3f}", f"{r['deal_se']:.3f} ({r['deal_naive']:.3f})"]
            for r in results
        ],
    )
    smear = table(
        ["UPC", "smearing factor", "model MAPE %", "model R2"],
        [[r["upc"], f"{r['smear']:.3f}", f"{r['smear_mape']:.1f}", f"{r['smear_r2']:.3f}"] for r in results],
    )

    report = f"""# Log-log demand model on Dominick's cookies

## Data and terms of use
Dominick's Finer Foods scanner data, cookies category (movement file `wcoo`, UPC file `upccoo`),
downloaded on 2026-12-10 as CSV from the James M. Kilts Center page
<https://www.chicagobooth.edu/research/kilts/research-data/dominicks> (no login). Codebook:
"Dominick's Data Manual and Codebook", Kilts Center, linked from the same page.

Terms as stated on that page: "These data are for academic research purposes only. Users must
acknowledge in their working papers and/or publications the Kilts Center for Marketing at the
University of Chicago Booth School of Business."

**Acknowledgement:** data provided by the James M. Kilts Center for Marketing, University of
Chicago Booth School of Business. Used here for academic coursework. No raw or row-level data is
in this repository.

## Method
- Rows: {counts['raw']:,} raw, {counts['kept']:,} kept after dropping OK = 0 and non-positive price, movement or quantity.
- Unit price = PRICE / QTY; units = MOVE; deal = 1 if SALE is B, C or S.
- No summing before fitting: one row per store, week and UPC. The model is fitted separately per UPC
  with **store fixed effects**: ln(units) = store effect + elasticity * ln(price) + coefficient * deal.
- Top 5 UPCs by total units. Split by time: the first 80% of each UPC's weeks train, the last 20% test.
  Test rows from stores with no training data are not scored.
- SEs are clustered by week (stores share prices and shocks within a week). Naive SEs are in brackets
  and ignore that. There is no clustering by store.
- Baseline: the store's mean units in its non-deal training weeks.
- Predictions are exp(fitted log units). The test uses the actual price and deal flag of each test week.
- Chain-week scores sum predictions and actuals over the scored stores in each week.

## Items
{items}

## Coefficients (training weeks)
{coefs}

## Holdout, store-week level
The model has lower MAPE than the baseline on {wins['store_mape']} of 5 UPCs and higher R2 on {wins['store_r2']} of 5.

{scores('store')}

## Holdout, chain-week level
The model has lower MAPE on {wins['chain_mape']} of 5 UPCs and higher R2 on {wins['chain_r2']} of 5.

{scores('chain')}

A negative R2 means the forecast is worse than using the test-period mean.

## Sensitivity: retransformation
exp(fitted log) tends to under-predict mean units. Store-week scores with Duan's smearing factor
(estimated on training rows):

{smear}

![holdout](fig_holdout.png)

## Limits
- The baseline is weak: it ignores the price and deal flag of the test week, which the model is given.
  Beating it shows that price and deal information helps, not that the model forecasts well.
- The model misses many promotion peaks, mostly too low (see the figure), and its store-week errors are large.
- Rows with zero sales are dropped (log of zero), so predictions are conditional on at least one sale.
- The codebook warns that the SALE flag is not always set when there is a promotion, so some deals are
  counted as non-deal weeks.
- Price and deal timing are chosen by the retailer, so the coefficients are not causal estimates.
- No display, feature, season, holiday, trend, lagged-price or competing-product terms.
- This differs from `src/tools/simulator.py`, which fits one pooled regression per product with display
  and Ramadan flags and no store effects, on synthetic data. This checks the log-log form, not the
  simulator's output.

## Reproduce
Download `wcoo.zip` (movement CSV) and `upccoo.csv` from the page above into one directory outside
the repository, unzip, then run `python -I realdata/fit.py DATA_DIR`. Needs numpy, pandas and
matplotlib (matplotlib was installed into `.venv` for this; numpy and pandas were not upgraded).
"""
    (OUT / "results.md").write_text(report)


def main(data_dir):
    rows, counts = load(data_dir)
    names = pd.read_csv(data_dir / "upccoo.csv", encoding="latin-1").set_index("UPC")
    top = rows.groupby("upc").units.sum().nlargest(5)

    results, weeklies = [], []
    for upc, units in top.items():
        result, weekly = evaluate(rows[rows.upc == upc])
        name = f"{names.DESCRIP[upc]} {names.SIZE[upc]}".replace("|", "/")
        results.append({"upc": upc, "name": name, "units": units, **result})
        weeklies.append(weekly)
    plot(results, weeklies)
    write_report(results, counts)
    print((OUT / "results.md").read_text())


if __name__ == "__main__":
    main(Path(sys.argv[1]))
