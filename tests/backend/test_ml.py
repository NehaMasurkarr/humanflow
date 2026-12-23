"""Offline artifacts and APIs verified against genuine official PostgreSQL excerpts."""

import hashlib

from backend.services.globe import get_repository
from ml.build import build


def test_ml_artifact_and_api(globe_client, tmp_path, monkeypatch):
    client = globe_client
    repository = client.app.dependency_overrides[get_repository]()
    monkeypatch.setenv("HUMANFLOW_ML_ARTIFACT_DIR", str(tmp_path))
    manifest = build(repository.connection, tmp_path)
    folder = tmp_path / manifest["artifact_id"]
    first = (folder / "report.json.gz").read_bytes()
    assert build(repository.connection, tmp_path) == manifest
    assert (folder / "report.json.gz").read_bytes() == first
    assert hashlib.sha256(first).hexdigest() == manifest["sha256"]
    filters = dict(mode="global", dataset_id="un_stock_2024", year=2024, measure="stock_persons")
    audit = client.get("/v1/ml/audit", params=filters)
    assert audit.status_code == 200
    assert audit.json()["audit"]["forecast_supported_series"] == 0
    page = client.get("/v1/ml/anomalies", params=filters).json()
    assert page["score_threshold"] == 3.5
    assert page["total"] > 0 and len(page["items"]) <= 10
    item = page["items"][0]
    scoped = dict(filters, origin_id=item["origin_id"], destination_id=item["destination_id"])
    report = client.get("/v1/ml/series", params=scoped).json()
    assert report["evaluation"]["forecasts"] == []
    values = repository.connection.execute(
        "SELECT year_end,value FROM humanflow.migration_current "
        "WHERE dataset_id=%s AND origin_id=%s AND destination_id=%s ORDER BY year_end",
        (filters["dataset_id"], item["origin_id"], item["destination_id"]),
    ).fetchall()
    assert report["history"][-1]["value"] == int(values[-1]["value"])
    assert item["absolute_change"] == int(values[-1]["value"] - values[-2]["value"])
    earlier = client.get("/v1/ml/series", params=dict(scoped, year=2010)).json()
    assert max(p["year"] for p in earlier["history"]) == 2010
    assert earlier["evaluation"]["folds"] == earlier["evaluation"]["models"] == []
    later = client.get("/v1/ml/series", params=dict(scoped, year=2015)).json()
    for metric in later["evaluation"]["models"]:
        assert metric["holdouts"] == len(later["evaluation"]["folds"]) == 2
    flagged = client.get("/v1/ml/anomalies", params=dict(filters, only_flagged=True)).json()
    assert all(i["flagged"] for i in flagged["items"])
    for update in (
        dict(year=2021),
        dict(mode="us"),
        dict(measure="acs_movers"),
        dict(origin_id="state:06"),
        dict(limit=51),
        dict(order="p_value"),
        dict(unknown="x"),
    ):
        assert client.get("/v1/ml/anomalies", params=dict(filters, **update)).status_code == 422
    assert client.get("/v1/ml/series", params=filters).status_code == 422
    acs = client.get(
        "/v1/ml/anomalies",
        params=dict(mode="us", dataset_id="census_acs_2024", year=2024, measure="acs_movers"),
    ).json()
    assert all(i["robust_score"] is None and not i["flagged"] for i in acs["items"])
    irs = client.get(
        "/v1/ml/anomalies",
        params=dict(mode="us", dataset_id="irs_state_2223", year=2023, measure="tax_returns"),
    ).json()
    assert irs["total"] == 0
    (folder / "report.json.gz").write_bytes(b"invalid")
    assert client.get("/v1/ml/audit", params=filters).status_code == 503


def test_missing_artifact_is_explicit(globe_client, tmp_path, monkeypatch):
    monkeypatch.setenv("HUMANFLOW_ML_ARTIFACT_DIR", str(tmp_path))
    result = globe_client.get(
        "/v1/ml/audit",
        params=dict(mode="global", dataset_id="un_stock_2024", year=2024, measure="stock_persons"),
    )
    assert result.status_code == 503
    assert "ml.build" in result.json()["detail"]
