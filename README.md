# HumanFlow

HumanFlow maps UN migrant stocks, Census ACS interstate movers and IRS filing transitions on a 3D globe. The analytics drawer shares filters with the globe and heatmap. It includes rankings, comparisons, CSV exports, corridor diagnostics, annual World Bank net migration projections and a question interface.

## Local setup

Use Python 3.12, PostgreSQL 17 and Node 24. Start PostgreSQL with a local role allowed to create databases. On macOS install the OpenMP runtime with `brew install libomp` for XGBoost.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[dev,data]'
npm ci --prefix frontend
createdb humanflow_browser
export DATABASE_URL=postgresql:///humanflow_browser
python scripts/seed_browser_database.py
python -m ml.build
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

In another terminal run `npm --prefix frontend run dev -- --host 127.0.0.1 --port 5174 --strictPort`. Open [the dashboard](http://127.0.0.1:5174) or [API docs](http://127.0.0.1:8000/docs). The development server proxies `/api` to FastAPI. Export backend settings in the shell. See [.env.example](.env.example) for password-based connections.

This setup uses genuine [official excerpts](tests/fixtures/official) for the globe and the full annual panel for projections. For the complete globe, follow the [pipeline instructions](docs/data-pipeline.md) in a separate database, run `python -m backend.sync_anchors`, then rebuild diagnostics with `python -m ml.build`. Live provider revisions may require a reviewed source lock refresh.

## Analytics

- Select a route or a row in the heatmap geographic table, then open **Analytics → Models** for scoped changes. Select an economy for the 2025 national net migration projection using 1990–2024 observations. Country projections cannot be interpreted as bilateral flows or US state estimates.
- **Analytics → Ask** supports top corridors, origins, destinations, trends and complete ACS net estimates. Try “Top 3 corridors” or “How has migration changed over time?” Set the reporting year in the drawer. Each question uses the current filters independently.
- For local model routing, follow [assistant setup](docs/architecture.md#local-assistant). Explicit analysis labels use keyword retrieval. Other supported questions use Qwen when configured and keyword retrieval otherwise. SQL and calculations remain server-side in both modes.

## Verification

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

Browser tests use the two running servers. To start them automatically, stop both servers and run `CI=true npm run test:browser` with the virtual environment active and `DATABASE_URL` exported.

See [architecture](docs/architecture.md), [datasets and licenses](docs/datasets.md), [globe assets](docs/globe-assets.md), [heatmaps](docs/heatmap.md), [analytics](docs/phase-4-analytics.md) and [model training and evaluation](docs/phase-5.md).
