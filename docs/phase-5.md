# Phase 5: migration diagnostics and forecasting feasibility

## Scope and scientific decision

The audit uses the active Phase 2 PostgreSQL snapshot, not generated migration observations. No extra historical sources are silently acquired or substituted. UN DESA has eight mid-year stock snapshots (1990–2024), ACS has two one-year survey releases (2023, 2024), and IRS has a single filing-year transition (2022→2023). County IRS data remain outside the state/country globe's ML scope. Known IRS matching-method changes rule out extrapolating across unreviewed earlier releases. Acquiring more releases would require a separate source/methodology and geographic-comparability review; adding heterogeneous records solely to increase training size is not justified.

**No geographic series is approved for forward forecasting.** The feature intentionally returns no future predictions or uncertainty intervals. Four UN chronological holdouts do not establish reliability, stability, or interval calibration. ACS and IRS cannot even support the minimum baseline backtest. XGBoost, SHAP, economic feature attribution, and causal claims are therefore not used. There is no trained complex model to explain. Historical baseline predictions are evaluation outputs, never future observations.

## Change detection

Each published bilateral corridor is aligned to the source family's actual reference periods, preserving null/missing/suppressed/unpublished cells. Missing endpoints prevent a change calculation and reset the reference baseline. Omitted observations are not zero. Percentage changes from an observed zero are undefined, not infinite.

For UN stocks, report the signed absolute stock difference and percentage change, plus `(current stock - previous stock) / elapsed years` as a **stock-change comparison rate**, not an annual migration flow. This handles the four-year 2020→2024 interval alongside earlier five-year gaps. After at least four previous valid consecutive changes, calculate `0.6745 × (rate − median(previous rates)) / MAD(previous rates)`. Only earlier intervals enter that reference set; the candidate and later observations do not. Flag `|score| > 3.5` as an exploratory review candidate. Zero MAD withholds the score. Four to six reference intervals are very few: these scores are unstable screening diagnostics, not p-values, confidence levels, or significance tests. Multiple testing across thousands of corridors prevents interpreting a flag count as a confirmed event count. No statistical-significance ranking is claimed.

