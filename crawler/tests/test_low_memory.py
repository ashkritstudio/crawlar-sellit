from __future__ import annotations

import dataclasses

from bson import ObjectId

import scheduling.crawl_runner as crawl_runner
from config import load_config
from scheduling.crawl_runner import CashifyCrawlRunner


class FakeCoordinator:
    def __init__(self):
        self.renewed = 0

    def poll_control_signal(self, _job_id):
        return None

    def renew_worker_lease(self, _competitor, _job_id):
        self.renewed += 1


class Quiet:
    def __getattr__(self, _name):
        return lambda *a, **k: None


def runner(min_free_mb: int) -> CashifyCrawlRunner:
    config = dataclasses.replace(load_config(), min_free_memory_mb=min_free_mb)
    return CashifyCrawlRunner(config=config, logger=Quiet(), price_repo=None, coordinator=FakeCoordinator())


def test_low_free_memory_stops_at_checkpoint(monkeypatch):
    monkeypatch.setattr(crawl_runner, "available_memory_mb", lambda: 120)
    assert runner(250)._check_interrupt(ObjectId(), "Cashify") == "LOW_MEMORY"


def test_enough_memory_or_guard_off_keeps_going(monkeypatch):
    monkeypatch.setattr(crawl_runner, "available_memory_mb", lambda: 600)
    r = runner(250)
    assert r._check_interrupt(ObjectId(), "Cashify") is None and r.coordinator.renewed == 1
    monkeypatch.setattr(crawl_runner, "available_memory_mb", lambda: 10)
    assert runner(0)._check_interrupt(ObjectId(), "Cashify") is None


def test_low_memory_settings_from_env(monkeypatch):
    monkeypatch.setenv("LOW_MEMORY", "true")
    monkeypatch.setenv("MIN_FREE_MEMORY_MB", "250")
    monkeypatch.setenv("CATALOGUE_SOURCE", "phoneclub")
    c = load_config()
    assert c.low_memory and c.min_free_memory_mb == 250 and c.catalogue_source == "phoneclub"
