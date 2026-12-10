# Log-log demand model on Dominick's cookies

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
- Rows: 13,447,807 raw, 7,568,429 kept after dropping OK = 0 and non-positive price, movement or quantity.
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
| UPC | item | units (all weeks) | train weeks | test weeks | train / test rows | deal rows % train / test |
|---|---|---|---|---|---|---|
| 4400000551 | NABISCO CHIPS AHOY 18 OZ | 3,015,123 | 1-321 | 322-399 | 25,227 / 6,076 | 26.7 / 30.0 |
| 4400000720 | NABISCO OREO SANDWIC 20 OZ | 2,835,229 | 1-321 | 322-399 | 25,204 / 6,072 | 24.9 / 25.3 |
| 4400000516 | NABISCO  OREO CRM SA 16 OZ | 1,134,831 | 1-321 | 322-399 | 25,173 / 6,023 | 19.2 / 5.1 |
| 3010021196 | $KEEBLER CHIPS DELUX 18 OZ | 850,208 | 1-321 | 322-399 | 24,966 / 6,058 | 29.6 / 35.4 |
| 1470001110 | SALERNO BUTTER COOKI 16 OZ | 841,943 | 1-321 | 322-399 | 25,185 / 6,069 | 16.3 / 13.2 |

## Coefficients (training weeks)
| UPC | price elasticity | SE clustered (naive) | deal coefficient | SE clustered (naive) |
|---|---|---|---|---|
| 4400000551 | -3.100 | 0.168 (0.020) | 0.112 | 0.047 (0.008) |
| 4400000720 | -3.834 | 0.173 (0.022) | 0.178 | 0.057 (0.009) |
| 4400000516 | -3.929 | 0.464 (0.042) | 0.359 | 0.082 (0.012) |
| 3010021196 | -3.902 | 0.180 (0.027) | 0.235 | 0.063 (0.011) |
| 1470001110 | -3.743 | 0.519 (0.045) | 0.042 | 0.110 (0.011) |

## Holdout, store-week level
The model has lower MAPE than the baseline on 5 of 5 UPCs and higher R2 on 5 of 5.

| UPC | model MAPE % | baseline MAPE % | model R2 | baseline R2 |
|---|---|---|---|---|
| 4400000551 | 33.8 | 97.8 | 0.474 | 0.046 |
| 4400000720 | 41.1 | 138.3 | 0.163 | 0.008 |
| 4400000516 | 88.7 | 171.2 | 0.490 | 0.005 |
| 3010021196 | 58.3 | 145.8 | 0.347 | -0.006 |
| 1470001110 | 37.4 | 66.4 | 0.499 | -0.003 |

## Holdout, chain-week level
The model has lower MAPE on 5 of 5 UPCs and higher R2 on 5 of 5.

| UPC | model MAPE % | baseline MAPE % | model R2 | baseline R2 |
|---|---|---|---|---|
| 4400000551 | 19.6 | 82.3 | 0.523 | 0.000 |
| 4400000720 | 20.1 | 107.3 | 0.171 | -0.009 |
| 4400000516 | 33.1 | 93.8 | 0.558 | 0.003 |
| 3010021196 | 31.5 | 94.6 | 0.421 | -0.020 |
| 1470001110 | 28.4 | 39.8 | 0.554 | -0.032 |

A negative R2 means the forecast is worse than using the test-period mean.

## Sensitivity: retransformation
exp(fitted log) tends to under-predict mean units. Store-week scores with Duan's smearing factor
(estimated on training rows):

| UPC | smearing factor | model MAPE % | model R2 |
|---|---|---|---|
| 4400000551 | 1.158 | 40.1 | 0.542 |
| 4400000720 | 1.267 | 54.4 | 0.196 |
| 4400000516 | 1.225 | 119.2 | 0.477 |
| 3010021196 | 1.266 | 72.7 | 0.419 |
| 1470001110 | 1.123 | 37.2 | 0.548 |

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
