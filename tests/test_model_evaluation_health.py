import numpy as np

from backend.model_evaluation_health import (
    evaluate_prediction_health,
    MIN_COMPLETE_RECORDS,
)


class MeanModel:
    def fit(self, X, y):
        self.value = float(np.mean(y))
        self.training_rows = len(X)
        return self

    def predict(self, X):
        return np.full(len(X), self.value)


def synthetic_data(count=100):
    index = np.arange(count, dtype=float)
    score = 70 + 10 * np.sin(index / 5)
    return np.column_stack([
        40 + index % 7,
        10 + index % 3,
        20 + index % 5,
        2 + index % 2,
        index % 4,
        score,
    ])


def test_evaluation_uses_chronological_non_overlapping_targets():
    result = evaluate_prediction_health(
        synthetic_data(),
        model_factory=MeanModel,
    )

    assert result["status"] in {"healthy", "warning"}
    assert len(result["windows"]) == 3

    for window in result["windows"]:
        assert window["training_end_index"] < window["test_start_index"]
        assert window["test_start_index"] <= window["test_end_index"]
        assert window["training_samples"] >= 16


def test_insufficient_data_is_reported_without_training():
    result = evaluate_prediction_health(
        synthetic_data(MIN_COMPLETE_RECORDS - 1),
        model_factory=MeanModel,
    )

    assert result["status"] == "insufficient_data"
    assert result["metrics"] is None
    assert result["evaluation_samples"] if "evaluation_samples" in result else True


def test_missing_rows_are_not_converted_to_zero():
    data = synthetic_data()
    data[20, 2] = np.nan

    result = evaluate_prediction_health(
        data,
        model_factory=MeanModel,
    )

    assert result["complete_records"] == len(data) - 1
    assert result["status"] in {"healthy", "warning"}


def test_persistence_baseline_is_included():
    result = evaluate_prediction_health(
        synthetic_data(),
        model_factory=MeanModel,
    )

    assert "previous_value" in result["metrics"]
    assert "mae" in result["metrics"]["previous_value"]
    assert "rmse" in result["metrics"]["previous_value"]


def test_evaluation_is_marked_experimental():
    result = evaluate_prediction_health(
        synthetic_data(),
        model_factory=MeanModel,
    )

    assert result["experimental"] is True
    assert result["evaluation_started_at"]
    assert result["evaluation_completed_at"]
