# API response fixtures

The globe, analytics and heatmap JSON files capture FastAPI responses from the full PostgreSQL snapshot. Preserve filters, units, source hashes, batch IDs and boundary provenance when refreshing them. Globe corridors use two rows per page and geography requests use a limit of 250. The empty globe response uses a minimum value of 1,000,000,000,000.

Component tests mock transport and the renderer. Playwright exercises the renderer against the [official excerpts](../../../../tests/fixtures/README.md). See [dataset definitions](../../../../docs/datasets.md) and [geographic attribution](../../../../docs/globe-assets.md).
