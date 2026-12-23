from importlib.metadata import version
from pathlib import Path

from pipelines.sources import digest, read_json

DATA = Path(__file__).resolve().parents[1] / "data"
FEATURES = ["net", "previous", "change", "mean3", "population", "rate", "gdp", "unemployment"]


VALIDATION = range(2016, 2020)
CONFIG = dict(
    objective="reg:absoluteerror", learning_rate=0.05, random_state=42, n_jobs=1, tree_method="hist"
)


def features(panel):
    panel = panel.sort_values(["iso3", "year"]).copy()
    groups = panel.groupby("iso3").net
    panel["previous"] = groups.shift()
    panel["change"] = panel.net - panel.previous
    panel["mean3"] = (panel.net + panel.previous + groups.shift(2)) / 3
    panel["rate"] = panel.net / panel.population.where(panel.population > 0)
    panel["actual"] = groups.shift(-1)
    return panel.dropna(subset=["net", "mean3"])


def predict(rows, year, depth, trees):
    from xgboost import XGBRegressor

    train = rows[rows.year < year - 1].dropna(subset=["actual"])
    test = rows[rows.year == year - 1].copy()
    model = XGBRegressor(n_estimators=trees, max_depth=depth, **CONFIG)
    model.fit(train[FEATURES], train.actual - train.net)
    test["xgboost"] = test.net + model.predict(test[FEATURES])
    return test


def evaluate(scored):
    metrics = {}
    for column, name in (
        ("net", "persistence"),
        ("mean3", "trailing_mean"),
        ("xgboost", "xgboost"),
    ):
        error = scored[column] - scored.actual
        metrics[name] = dict(
            mae=error.abs().mean(),
            median_ae=error.abs().median(),
            p95_ae=error.abs().quantile(0.95),
            rmse=(error**2).mean() ** 0.5,
        )
    return metrics


def train_annual():
    import pandas as pd

    path = DATA / "annual.csv"
    lock = read_json(DATA / "annual.lock.json")
    if digest(path.read_bytes()) != lock["sha256"]:
        raise ValueError("Annual panel checksum mismatch")
    rows = features(pd.read_csv(path))
    trials = []
    for depth in (2, 5):
        for trees in (40, 100):
            valid = pd.concat([predict(rows, y, depth, trees) for y in VALIDATION])
            error = (valid.xgboost - valid.actual).abs().dropna()
            trials.append(
                dict(depth=depth, trees=trees, mae=error.mean(), threshold=error.quantile(0.95))
            )
    best = min(trials, key=lambda t: t["mae"])
    cutoff = int(rows.year.max())
    test_years = range(VALIDATION.stop, cutoff + 1)
    results = pd.concat(
        [predict(rows, y, best["depth"], best["trees"]) for y in [*test_years, cutoff + 1]]
    )
    scored = results[results.year < cutoff].dropna(subset=["actual"]).copy()
    scored["flagged"] = (scored.actual - scored.xgboost).abs() > best["threshold"]
    countries = {}
    for code, group in scored.groupby("iso3"):
        countries[code] = dict(
            history=[
                dict(
                    year=r.year + 1,
                    actual=int(r.actual),
                    prediction=round(r.xgboost),
                    flagged=r.flagged,
                )
                for r in group.itertuples()
            ]
        )
    for r in results[results.year == cutoff].itertuples():
        countries.setdefault(r.iso3, dict(history=[]))["forecast"] = round(r.xgboost)
    summary = dict(
        panel=lock["sha256"],
        trials=trials,
        selected=best,
        metrics=evaluate(scored),
        yearly={str(y + 1): evaluate(group) for y, group in scored.groupby("year")},
        cutoff=cutoff,
        target_year=cutoff + 1,
        test_years=list(test_years),
        validation_years=list(VALIDATION),
        features=FEATURES,
        config=CONFIG,
        versions={name: version(name) for name in ("pandas", "numpy", "xgboost", "scikit-learn")},
        holdouts=len(scored),
        flags=int(scored.flagged.sum()),
        forecasts=int((results.year == cutoff).sum()),
    )
    return dict(summary=summary, countries=countries)


if __name__ == "__main__":
    import json

    result = train_annual()
    result["summary"]["code"] = digest(Path(__file__).read_bytes())
    output = DATA.parent / "backend/assets/annual.json"
    output.write_text(json.dumps(result, allow_nan=False, separators=(",", ":")) + "\n")
    print(json.dumps(result["summary"], indent=2))
