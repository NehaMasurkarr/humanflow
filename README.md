# HumanFlow

Explore international migrant stocks and US interstate movement on a 3D globe. Select a corridor to inspect its source records, compare reported totals across years, or switch to a heatmap to see which places account for the largest shares of a selection.

[Run locally](#local-setup) · [Model results](#model-results) · [Architecture](#architecture) · [Data sources](docs/datasets.md) · [Tests](#verification)

![HumanFlow globe with 2024 UN migrant stocks, corridor rankings and time controls](docs/images/globe.png)

| Incoming migrant stock | Historical comparison | National model results |
| --- | --- | --- |
| [![Heatmap with a logarithmic scale](docs/images/heatmap.png)](docs/images/heatmap.png) | [![Trend chart and coverage warning](docs/images/analytics.png)](docs/images/analytics.png) | [![India projection and annual backtest](docs/images/model-evaluation.png)](docs/images/model-evaluation.png) |

Screenshots show the full PostgreSQL snapshot. The quick start uses [official excerpts](tests/fixtures/README.md) with fewer routes and the complete annual model release.

## What the numbers mean

| Source | Coverage | Interpretation |
| --- | --- | --- |
| UN DESA | Eight reference dates, 1990–2024 | People living outside their country of origin at a point in time |
| US Census ACS | 2023 and 2024 | Survey estimates of interstate movers, with margins of error |
| IRS SOI | 2022–2023 filing transition | Matched returns and covered individuals, reported separately |
| World Bank WDI | 2015–2024 dashboard indicators and 1990–2024 modeling panel | Economic context and annual national net migration |

The [full import](docs/datasets.md#full-snapshot-coverage) includes **192,200 migration observations** and **8,680 economic observations**. These are record counts. Some cells are unavailable, and a single IRS route can have two measures. County records are available in the database. The US globe displays state-level routes.

Globe arcs connect representative geographic anchors. The [heatmap](docs/heatmap.md) and [analytics drawer](docs/analytics.md) query the matching database records independently of the visible arc page. Missing cells retain their status. ACS net estimates require complete inbound and outbound coverage.

## Model results

**How well does last year's national net migration predict next year's value?** The model learns the change from the latest observation using lagged migration, population, GDP per capita and unemployment. It adds the predicted change to the last observed level.

The annual panel contains 7,595 country-years across 217 economies. Four XGBoost configurations were compared on 2016–2019 validation MAE. The selected configuration was refit at each forecast origin using only training targets through that origin.

| Rolling evaluation, 2020–2024 | MAE (people) | RMSE (people) |
| --- | ---: | ---: |
| Last observation | 53,800 | 277,506 |
| Trailing three-year mean | 54,930 | **242,972** |
| XGBoost | **51,604** | 268,711 |

Across **1,085 equally weighted country-years**, XGBoost reduced MAE by **4.08%** relative to the last observation. The trailing mean had the lowest RMSE. XGBoost led on MAE in three of five years. See the [yearly breakdown](docs/machine-learning.md#error-by-target-year) and [release metadata and predictions](backend/assets/annual.json).

The **2025 projection** uses the 2024 cutoff and a revised historical data vintage. This retrospective evaluation cannot reproduce publication delays. The release has no calibrated prediction intervals or observed 2025 targets.

Bilateral routes have much shorter histories. HumanFlow compares chronological baselines and screens unusual changes in UN stocks. A flag invites investigation. It cannot establish an event or a cause. [Independent SQL verification](docs/validation/corridor-validation.json) found zero discrepancies across 9,348 latest UN corridor changes.

## Architecture

```mermaid
flowchart LR
  S[Official snapshots] --> V[Verify checksums and validate observations]
  V --> DB[(PostgreSQL active batch)]
  DB --> C[Offline corridor diagnostics]
  C --> A[Checksummed report]
  W[Annual WDI panel] --> M[Rolling XGBoost training]
  M --> R[Forecasts and backtests]
  UI[React dashboard] --> API[FastAPI]
  API --> DB
  API --> A
  API --> R
```

The ingestion pipeline validates a complete batch before switching the active snapshot in a transaction. Model training runs offline. The API checks that the corridor report matches the active batch and calculation code.

```mermaid
flowchart LR
  Q[Question and filters] --> L[LangGraph retrieval]
  L --> K[Keyword match]
  L --> O[Optional local Qwen classifier]
  K --> I[Validate intent and filters]
  O --> I
  I --> SQL[Parameterized analytics query]
  SQL --> E[Answer with rows and sources]
```

**Analytics → Ask** supports corridor and geography rankings, trends and complete ACS net estimates. Try “Top 3 corridors” or “How has migration changed over time?” The optional model chooses among supported labels. Server code constructs queries and calculates answers. See [local assistant setup and limitations](docs/architecture.md#local-assistant).

| Layer | Technology |
| --- | --- |
| Interface | React, TypeScript, Vite, Three.js, React Three Fiber, Recharts |
| API and storage | Python, FastAPI, Pydantic, psycopg, PostgreSQL |
| Data and modeling | pandas, openpyxl, XGBoost, scikit-learn |
| Query routing | LangGraph, optional Qwen via llama.cpp |
| Verification | pytest, Ruff, Vitest, Playwright, GitHub Actions |

## Local setup

Use Python 3.12, Node 24 and a running PostgreSQL 17 server. The commands assume a local role with database creation privileges and socket access. For password authentication see [.env.example](.env.example). Export backend settings in the shell. On macOS install the OpenMP runtime with `brew install libomp`.

From the repository root, start the demo API.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -c constraints.txt -e '.[dev,data]'
npm ci --prefix frontend
createdb humanflow_browser
export DATABASE_URL=postgresql:///humanflow_browser
python -m scripts.seed_browser_database
python -m ml.build
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Use a dedicated database ending in `_browser` for seeding. Run `createdb` once. The seed uses local excerpts, and the annual estimates are already included. In a second terminal run the following command from the root.

```sh
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5174 --strictPort
```

Open the [dashboard](http://127.0.0.1:5174) or [API explorer](http://127.0.0.1:8000/docs). Vite proxies `/api` to FastAPI. Select **Analytics → Models** to inspect corridor changes or choose a national economy independently of the globe year.

### Full database and retraining

Follow the [pipeline guide](docs/data-pipeline.md) to fetch, validate and load the full snapshot into a separate database. With `DATABASE_URL` pointing to that database, run the following commands before restarting the API.

```sh
python -m backend.sync_anchors
python -m ml.build
python -m scripts.verify_corridors
```

To retrain from the committed annual panel, run `OMP_NUM_THREADS=1 python -m ml.annual`. This replaces `backend/assets/annual.json`. Restart the API to reload it. Rebuilding the panel itself requires pinned source responses. See [annual panel provenance](docs/datasets.md#annual-modeling-panel) before refreshing any locks.

## Verification

Activate the virtual environment and use a separate test database. PostgreSQL tests skip when `TEST_DATABASE_URL` is absent.

```sh
createdb humanflow_test
export TEST_DATABASE_URL=postgresql:///humanflow_test
python -m ruff check .
python -m ruff format --check .
OMP_NUM_THREADS=1 python -m pytest
npm --prefix frontend run lint
npm --prefix frontend test
npm --prefix frontend run build
cd frontend
npx playwright install chromium
npm run test:browser
```

Browser tests expect the demo servers. To start them automatically, stop both servers first and run `CI=true npm run test:browser` from `frontend` with the virtual environment active and the demo `DATABASE_URL` exported. Desktop and mobile tests run in Chromium.

[CI](.github/workflows/ci.yml) also checks TypeScript, scans Git history with Gitleaks and audits dependencies with pip-audit and npm. [Python constraints](constraints.txt) pin the tested environment. Platform-specific dependencies can vary.

## Sources and attribution

See [datasets and reuse terms](docs/datasets.md), [NASA imagery and geographic anchors](docs/globe-assets.md), [boundary sources](docs/heatmap.md) and [system architecture](docs/architecture.md). Provider terms apply to the underlying data and imagery.
