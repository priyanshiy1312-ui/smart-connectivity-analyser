"""Experimental chronological prediction-model evaluation health."""

from datetime import datetime, timezone

import numpy as np

try:
    from .model_config import build_production_prediction_model
except ImportError:
    from model_config import build_production_prediction_model


SEQUENCE_LENGTH = 8
MIN_COMPLETE_RECORDS = 40
MIN_TRAINING_SAMPLES = 16
MIN_EVALUATION_SAMPLES = 8
N_WINDOWS = 3
DRIFT_WARNING_RATIO = 1.10


def _metrics(actual, predicted):
    errors = np.asarray(actual, dtype=float) - np.asarray(predicted, dtype=float)
    return {
        "mae": round(float(np.mean(np.abs(errors))), 4),
        "rmse": round(float(np.sqrt(np.mean(errors ** 2))), 4),
    }


def evaluate_prediction_health(data, timestamps=None, model_factory=None):
    """Evaluate rolling one-step predictions without training on test targets."""

    started_at = datetime.now(timezone.utc).isoformat()
    values = np.asarray(data, dtype=float)

    if values.ndim != 2 or values.shape[1] != 6:
        raise ValueError("Expected a two-dimensional array with six features.")

    values = values[np.isfinite(values).all(axis=1)]

    result = {
        "experimental": True,
        "status": "insufficient_data",
        "warning": None,
        "complete_records": int(len(values)),
        "minimum_complete_records": MIN_COMPLETE_RECORDS,
        "minimum_evaluation_samples": MIN_EVALUATION_SAMPLES,
        "sequence_length": SEQUENCE_LENGTH,
        "evaluation": "Expanding-window chronological one-step evaluation",
        "baseline": "previous_value",
        "model": "production_prediction_model",
        "metrics": None,
        "windows": [],
        "evaluation_time_range": None,
        "evaluation_started_at": started_at,
        "evaluation_completed_at": None,
        "thresholds": {
            "drift_warning_rmse_ratio": DRIFT_WARNING_RATIO,
            "minimum_training_samples": MIN_TRAINING_SAMPLES,
        },
    }

    if len(values) < MIN_COMPLETE_RECORDS:
        result["message"] = (
            f"At least {MIN_COMPLETE_RECORDS} complete records are required."
        )
        result["evaluation_completed_at"] = datetime.now(timezone.utc).isoformat()
        return result

    if timestamps is not None and len(timestamps) == len(values):
        result["evaluation_time_range"] = {
            "start": str(timestamps[0]),
            "end": str(timestamps[-1]),
        }

    score_index = 5
    first_test = int(len(values) * 0.60)
    blocks = np.array_split(
        np.arange(first_test, len(values)),
        N_WINDOWS,
    )

    factory = model_factory or build_production_prediction_model
    all_actual = []
    all_model_predictions = []
    all_baseline_predictions = []

    for window_number, test_indices in enumerate(blocks, start=1):
        if len(test_indices) == 0:
            continue

        train_targets = np.arange(SEQUENCE_LENGTH, int(test_indices[0]))

        if len(train_targets) < MIN_TRAINING_SAMPLES:
            continue

        X_train = np.asarray([
            values[index - SEQUENCE_LENGTH:index].reshape(-1)
            for index in train_targets
        ])
        y_train = values[train_targets, score_index]

        X_test = np.asarray([
            values[index - SEQUENCE_LENGTH:index].reshape(-1)
            for index in test_indices
        ])
        y_test = values[test_indices, score_index]

        model = factory()
        model.fit(X_train, y_train)
        predictions = np.asarray(model.predict(X_test), dtype=float)

        if not np.isfinite(predictions).all():
            continue

        baseline = values[test_indices - 1, score_index]

        all_actual.extend(y_test.tolist())
        all_model_predictions.extend(predictions.tolist())
        all_baseline_predictions.extend(baseline.tolist())

        result["windows"].append({
            "window": window_number,
            "training_samples": int(len(X_train)),
            "test_samples": int(len(test_indices)),
            "training_end_index": int(test_indices[0] - 1),
            "test_start_index": int(test_indices[0]),
            "test_end_index": int(test_indices[-1]),
            "model": _metrics(y_test, predictions),
            "previous_value": _metrics(y_test, baseline),
        })

    if len(all_actual) < MIN_EVALUATION_SAMPLES:
        result["message"] = (
            f"At least {MIN_EVALUATION_SAMPLES} valid evaluation samples "
            "are required."
        )
        result["evaluation_samples"] = len(all_actual)
        result["evaluation_completed_at"] = datetime.now(timezone.utc).isoformat()
        return result

    model_metrics = _metrics(all_actual, all_model_predictions)
    baseline_metrics = _metrics(all_actual, all_baseline_predictions)

    result["evaluation_samples"] = len(all_actual)
    result["metrics"] = {
        "model": model_metrics,
        "previous_value": baseline_metrics,
        "rmse_ratio": round(
            model_metrics["rmse"] / baseline_metrics["rmse"], 4
        ) if baseline_metrics["rmse"] > 0 else None,
    }

    ratio = result["metrics"]["rmse_ratio"]

    if ratio is not None and ratio > DRIFT_WARNING_RATIO:
        result["status"] = "warning"
        result["warning"] = "model_underperforms_persistence"
        result["message"] = (
            "Experimental warning: model RMSE is more than 10% higher "
            "than the persistence baseline."
        )
    else:
        result["status"] = "healthy"
        result["message"] = (
            "Model performance is within the documented experimental threshold."
        )

    result["evaluation_completed_at"] = datetime.now(timezone.utc).isoformat()
    return result
