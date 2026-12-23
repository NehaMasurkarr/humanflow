# Architecture

```mermaid
flowchart TD
    Sources[Official migration and WDI snapshots] --> Pipeline[Checksum verification and pandas validation]
    Pipeline --> DB[(PostgreSQL active batch)]
    DB --> Offline[Offline corridor diagnostics]
    Offline --> Artifacts[Versioned gzip JSON]
    WDI[Annual WDI panel] --> Train[Temporal tuning and XGBoost refits]
    Train --> Annual[Annual estimates and backtests]
    UI[React globe, heatmap and analytics drawer] --> API[FastAPI]
    API --> Graph[LangGraph retrieval and query planning]
    Graph --> Analytics[Validated analytics queries]
    API --> Analytics
    Analytics --> DB
    API --> Artifacts
    API --> Annual
```

The data pipeline publishes a validated batch transactionally. The API reads a consistent snapshot with a five-second statement timeout. Use a dedicated SELECT-only role for serving and a separate writer for ingestion. Production routing must strip the browser's `/api` prefix. Keep model weights and credentials outside the web root.

The Three.js renderer shares source, period, measure and geography filters with the analytics drawer. The heatmap aggregates independently of the current arc page. Selecting a geographic table row scopes Models and Ask to the incoming destination or outgoing origin. [Definitions](datasets.md), [boundary processing](heatmap.md) and [evaluation](phase-5.md) describe coverage.

## Local assistant

For full local inference install the optional runtime and download [Qwen2.5-0.5B-Instruct GGUF](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF) under its published license. Run from the repository root before starting FastAPI.

```sh
python -m pip install 'llama-cpp-python==0.3.38' --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu --only-binary=:all:
curl -fL https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf -o data/raw/qwen.gguf
echo '74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db  data/raw/qwen.gguf' | shasum -a 256 -c - && export HUMANFLOW_CHAT_MODEL="$PWD/data/raw/qwen.gguf"
```

If a wheel is unavailable, install a C++ toolchain and use `python -m pip install -e '.[chat]'`. Each API worker loads its own model on demand. Only use trusted weights.

`POST /v1/assistant` accepts a question and dashboard filters. LangGraph retrieves relevant examples by token overlap. Explicit labels bypass inference. For other supported questions the local model generates a grammar-constrained query label from the retrieved examples. Without configured weights, the highest lexical match is used. Unsupported questions can be misclassified. The response shows the chosen analysis, rows, source links and coverage caveats.

The query compiler resolves exact names or ISO3 codes after “from” and “to”, validates filters and dispatches to the same allowlisted SQL builders as the charts. Values are bound through psycopg. No request or model output is executed as SQL. Answer text uses retrieved values and deterministic differences. Results are limited to 20 rows. Question history lives in the drawer and clears when its scope changes.
