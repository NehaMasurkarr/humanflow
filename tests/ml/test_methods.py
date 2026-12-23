"""Arithmetic fixtures test methods only; these are not migration statistics."""

import math

import pytest

from ml.methods import changes, evaluate


def points(values):
    return [dict(year=1990 + i * 5, value=v) for i, v in enumerate(values)]


def test_change_zero_missing_and_percentage():
    result = changes(points([0, 10, None, 20, 30]), stock=True)
    assert result[0]["absolute_change"] == 10
    assert result[0]["percentage_change"] is None
    assert result[0]["comparison_rate"] == 2
    assert result[1]["status"] == result[2]["status"] == "unavailable"
    assert result[3]["prior_changes"] == 0
    assert result[3]["percentage_change"] == 50


def test_robust_score_uses_prior_intervals_only():
    data = points([10, 15, 25, 40, 60, 1060, 1080])
    result = changes(data, stock=True)
    flag = result[4]
    assert flag["flagged"] and flag["prior_changes"] == 4
    assert flag["baseline_median"] == 2.5
    assert flag["baseline_mad"] == 1
    assert math.isclose(flag["robust_score"], 0.6745 * (200 - 2.5))
    data[-1]["value"] = 10**9
    assert changes(data, stock=True)[4] == flag
    assert all(not r["flagged"] for r in changes(data, stock=False))


def test_zero_mad_withholds_score():
    result = changes(points([1, 2, 3, 4, 5, 100]), stock=True)
    assert result[-1]["status"] == "zero_dispersion"
    assert result[-1]["robust_score"] is None


def test_chronological_baselines_and_metrics():
    data = points([10, 20, 30, 40, 50, 60, 70, 80])
    report = evaluate(data)
    assert not report["supported"] and report["forecasts"] == []
    assert report["intervals"] is None
    naive, drift = report["models"]
    assert naive["mae"] == naive["rmse"] == 10
    assert drift["mae"] == drift["rmse"] == drift["smape"] == 0
    assert naive["holdouts"] == 4
    for fold in report["folds"]:
        assert max(fold["train_years"]) < fold["target_year"]
    first = report["folds"][0]
    data[-1]["value"] = 100000
    assert evaluate(data)["folds"][0] == first


def test_actual_elapsed_year_drift_and_nonnegative_predictions():
    data = [dict(year=y, value=100 - y) for y in [1, 2, 4, 6, 8, 10]]
    assert evaluate(data)["models"][1]["mae"] == 0
    zeros = evaluate(points([0] * 8))
    assert all(m["smape"] == 0 for m in zeros["models"])


def test_short_missing_and_invalid_histories():
    assert not evaluate(points([1, 2]))["models"]
    assert not evaluate(points([1, 2, 3, None, 5, 6, 7, 8]))["models"]
    with pytest.raises(ValueError):
        changes([dict(year=2000, value=1), dict(year=2000, value=2)], True)
    with pytest.raises(ValueError):
        evaluate(list(reversed(points(range(8)))))


def test_future_gap_does_not_suppress_earlier_folds():
    series = points([1, 2, 3, 4, 5, 6, None, 8])
    assert not evaluate(series)["folds"]
    visible = evaluate(series[:6])
    assert len(visible["folds"]) == 2
    assert all(m["holdouts"] == 2 for m in visible["models"])
