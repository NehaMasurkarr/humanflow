"""Pure statistical diagnostics. No fabricated observations or future predictions."""

from math import sqrt
from statistics import median

VERSION = "corridors-v2"
MIN_PRIOR_CHANGES = 4
THRESHOLD = 3.5


def changes(points: list[dict], stock: bool) -> list[dict]:
    """Compare adjacent published periods; missing values break the chain.

    Stock differences are divided by elapsed years solely to compare interval lengths.
    Scores use earlier intervals only and are exploratory, never p-values.
    """
    rates = []
    result = []
    for previous, current in zip(points, points[1:], strict=False):
        start, end = previous["year"], current["year"]
        if end <= start:
            raise ValueError("Periods must be unique and chronologically ordered")
        row = dict(
            year=end,
            previous_year=start,
            value=current["value"],
            previous_value=previous["value"],
            absolute_change=None,
            percentage_change=None,
            comparison_rate=None,
            robust_score=None,
            baseline_median=None,
            baseline_mad=None,
            prior_changes=len(rates),
            flagged=False,
        )
        if current["value"] is None or previous["value"] is None:
            row.update(
                status="unavailable",
                explanation="Missing or suppressed endpoint; no change calculated.",
            )
            rates = []  # Never bridge a missing period in a reference baseline.
        else:
            difference = current["value"] - previous["value"]
            rate = difference / (end - start) if stock else difference
            row.update(
                absolute_change=difference,
                percentage_change=100 * difference / previous["value"]
                if previous["value"]
                else None,
                comparison_rate=rate,
                status="descriptive",
                explanation="Too few earlier changes for a robust score; descriptive change only.",
            )
            if stock and len(rates) >= MIN_PRIOR_CHANGES:
                center = median(rates)
                mad = median(abs(x - center) for x in rates)
                row.update(baseline_median=center, baseline_mad=mad)
                if mad:
                    score = 0.6745 * (rate - center) / mad
                    flagged = abs(score) > THRESHOLD
                    row.update(
                        robust_score=score,
                        flagged=flagged,
                        status="potential_anomaly" if flagged else "scored",
                        explanation=(
                            f"Stock-change rate versus {len(rates)} earlier intervals: "
                            f"modified z={score:.2f}; threshold |z|>{THRESHOLD}. "
                            "Exploratory flag, not statistical significance or migration flows."
                        ),
                    )
                else:
                    row.update(
                        status="zero_dispersion",
                        explanation=(
                            "Earlier changes have zero MAD; score withheld rather than dividing by "
                            "zero."
                        ),
                    )
            if not stock:
                row["explanation"] += (
                    " ACS sampling uncertainty and covariance are not tested; no "
                    "significance claim."
                )
            if previous["value"] == 0:
                row["explanation"] += (
                    " Percentage change undefined because the previous observation is zero."
                )
            row["explanation"] += (
                " Source revisions, definitions, and reporting artifacts require human "
                "review; no cause is inferred."
            )
            rates.append(rate)
        result.append(row)
    return result


def evaluate(points: list[dict]) -> dict:
    """Expanding-origin one-step hindcasts. No future values enter a fit.

    At least four prior observations are required; actual elapsed years are used.
    A gap/null withholds the series instead of imputing or compressing time.
    """
    reason = (
        "Insufficient independent chronological holdouts and no calibrated "
        "uncertainty; forward forecasts withheld."
    )
    output = dict(
        supported=False,
        reason=reason,
        forecasts=[],
        intervals=None,
        models=[],
        folds=[],
        observations=len(points),
    )
    if len(points) < 6 or any(p["value"] is None for p in points):
        output["reason"] = (
            "Missing values or fewer than six observations; baseline evaluation and forecasts withheld."
        )
        return output
    years = [p["year"] for p in points]
    if years != sorted(set(years)):
        raise ValueError("Periods must be unique and chronologically ordered")
    errors = {"naive": [], "elapsed_year_drift": []}
    relative = {key: [] for key in errors}
    for index in range(4, len(points)):
        train, target = points[:index], points[index]
        last, first = train[-1], train[0]
        drift = (last["value"] - first["value"]) / (last["year"] - first["year"])
        predictions = {
            "naive": last["value"],
            "elapsed_year_drift": max(0, last["value"] + drift * (target["year"] - last["year"])),
        }
        output["folds"].append(
            dict(
                train_years=[p["year"] for p in train],
                target_year=target["year"],
                actual=target["value"],
                predictions=predictions,
            )
        )
        for model, prediction in predictions.items():
            error = prediction - target["value"]
            errors[model].append(error)
            denominator = abs(prediction) + abs(target["value"])
            relative[model].append(200 * abs(error) / denominator if denominator else 0.0)
    for model, values in errors.items():
        output["models"].append(
            dict(
                model=model,
                mae=sum(abs(x) for x in values) / len(values),
                rmse=sqrt(sum(x * x for x in values) / len(values)),
                smape=sum(relative[model]) / len(values),
                holdouts=len(values),
            )
        )
    return output
