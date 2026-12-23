"""Read-only, versioned offline ML diagnostics. APIs never train or extrapolate."""

import gzip
import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from backend.models import Mode
from backend.services.globe import GlobeRepository, get_repository
from ml.build import ROOT, artifact_key
from ml.methods import THRESHOLD, evaluate

router = APIRouter(prefix="/v1/ml", tags=["migration diagnostics"])
Repository = Annotated[GlobeRepository, Depends(get_repository)]


class MLFilters(BaseModel):
    model_config = {"extra": "forbid"}
    mode: Mode
    dataset_id: str = Field(max_length=80)
    year: int = Field(ge=1990, le=2100)
    measure: str = Field(max_length=50)
    origin_id: str | None = Field(default=None, max_length=80)
    destination_id: str | None = Field(default=None, max_length=80)
    min_value: int = Field(default=0, ge=0, le=10**12)
    only_flagged: bool = False
    order: Literal["score", "magnitude"] = "score"
    limit: int = Field(default=10, ge=1, le=50)
    offset: int = Field(default=0, ge=0, le=20000)


@lru_cache(maxsize=1)
def load_artifact(path: str, stamp: int, checksum: str) -> dict:
    data = Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest() != checksum:
        raise ValueError("Artifact checksum mismatch")
    return json.loads(gzip.decompress(data))


def context(f: MLFilters, repository: GlobeRepository):
    datasets = repository.datasets()
    dataset = next((d for d in datasets if d.id == f.dataset_id and d.mode == f.mode), None)
    if (
        dataset is None
        or f.year not in [p.year_end for p in dataset.periods]
        or f.measure not in [m.id for m in dataset.measures]
    ):
        raise HTTPException(422, "Unsupported source, mode, period, or measure")
    ids = [i for i in (f.origin_id, f.destination_id) if i]
    if ids:
        level = "country" if f.mode == "global" else "state"
        valid = repository.connection.execute(
            "SELECT id FROM humanflow.geographies WHERE level=%s AND id=ANY(%s)", (level, ids)
        ).fetchall()
        if {r["id"] for r in valid} != set(ids):
            raise HTTPException(422, "Invalid geographic filter for the selected mode")
    key = artifact_key([d.model_dump() for d in datasets])
    folder = (
        Path(os.environ.get("HUMANFLOW_ML_ARTIFACT_DIR", str(ROOT / "data/processed/ml"))) / key
    )
    try:
        manifest = json.loads((folder / "manifest.json").read_text())
        target = folder / "report.json.gz"
        payload = load_artifact(str(target), target.stat().st_mtime_ns, manifest["sha256"])
        if payload["artifact_id"] != key:
            raise ValueError("Stale artifact")
    except (OSError, ValueError, KeyError) as exc:
        raise HTTPException(
            503,
            (
                "Matching ML artifact unavailable; run python -m ml.build for the "
                "active database snapshot"
            ),
        ) from exc
    family = "census_acs" if dataset.id.startswith("census_acs_") else dataset.id
    series = [
        s
        for s in payload["series"]
        if s["family"] == family
        and s["measure"] == f.measure
        and (not f.origin_id or s["origin_id"] == f.origin_id)
        and (not f.destination_id or s["destination_id"] == f.destination_id)
    ]
    return payload, dataset, series


Filters = Annotated[MLFilters, Query()]


@router.get("/audit")
def audit(filters: Filters, repository: Repository):
    payload, dataset, _ = context(filters, repository)
    family = "census_acs" if dataset.id.startswith("census_acs_") else dataset.id
    return dict(
        version=payload["version"],
        artifact_id=payload["artifact_id"],
        dataset=dataset,
        sources=[
            d
            for d in payload["datasets"]
            if d["id"] == dataset.id
            or (family == "census_acs" and d["id"].startswith("census_acs_"))
        ],
        audit=next(a for a in payload["audit"] if a["family"] == family),
        policy=payload["policy"],
        scope=(
            "Offline full-release audit; metrics use all published holdouts, "
            "independent of the selected display period."
        ),
    )


@router.get("/anomalies")
def anomalies(filters: Filters, repository: Repository):
    payload, dataset, series = context(filters, repository)
    items = []
    for s in series:
        for c in s["changes"]:
            if c["year"] != filters.year or (filters.only_flagged and not c["flagged"]):
                continue
            if filters.min_value and (c["value"] is None or c["value"] < filters.min_value):
                continue
            items.append(
                dict(
                    **{
                        k: s[k]
                        for k in (
                            "id",
                            "origin_id",
                            "destination_id",
                            "origin_name",
                            "destination_name",
                            "unit",
                            "measure",
                        )
                    },
                    **c,
                )
            )
    if filters.order == "score":
        items.sort(
            key=lambda i: (-abs(i["robust_score"] or 0), -abs(i["absolute_change"] or 0), i["id"])
        )
    else:
        items.sort(key=lambda i: (-abs(i["absolute_change"] or 0), i["id"]))
    return dict(
        version=payload["version"],
        artifact_id=payload["artifact_id"],
        dataset=dataset,
        sources=[
            d
            for d in payload["datasets"]
            if d["id"] in {k for s in series for k in s["source_ids"]}
        ],
        filters=filters,
        score_threshold=THRESHOLD,
        total=len(items),
        limit=filters.limit,
        offset=filters.offset,
        items=items[filters.offset : filters.offset + filters.limit],
        note=payload["policy"],
    )


@router.get("/series")
def series_report(filters: Filters, repository: Repository):
    payload, dataset, series = context(filters, repository)
    if not filters.origin_id or not filters.destination_id:
        raise HTTPException(422, "Choose both origin and destination for one geographic series")
    if not series:
        raise HTTPException(404, "No published corridor series for this selection")
    s = series[0]
    history = [p for p in s["history"] if p["year"] <= filters.year]
    return dict(
        version=payload["version"],
        artifact_id=payload["artifact_id"],
        dataset=dataset,
        sources=[d for d in payload["datasets"] if d["id"] in s["source_ids"]],
        **{k: s[k] for k in ("id", "origin_name", "destination_name", "unit", "measure")},
        history=history,
        changes=[c for c in s["changes"] if c["year"] <= filters.year],
        evaluation=evaluate(history),
        note=payload["policy"],
    )


@lru_cache(maxsize=1)
def annual_results():
    return json.loads((Path(__file__).parents[1] / "assets/annual.json").read_text())


@router.get("/economies")
def economies() -> list[str]:
    """Annual coverage is independent of the active bilateral database."""
    try:
        return sorted(annual_results()["countries"])
    except (OSError, ValueError, KeyError) as exc:
        raise HTTPException(503, "Annual forecasts unavailable") from exc


@router.get("/annual")
def annual(iso3: Annotated[str, Query(pattern="^[A-Z]{3}$")]):
    try:
        results = annual_results()
        country = results["countries"].get(iso3)
        if not country:
            raise HTTPException(404, "No annual WDI history for this economy")
        return dict(
            iso3=iso3,
            **country,
            summary=results["summary"],
            target_year=results["summary"]["target_year"],
            source="https://data.worldbank.org/indicator/SM.POP.NETM",
        )
    except (OSError, ValueError, KeyError) as exc:
        raise HTTPException(503, "Annual forecasts unavailable") from exc
