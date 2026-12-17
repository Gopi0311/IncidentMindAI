"""Tests for the idempotent 25-incident realistic demo seed script."""

from scripts.seed_demo import SYNTHETIC_DEMO_25, seed_realistic_demo

from app.models import Incident, Resolution
from app.services import hindsight_service


def test_seed_demo_inserts_25_resolved_incidents_and_is_idempotent(app, monkeypatch):
    """Seeding creates 25 resolved incidents across 4 services and skips duplicates on rerun."""
    retained_calls: list[dict] = []

    def fake_retain(**kwargs):
        retained_calls.append(kwargs)
        return {"stored": True, "bank_id": "test-bank", "error": None}

    monkeypatch.setattr(hindsight_service, "retain_verified_resolution", fake_retain)

    with app.app_context():
        assert len(SYNTHETIC_DEMO_25) == 25
        summary_1 = seed_realistic_demo(sync_hindsight=True)
        assert summary_1["inserted"] == 25
        assert summary_1["skipped"] == 0
        assert summary_1["retained_in_hindsight"] == 25
        assert summary_1["failed_sync"] == 0
        assert len(retained_calls) == 25

        services = {inc.service_name for inc in Incident.query.all()}
        assert services == {"checkout-api", "auth-service", "payments-worker", "search-indexer"}
        assert Incident.query.filter_by(status="resolved").count() == 25
        assert Resolution.query.filter_by(stored_in_hindsight=True).count() == 25

        # Re-running is strictly idempotent
        summary_2 = seed_realistic_demo(sync_hindsight=True)
        assert summary_2["inserted"] == 0
        assert summary_2["skipped"] == 25
        assert summary_2["retained_in_hindsight"] == 0
        assert len(retained_calls) == 25


def test_seed_demo_retries_unsynced_resolutions_without_duplicating_sql(app, monkeypatch):
    """If Hindsight fails on run 1, run 2 skips SQL inserts and retries only Hindsight sync."""
    monkeypatch.setattr(
        hindsight_service,
        "retain_verified_resolution",
        lambda **_kw: {"stored": False, "bank_id": "test-bank", "error": "down"},
    )

    with app.app_context():
        summary_1 = seed_realistic_demo(sync_hindsight=True)
        assert summary_1["inserted"] == 25
        assert summary_1["retained_in_hindsight"] == 0
        assert summary_1["failed_sync"] == 25

        # Now Hindsight recovers
        monkeypatch.setattr(
            hindsight_service,
            "retain_verified_resolution",
            lambda **_kw: {"stored": True, "bank_id": "test-bank", "error": None},
        )
        summary_2 = seed_realistic_demo(sync_hindsight=True)
        assert summary_2["inserted"] == 0
        assert summary_2["skipped"] == 25
        assert summary_2["retained_in_hindsight"] == 25
        assert summary_2["retried_sync"] == 25
        assert Incident.query.count() == 25
        assert Resolution.query.filter_by(stored_in_hindsight=True).count() == 25
