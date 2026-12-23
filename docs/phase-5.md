# Forecasting and change detection

## Annual national net migration

The [annual panel](../data/annual.csv) contains 7,595 country-years across 217 World Bank economies for 1990–2024. The target is signed annual net migration in people. National totals and bilateral stock differences have different definitions.

```sh
OMP_NUM_THREADS=1 python -m ml.annual
```

Training checks the [panel digest](../data/annual.lock.json), then writes [estimates and metrics](../backend/assets/annual.json). Restart FastAPI to load a new release. `GET /v1/ml/annual?iso3=IND` returns annual backtests, flags, the experimental 2025 projection and evaluation summary.

At origin year t, features are net migration at t and t−1, the last change, trailing three-year mean, population, net migration per resident, GDP per capita and unemployment. The model predicts next year's change with absolute-error loss. Add it to the last observation to obtain the projected level. Missing economic inputs follow XGBoost's missing-value branches.

An expanding training window uses only targets available through t. Validation on 2016–2019 selected depth 5 and 100 trees from depths 2 and 5 and tree counts 40 and 100. The minimum validation MAE was 36,594. The learning rate is 0.05, seed 42, with single-thread histogram trees. Refit each year with fixed hyperparameters.

| Rolling test, 2020–2024 | MAE (people) | RMSE (people) |
| --- | ---: | ---: |
| Last observation | 53,800 | 277,506 |
| Three-year mean | 54,930 | 242,972 |
| XGBoost | 51,604 | 268,711 |

Across 1,085 equally weighted country-years, XGBoost minimized MAE and the trailing mean minimized RMSE. The 95th percentile of absolute validation residuals (153,145 people, rounded) flagged 71 test observations. This pooled screen favors large countries. Flags require review. No event labels are available to measure detection accuracy.

These are revised historical data. Reporting lags and future revisions could change performance in real time. Five test years provide limited evidence about shocks. The 217 projections for 2025 use observations through 2024 and have no calibrated intervals.

## Bilateral corridors

```sh
python -m ml.build --report docs/phase-5-audit.json
```

The builder reads a repeatable-read PostgreSQL snapshot and writes checksummed gzip JSON under `data/processed/ml`. The key includes calculation code, method version, source hashes and active batch. Rebuild after a data or method change. Each API worker caches one report. Run one builder at a time.

UN DESA provides eight stock snapshots. For each consecutive pair, divide the stock difference by elapsed years. Compare that rate to at least four preceding uninterrupted rates using the [modified z-score](https://itl.nist.gov/div898/handbook/eda/section3/eda35h.htm). Flag absolute scores above 3.5 for review. A missing endpoint resets history. Zero median absolute deviation withholds the score. Revisions, boundary changes and multiple comparisons limit interpretation.

The [corridor audit](phase-5-audit.json) compares persistence and elapsed-year drift on 9,347 complete UN series with holdouts in 2010, 2015, 2020 and 2024. [SQL verification](phase-5-verification.json) covers the latest interval. Four holdouts cannot establish stable bilateral forecasts. Two ACS releases support descriptive changes only. One IRS transition cannot support change detection.

The read-only endpoints `/v1/ml/audit`, `/v1/ml/anomalies` and `/v1/ml/series` require mode, dataset_id, measure and year. Series requires both geographic IDs. See the running API's `/docs` for bounds and filters.
