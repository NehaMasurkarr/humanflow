"""Compare every latest UN change in the active report with a SQL window."""

import gzip
import json
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from backend.services.globe import GlobeRepository
from ml.build import ROOT, artifact_key


def main():
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        key = artifact_key([d.model_dump() for d in GlobeRepository(db).datasets()])
        rows = db.execute("""
            WITH deltas AS (
                SELECT origin_id, destination_id, year_end,
                       value - lag(value) OVER (
                         PARTITION BY origin_id, destination_id ORDER BY year_end
                       ) AS delta
                FROM humanflow.migration_current WHERE dataset_id='un_stock_2024'
            )
            SELECT * FROM deltas WHERE year_end=(SELECT max(year_end) FROM deltas)
        """).fetchall()
    root = Path(os.getenv("HUMANFLOW_ML_ARTIFACT_DIR", ROOT / "data/processed/ml"))
    with gzip.open(root / key / "report.json.gz") as stream:
        report = json.load(stream)
    changes = {
        (s["origin_id"], s["destination_id"]): s["changes"][-1]
        for s in report["series"]
        if s["family"] == "un_stock_2024"
    }
    expected = {(r["origin_id"], r["destination_id"]): r["delta"] for r in rows}
    actual = {k: v["absolute_change"] for k, v in changes.items()}
    if not expected or actual != expected:
        raise ValueError("UN change data missing or inconsistent with SQL")
    print(
        json.dumps(
            dict(
                artifact_id=key,
                year=rows[0]["year_end"],
                verified_corridors=len(actual),
                mismatches=0,
                flagged=sum(v["flagged"] for v in changes.values()),
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
