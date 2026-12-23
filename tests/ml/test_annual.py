from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend.api.ml import annual_results
from backend.main import app
from ml import annual
from pipelines.sources import digest


def test_annual_release():
    release = annual_results()
    assert release["summary"]["code"] == digest(Path(annual.__file__).read_bytes())
    trained = annual.train_annual()
    assert trained["summary"]["holdouts"] == 1085
    assert trained["summary"]["forecasts"] == 217
    assert trained["summary"]["metrics"]["xgboost"]["mae"] == pytest.approx(
        release["summary"]["metrics"]["xgboost"]["mae"], rel=0.01
    )
    with TestClient(app) as client:
        country = client.get("/v1/ml/annual?iso3=IND").json()
        assert country["forecast"] == release["countries"]["IND"]["forecast"]
        assert country["history"][-1]["year"] == 2024
        assert client.get("/v1/ml/annual?iso3=XXX").status_code == 404
        assert client.get("/v1/ml/annual?iso3=1").status_code == 422


def test_forward_features():
    panel = pd.read_csv(annual.DATA / "annual.csv")
    rows = annual.features(panel)
    cutoff = annual.features(panel[panel.year <= 2019])
    pd.testing.assert_frame_equal(rows.loc[cutoff.index, annual.FEATURES], cutoff[annual.FEATURES])
    assert cutoff[cutoff.year == 2019].actual.isna().all()
