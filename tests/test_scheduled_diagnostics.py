from datetime import datetime, timezone
import asyncio

import pytest

import backend.main as main


def test_scheduled_diagnostics_default_and_persistence(client):
    response = client.get("/api/scheduled-diagnostics")
    assert response.status_code == 200
    assert response.json()["enabled"] is False

    payload = {
        "enabled": True,
        "interval_minutes": 15,
        "profile": "quick",
    }
    updated = client.put("/api/scheduled-diagnostics", json=payload)
    assert updated.status_code == 200
    assert updated.json()["enabled"] is True
    assert updated.json()["interval_minutes"] == 15
    assert updated.json()["profile"] == "quick"
    assert updated.json()["next_run_at"] is not None

    persisted = client.get("/api/scheduled-diagnostics").json()
    assert persisted["enabled"] is True
    assert persisted["interval_minutes"] == 15


@pytest.mark.parametrize("interval", [0, 1, 10, 120, 1440])
def test_scheduled_diagnostics_rejects_unsupported_intervals(client, interval):
    response = client.put(
        "/api/scheduled-diagnostics",
        json={
            "enabled": True,
            "interval_minutes": interval,
            "profile": "quick",
        },
    )
    assert response.status_code == 422


def test_scheduled_diagnostics_rejects_unknown_profile(client):
    response = client.put(
        "/api/scheduled-diagnostics",
        json={
            "enabled": True,
            "interval_minutes": 15,
            "profile": "unknown",
        },
    )
    assert response.status_code == 422


def test_disabling_scheduled_diagnostics_clears_next_run(client):
    client.put(
        "/api/scheduled-diagnostics",
        json={"enabled": True, "interval_minutes": 5, "profile": "quick"},
    )

    response = client.put(
        "/api/scheduled-diagnostics",
        json={"enabled": False, "interval_minutes": 5, "profile": "quick"},
    )
    assert response.status_code == 200
    assert response.json()["enabled"] is False
    assert response.json()["next_run_at"] is None


def test_scheduled_diagnostic_failure_is_recorded(client, monkeypatch):
    client.put(
        "/api/scheduled-diagnostics",
        json={"enabled": True, "interval_minutes": 5, "profile": "quick"},
    )

    async def fail_ping(*args, **kwargs):
        raise RuntimeError("simulated diagnostic failure")

    monkeypatch.setattr(main, "measure_ping_async", fail_ping)
    asyncio.run(main.execute_scheduled_diagnostic())

    state = client.get("/api/scheduled-diagnostics").json()
    assert state["last_status"] == "failed"
    assert "simulated diagnostic failure" in state["last_error"]
    assert state["last_run_at"] is not None


def test_scheduled_diagnostic_runs_do_not_overlap(client, monkeypatch):
    client.put(
        "/api/scheduled-diagnostics",
        json={"enabled": True, "interval_minutes": 5, "profile": "quick"},
    )

    active = 0
    maximum_active = 0

    async def fake_ping(*args, **kwargs):
        nonlocal active, maximum_active
        active += 1
        maximum_active = max(maximum_active, active)
        await asyncio.sleep(0.05)
        active -= 1
        return {
            "target": "1.1.1.1",
            "method": "mock",
            "packets_sent": 4,
            "packets_received": 4,
            "ping_ms": 20.0,
            "jitter_ms": 1.0,
            "packet_loss": 0.0,
        }

    monkeypatch.setattr(main, "measure_ping_async", fake_ping)
    monkeypatch.setattr(main, "save_network_test", lambda *args, **kwargs: None)
    monkeypatch.setattr(main, "cleanup_expired_history", lambda *args, **kwargs: None)

    async def run_twice():
        await asyncio.gather(
            main.execute_scheduled_diagnostic(),
            main.execute_scheduled_diagnostic(),
        )

    asyncio.run(run_twice())
    assert maximum_active == 1

def test_successful_scheduled_diagnostic_saves_history(client, monkeypatch):
    client.put(
        "/api/scheduled-diagnostics",
        json={"enabled": True, "interval_minutes": 5, "profile": "detailed"},
    )

    async def fake_ping(*args, **kwargs):
        return {
            "target": "1.1.1.1",
            "method": "mock",
            "packets_sent": 20,
            "packets_received": 20,
            "ping_ms": 20.0,
            "jitter_ms": 1.0,
            "packet_loss": 0.0,
        }

    monkeypatch.setattr(main, "measure_ping_async", fake_ping)
    monkeypatch.setattr(main, "cleanup_expired_history", lambda *args, **kwargs: None)

    asyncio.run(main.execute_scheduled_diagnostic())

    with main.closing(main.get_connection()) as connection:
        row = connection.execute(
            "SELECT ping_ms, jitter_ms, packet_loss FROM network_tests ORDER BY id DESC LIMIT 1"
        ).fetchone()

    assert row is not None
    assert row["ping_ms"] == 20.0
    assert row["jitter_ms"] == 1.0
    assert row["packet_loss"] == 0.0

    state = client.get("/api/scheduled-diagnostics").json()
    assert state["last_status"] == "complete"
    assert state["last_run_at"] is not None


def test_scheduler_stops_on_application_shutdown(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setattr(main, "DB_PATH", tmp_path / "shutdown.db")
    main.initialize_database()

    with TestClient(main.app):
        task = main._scheduled_task
        assert task is not None
        assert not task.done()

    assert main._scheduled_task is None
