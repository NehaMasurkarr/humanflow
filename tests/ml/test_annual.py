from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend.api.ml import annual_results
from backend.main import app
from ml import annual, panel
from pipelines.sources import digest


def test_annual_release():
    release = annual_results()
    assert release["summary"]["code"] == digest(Path(annual.__file__).read_bytes())
    trained = annual.train_annual()
    assert trained["summary"]["panel"] == release["summary"]["panel"]
    assert trained["countries"].keys() == release["countries"].keys()
    expected = release["summary"]
    summary = trained["summary"]
    assert summary["target_year"] == summary["cutoff"] + 1
    assert max(summary["validation_years"]) < min(summary["test_years"])
    for field in ("target_year", "test_years", "validation_years", "features", "config", "flags"):
        assert summary[field] == expected[field]
    assert summary["selected"] == pytest.approx(expected["selected"])
    for name, metrics in expected["metrics"].items():
        assert summary["metrics"][name] == pytest.approx(metrics)
        for year in expected["test_years"]:
            assert summary["yearly"][str(year)][name] == pytest.approx(
                expected["yearly"][str(year)][name]
            )
    for code, country in trained["countries"].items():
        stored = release["countries"][code]
        assert country["forecast"] == pytest.approx(stored["forecast"], abs=1)
        assert [row["year"] for row in country["history"]] == expected["test_years"]
        for row, original in zip(country["history"], stored["history"], strict=True):
            assert row["prediction"] == pytest.approx(original["prediction"], abs=1)
            for field in ("year", "actual", "flagged"):
                assert row[field] == original[field]
    flags = 0
    threshold = release["summary"]["selected"]["threshold"]
    for country in release["countries"].values():
        for row in country["history"]:
            error = abs(row["actual"] - row["prediction"])
            if abs(error - threshold) > 0.5:
                assert row["flagged"] == (error > threshold)
            flags += row["flagged"]
    assert flags == release["summary"]["flags"]
    assert trained["summary"]["holdouts"] == 1085
    assert trained["summary"]["forecasts"] == 217
    with TestClient(app) as client:
        assert client.get("/v1/ml/economies").json() == sorted(release["countries"])
        country = client.get("/v1/ml/annual?iso3=IND").json()
        assert country["forecast"] == release["countries"]["IND"]["forecast"]
        assert country["history"][-1]["year"] == expected["cutoff"]
        assert country["target_year"] == expected["target_year"]
        assert client.get("/v1/ml/annual?iso3=XXX").status_code == 404
        assert client.get("/v1/ml/annual?iso3=1").status_code == 422


def test_forward_features():
    panel = pd.read_csv(annual.DATA / "annual.csv")
    rows = annual.features(panel)
    cutoff = annual.features(panel[panel.year <= 2019])
    pd.testing.assert_frame_equal(rows.loc[cutoff.index, annual.FEATURES], cutoff[annual.FEATURES])
    assert cutoff[cutoff.year == 2019].actual.isna().all()


def test_changed_annual_input_preserves_release(snapshot_root, monkeypatch):
    data = snapshot_root / "data"
    lock = (panel.DATA / "annual.lock.json").read_bytes()
    (data / "annual.lock.json").write_bytes(lock)
    target = data / "annual.csv"
    target.write_bytes((panel.DATA / "annual.csv").read_bytes())
    original = digest(target.read_bytes())
    (data / "raw" / "SM.POP.NETM.json").write_bytes(b"truncated")
    monkeypatch.setattr(panel, "DATA", data)
    with pytest.raises(ValueError, match="pinned annual source"):
        panel.build_panel()
    assert (data / "annual.lock.json").read_bytes() == lock
    assert digest(target.read_bytes()) == original
