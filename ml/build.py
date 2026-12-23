"""Offline PostgreSQL audit and baseline evaluation. Run: python -m ml.build."""

import argparse
import gzip
import hashlib
import json
import os
from collections import Counter, defaultdict
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from backend.services.globe import GlobeRepository
from ml.methods import VERSION, changes, evaluate

ROOT = Path(__file__).resolve().parents[1]


def code_hash() -> str:
    return hashlib.sha256(
        Path(__file__).read_bytes() + Path(__file__).with_name("methods.py").read_bytes()
    ).hexdigest()


def artifact_key(datasets: list[dict]) -> str:
    content = [
        (d["id"], d["batch_id"], d["source_sha256"])
        for d in sorted(datasets, key=lambda x: x["id"])
    ]
    return hashlib.sha256(
        json.dumps([VERSION, code_hash(), content], separators=(",", ":")).encode()
    ).hexdigest()


def build(connection, output: Path) -> dict:
    """Read one consistent snapshot; publish checksummed JSON, never executable pickle."""
    datasets = [d.model_dump() for d in GlobeRepository(connection).datasets()]
    key = artifact_key(datasets)
    rows = connection.execute(
        "SELECT m.dataset_id,m.origin_id,m.destination_id,m.year_start,m.year_end,"
        "m.measure,m.unit,m.value,m.status,m.moe,m.source_row,m.family,"
        "g.name AS origin_name,h.name AS destination_name "
        "FROM humanflow.migration_current m "
        "JOIN humanflow.geographies g ON g.id=m.origin_id "
        "JOIN humanflow.geographies h ON h.id=m.destination_id "
        "WHERE m.dataset_id=ANY(%s) ORDER BY m.origin_id,m.destination_id,m.year_end",
        ([d["id"] for d in datasets],),
    ).fetchall()
    grouped = defaultdict(list)
    for r in rows:
        family = "census_acs" if r["dataset_id"].startswith("census_acs_") else r["dataset_id"]
        grouped[(family, r["measure"], r["origin_id"], r["destination_id"])].append(r)
    series = []
    for (family, measure, origin, destination), records in sorted(grouped.items()):
        # Align to all published reference years; an omitted cell is unavailable, never zero.
        source_ids = [
            d["id"]
            for d in datasets
            if (d["id"].startswith("census_acs_") if family == "census_acs" else d["id"] == family)
        ]
        expected = sorted(
            {p["year_end"] for d in datasets if d["id"] in source_ids for p in d["periods"]}
        )
        by_year = {r["year_end"]: r for r in records}
        points = [
            dict(
                year=y,
                year_start=by_year[y]["year_start"] if y in by_year else y,
                value=int(by_year[y]["value"])
                if y in by_year and by_year[y]["value"] is not None
                else None,
                status=by_year[y]["status"] if y in by_year else "not_published",
                dataset_id=by_year[y]["dataset_id"] if y in by_year else None,
                source_row=by_year[y]["source_row"] if y in by_year else None,
                moe=float(by_year[y]["moe"])
                if y in by_year and by_year[y]["moe"] is not None
                else None,
            )
            for y in expected
        ]
        stock = family == "un_stock_2024"
        series.append(
            dict(
                id=f"{origin}>{destination}",
                family=family,
                measure=measure,
                unit=records[0]["unit"],
                origin_id=origin,
                destination_id=destination,
                origin_name=records[0]["origin_name"],
                destination_name=records[0]["destination_name"],
                source_ids=source_ids,
                history=points,
                changes=changes(points, stock),
                evaluation=evaluate(points),
                evaluations={
                    str(y): {
                        k: v
                        for k, v in evaluate([p for p in points if p["year"] <= y]).items()
                        if k != "folds"
                    }
                    for y in expected
                },
            )
        )
    audit = []
    for family in sorted({s["family"] for s in series}):
        items = [s for s in series if s["family"] == family]
        models = []
        for name in ("naive", "elapsed_year_drift"):
            metrics = [m for s in items for m in s["evaluation"]["models"] if m["model"] == name]
            if metrics:
                models.append(
                    dict(
                        model=name,
                        evaluated_series=len(metrics),
                        holdouts=sum(m["holdouts"] for m in metrics),
                        mae=sum(m["mae"] for m in metrics) / len(metrics),
                        rmse=(sum(m["rmse"] ** 2 for m in metrics) / len(metrics)) ** 0.5,
                        smape=sum(m["smape"] for m in metrics) / len(metrics),
                    )
                )
        audit.append(
            dict(
                family=family,
                series=len(items),
                periods=sorted({p["year"] for s in items for p in s["history"]}),
                complete_series=sum(
                    all(p["value"] is not None for p in s["history"]) for s in items
                ),
                change_statuses=dict(Counter(c["status"] for s in items for c in s["changes"])),
                flagged_changes=sum(c["flagged"] for s in items for c in s["changes"]),
                forecast_supported_series=0,
                metrics=models,
            )
        )
    payload = dict(
        version=VERSION,
        code_sha256=code_hash(),
        artifact_id=key,
        datasets=datasets,
        audit=audit,
        series=series,
        policy=(
            "No forward forecasts: at most eight snapshots / four holdouts; no "
            "calibrated intervals. UN stock differences are not migration flows. "
            "Scores are exploratory, not p-values. ACS changes are descriptive; IRS"
            " has no prior transition. No XGBoost or SHAP model is justified."
        ),
    )
    data = gzip.compress(
        json.dumps(payload, separators=(",", ":"), allow_nan=False).encode(), mtime=0
    )
    folder = output / key
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "report.json.gz"
    temporary = folder / "report.tmp"
    temporary.write_bytes(data)
    temporary.replace(target)
    manifest = dict(
        version=VERSION,
        code_sha256=code_hash(),
        artifact_id=key,
        sha256=hashlib.sha256(data).hexdigest(),
        datasets=datasets,
        audit=audit,
        policy=payload["policy"],
    )
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "data/processed/ml")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        result = build(c, args.output)
    if args.report:
        args.report.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(dict(artifact_id=result["artifact_id"], audit=result["audit"]), indent=2))


if __name__ == "__main__":
    main()
