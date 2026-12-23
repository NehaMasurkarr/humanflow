# HumanFlow frontend

Use Node 24 and follow the [local setup](../README.md#local-setup). Vite proxies `/api` to FastAPI on port 8000. Override `API_PROXY_TARGET` in `.env.local` for another backend.

- `src/globe` renders Earth, arcs and particles with React Three Fiber.
- `src/heatmap` handles polygon lookup, layers and geographic detail.
- `src/analytics` contains the lazy-loaded drawer, charts, CSV exports, model results and assistant.
- `src/lib` defines API state and contracts. `App.tsx` owns shared filters and selection.

See [asset attribution](../docs/globe-assets.md) and [browser tests](../README.md#verification).