The method follows [NIST's modified z-score description](https://itl.nist.gov/div898/handbook/eda/section3/eda35h.htm). The minimum history and chronological reference policy are conservative application choices, not a NIST guarantee. Rank by absolute robust score or absolute change magnitude; retain the sign and denominator in the explanation.

ACS changes are descriptive only. Published 90% MOEs remain attached to history points, but covariance is unavailable, so no change significance or combined uncertainty is asserted. IRS has no previous transition and yields an explicit empty temporal comparison. Missing-data artifacts are explicitly excluded from flags; known source/method boundaries are kept separate. UN source-country birthplace/citizenship differences, revisions, estimation changes, geopolitical changes, and reporting artifacts cannot be automatically distinguished from real change by eight values. Every scored change requires human source review. Flags must never be described as confirmed migration shocks.

## Baseline evaluation and explainability

Complete UN corridor series are evaluated with expanding chronological origins: train through 2005, 2010, 2015, and 2020; evaluate 2010, 2015, 2020, and 2024 respectively. Each fold has at least four earlier observations and uses actual elapsed years, not an assumed annual cadence. No random splits, interpolation, future features, or cross-corridor pooling are used.

- **Naïve:** predict the last training observation. Its only input is the latest observed stock.
- **Elapsed-year drift:** slope is `(last training stock − first training stock) / elapsed training years`; add slope × actual holdout horizon to the last observation, clipping the baseline at zero. Inputs and fold predictions are inspectable. A negative underlying slope is allowed; migration measurements remain nonnegative.

Report MAE and RMSE in the source unit and sMAPE in percent, defined as `200 × |prediction − actual| / (|prediction| + |actual|)`, with both zero defined as zero. MAPE is avoided because observed zeros exist. Four folds per complete UN series permit comparisons of these simple hindcasts, not model selection for production forecasts. Aggregate metrics weight each complete corridor equally; very large corridors dominate squared errors. Series-specific metrics and individual fold values should be consulted. Metrics use revised historical data from the current edition and are not a real-time vintage backtest.

See [chronological evaluation guidance](https://otexts.com/fpp3/tscv.html) and [forecast accuracy definitions](https://otexts.com/fpp3/accuracy.html). The machine-readable [full-data audit](phase-5-audit.json) records source hashes, model version, coverage, flag counts, and measured baseline results. The audit covers the full release; a selected series view truncates history, changes, and evaluation folds at the selected reference year.

## Reproducible offline artifacts

```sh
# Activate the existing Python 3.12 environment with dev/data dependencies.
export DATABASE_URL='postgresql://.../humanflow'
python -m ml.build --report docs/phase-5-audit.json
# Then start the API normally. It never builds/trains artifacts during requests.
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

`ml/methods.py` contains deterministic pure calculations; `ml/build.py` reads one repeatable-read, read-only PostgreSQL snapshot. Checksummed gzip JSON artifacts live under ignored `data/processed/ml/<artifact-id>/`, with a JSON manifest. No executable pickle is loaded. Artifact identity includes method version, code digest, active dataset batch IDs, and official source hashes. The summary manifest is versioned in Git; large artifacts/raw data stay outside Git. Rebuilding unchanged inputs produces identical bytes. `--output` and `HUMANFLOW_ML_ARTIFACT_DIR` support deployments/tests. Build one artifact per active data snapshot before serving; a missing/stale/corrupt artifact returns 503 with a rebuild instruction, never a silent fallback.

The API keeps at most one decoded artifact in an in-process LRU cache, keyed by path, modification timestamp, and SHA-256. This is a small-project artifact store, not distributed model serving. Every worker retains its own copy; budget memory accordingly and rebuild after a source or code change. Concurrent builders for the same output root are not supported. JSON outputs include version, artifact ID, dataset/source provenance, units, and actual reporting periods. No schema migration or observation mutation is required.

## API

All endpoints require `mode`, `dataset_id`, `year`, and `measure`; optional origin/destination IDs, minimum current observation value, `only_flagged`, `order=score|magnitude`, `limit=1..50`, `offset=0..20000`. Unknown arguments, incompatible source/measure/year/mode, and wrong-level geographic IDs return 422. Sources are never pooled: ACS is the explicitly reviewed 2023/2024 one-year family; IRS remains separate.

- `GET /v1/ml/audit`: source-family full-release coverage, feasibility decision, baseline summary metrics and provenance.
- `GET /v1/ml/anomalies`: bounded, filtered, ranked changes for the selected reporting year, with score inputs, signed changes, statuses, and explanations. Insufficient data is descriptive, not an anomaly. Thresholds never change the history used for scoring.
- `GET /v1/ml/series`: requires both geographic IDs; returns the published corridor history, changes, offline chronological baseline results through the selected year, and an explicit unsupported forward-forecast decision.

The default limit is ten; large per-corridor histories/artifacts are never sent to the browser. Geography filters use the existing verified dimension. Requests validate the artifact against the active database catalog inside the existing read-only transaction.

## Verification and visual review

Tests cover arithmetic, zero denominators, missing chains, zero dispersion, score lookahead, fold leakage, elapsed-year drift, metrics, unsupported inference, deterministic builds, corruption/missing artifacts, PostgreSQL agreement, API validation, and earlier phases. CI builds the offline artifact after seeding its genuine official excerpts. Final UI interaction/browser checks and publication are completed after approval of the proposed addition inside the existing analytics drawer. Existing Earth assets, lighting, heatmap behavior, layout, and animations remain the approved design; no Phase 6 or Phase 7 work is included.

### Current implementation checkpoint

The backend/offline implementation passes 110 Python tests, Ruff lint and formatting; the unchanged frontend passes 29 unit tests, ESLint, TypeScript, production build, and all 14 desktop/mobile browser regressions. Independent PostgreSQL `LAG(value)` verification matches all 9,348 latest UN corridor changes (zero mismatches), including 1,538 exploratory 2024 flags; see [verification evidence](phase-5-verification.json). Across all eligible UN periods there are 5,412 flags.

The Phase 5 drawer tab and anomaly-to-globe interaction await approval of the design proposal. No Phase 5 frontend changes, commits, push, or remote CI run have been made at this checkpoint. Existing visuals remain unchanged. The proposed addition is one “Anomalies & forecasts” tab inside the existing analytics drawer, using current styling/mobile behavior, with ranked changes, historical charts, baseline metrics, feasibility/explanations, and selection of an existing globe corridor.
