import numpy as np

from backend.model_evaluation_health import MIN_COMPLETE_RECORDS


class FakeEvaluationModel:
    def fit(self, X, y):
        self.value = float(np.mean(y))
        return self

    def predict(self, X):
        return np.full(len(X), self.value)


def test_evaluation_health_endpoint_reports_insufficient_data(client):
    response = client.get("/api/ai/evaluation-health")

    assert response.status_code == 200
    payload = response.json()

    assert payload["experimental"] is True
    assert payload["status"] == "insufficient_data"
    assert payload["metrics"] is None


def test_evaluation_health_endpoint_uses_valid_chronological_records(
    client, monkeypatch
):
    import backend.model_evaluation_health as evaluation

    monkeypatch.setattr(
        evaluation,
        "build_production_prediction_model",
        FakeEvaluationModel,
    )

    connection = __import__("backend.main", fromlist=["get_connection"]).get_connection()

    try:
        for index in range(MIN_COMPLETE_RECORDS + 30):
            connection.execute(
                """
                INSERT INTO network_tests (
                    timestamp, download_mbps, upload_mbps,
                    ping_ms, jitter_ms, packet_loss,
                    network_type, connectivity_score
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"2026-01-{1 + index // 24:02d}T{index % 24:02d}:00:00Z",
                    40 + index % 7,
                    10 + index % 3,
                    20 + index % 5,
                    2 + index % 2,
                    index % 4,
                    "WiFi",
                    70 + 10 * np.sin(index / 5),
                ),
            )
        connection.commit()
    finally:
        connection.close()

    response = client.get("/api/ai/evaluation-health")

    assert response.status_code == 200
    payload = response.json()

    assert payload["experimental"] is True
    assert payload["status"] in {"healthy", "warning"}
    assert payload["evaluation_samples"] >= 8
    assert payload["evaluation_time_range"]["start"]
    assert payload["evaluation_time_range"]["end"]
    assert payload["metrics"]["model"]["rmse"] >= 0
    assert payload["metrics"]["previous_value"]["rmse"] >= 0
    assert len(payload["windows"]) == 3


def test_evaluation_health_endpoint_does_not_refresh_production_predictor(
    client, monkeypatch
):
    import backend.main as main

    def fail_refresh():
        raise AssertionError("Evaluation must not refresh the production model.")

    monkeypatch.setattr(
        main.final_predictor,
        "refresh_if_stale",
        fail_refresh,
        raising=False,
    )

    response = client.get("/api/ai/evaluation-health")

    assert response.status_code == 200
