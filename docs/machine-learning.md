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

### Error by target year

| Target | Persistence MAE | Trailing mean MAE | XGBoost MAE |
| --- | ---: | ---: | ---: |
| 2020 | 43,911 | 47,284 | 41,299 |
| 2021 | 29,252 | 36,695 | 27,406 |
| 2022 | 89,682 | 91,268 | 90,749 |
| 2023 | 73,157 | 54,720 | 69,811 |
| 2024 | 32,997 | 44,685 | 28,756 |

XGBoost had the lowest MAE in three years. Persistence performed best in 2022 and the trailing mean in 2023. Across the full test period the median absolute XGBoost error was 2,640 people and the 95th percentile was 213,523. Large errors have a disproportionate effect on RMSE. Metrics use unrounded predictions. Country histories round to whole people for display.

The [release](../backend/assets/annual.json) records the feature list, library versions, tuning trials, evaluation windows and error percentiles. The API lists supported ISO3 codes at `GET /v1/ml/economies`. The committed release is a retrospective exercise using a revised data vintage. Its 2025 estimate has no out-of-sample score in this panel.

## Bilateral corridors

```sh
python -m ml.build --report data/processed/corridor-evaluation.json
python -m scripts.verify_corridors
```

The builder reads a repeatable-read PostgreSQL snapshot and writes checksummed gzip JSON under `data/processed/ml`. The key includes calculation code, method version, source hashes and active batch. Rebuild after a data or method change. The SQL check compares the most recent UN changes to a separate window query. Use the full database to reproduce the published counts. Each API worker caches one report. Run one builder at a time.

UN DESA provides eight stock snapshots. For each consecutive pair, divide the stock difference by elapsed years. Compare that rate to at least four preceding uninterrupted rates using the [modified z-score](https://itl.nist.gov/div898/handbook/eda/section3/eda35h.htm). Flag absolute scores above 3.5 for review. A missing endpoint resets history. Zero median absolute deviation withholds the score. Revisions, boundary changes and multiple comparisons limit interpretation.

The [corridor audit](validation/corridor-evaluation.json) compares persistence and elapsed-year drift on 9,347 complete UN series with holdouts in 2010, 2015, 2020 and 2024. [SQL verification](validation/corridor-validation.json) covers the latest interval. Four holdouts cannot establish stable bilateral forecasts. Two ACS releases support descriptive changes only. One IRS transition cannot support change detection.

The read-only endpoints `/v1/ml/audit`, `/v1/ml/anomalies` and `/v1/ml/series` require mode, dataset_id, measure and year. Series requires both geographic IDs. See the running API's `/docs` for bounds and filters.
