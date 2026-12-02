from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import mongomock
import pytest

from config import CrawlerConfig
from database.mongo_price_repo import MongoPriceRepository
from logger import get_logger
from scheduling.crawl_runner import CashifyCrawlRunner
from scheduling.job_coordinator import MongoJobCoordinator
from scheduling.scheduler import CrawlerSchedulerService


def _make_config(tmp_path: Path) -> CrawlerConfig:
    return CrawlerConfig(
        competitor_name="Cashify",
        competitor_url="https://www.cashify.in/",
        mongodb_uri="mongodb://localhost:27017",
        mongodb_db_name="sellit_scheduler_test",
        sqlite_fallback_path=tmp_path / "cache.db",
        headless=True,
        slow_mo_ms=0,
        viewport_width=1366,
        viewport_height=900,
        nav_timeout_ms=10000,
        action_timeout_ms=5000,
        action_delay_min_ms=0,
        action_delay_max_ms=0,
        enable_tracing=False,
        screenshot_on_error=False,
        screenshot_dir=tmp_path / "screenshots",
        trace_dir=tmp_path / "traces",
        log_dir=tmp_path / "logs",
        log_level="INFO",
        crawl_timezone="Asia/Kolkata",
        crawl_schedule_hours="9,21",
        crawl_schedule_minute=0,
        worker_poll_interval_seconds=1,
        worker_lease_seconds=30,
        worker_heartbeat_interval_seconds=5,
        auto_discover_on_empty=False,
    )


def _sample_catalogue() -> list[dict]:
    return [
        {
            "variantKey": "cashify|apple|iphone 14|ram:none|storage:128gb",
            "competitor": "Cashify",
            "brand": "Apple",
            "model": "iPhone 14",
            "storage": "128GB",
            "active": True,
        },
        {
            "variantKey": "cashify|apple|iphone 15|ram:none|storage:128gb",
            "competitor": "Cashify",
            "brand": "Apple",
            "model": "iPhone 15",
            "storage": "128GB",
            "active": True,
        },
        {
            "variantKey": "cashify|apple|iphone 16|ram:none|storage:256gb",
            "competitor": "Cashify",
            "brand": "Apple",
            "model": "iPhone 16",
            "storage": "256GB",
            "active": True,
        },
    ]


def test_apscheduler_twice_daily_ist_schedule_and_duplicate_slot_protection(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    logger = get_logger("test.scheduler.ist", cfg.log_dir, cfg.log_level)
    client = mongomock.MongoClient()
    repo = MongoPriceRepository(
        uri=None, db_name=cfg.mongodb_db_name, logger=logger, client=client
    )
    coord1 = MongoJobCoordinator(repo, logger, worker_id="worker-a", lease_seconds=30)
    coord2 = MongoJobCoordinator(repo, logger, worker_id="worker-b", lease_seconds=30)
    runner = CashifyCrawlRunner(cfg, logger, repo, coord1)
    sched1 = CrawlerSchedulerService(cfg, logger, coord1, runner)
    sched2 = CrawlerSchedulerService(cfg, logger, coord2, runner)

    # Verify next 4 runs strictly occur at 09:00 and 21:00 Asia/Kolkata (+05:30)
    next_runs = sched1.get_next_run_times(count=4)
    assert len(next_runs) == 4
    for r in next_runs:
        assert r["ist"].endswith("+05:30")
        hour = int(r["ist"][11:13])
        minute = int(r["ist"][14:16])
        assert hour in {9, 21}
        assert minute == 0

    # Two scheduler instances firing for the exact same 09:00 IST slot must create ONLY ONE job
    slot_dt = datetime(2026, 11, 27, 3, 30, 0, tzinfo=timezone.utc)  # 09:00 AM IST
    job1, created1 = sched1.trigger_scheduled_slot(now_dt=slot_dt)
    job2, created2 = sched2.trigger_scheduled_slot(now_dt=slot_dt)

    assert created1 is True
    assert job1 is not None
    assert created2 is False
    assert job2 is None
    assert repo.crawl_jobs.count_documents({}) == 1

    # Next slot (21:00 IST) is also blocked while the 09:00 job is still active (PENDING)
    evening_dt = datetime(2026, 11, 27, 15, 30, 0, tzinfo=timezone.utc)  # 09:00 PM IST
    job3, created3 = sched1.trigger_scheduled_slot(now_dt=evening_dt)
    assert created3 is False
    assert job3 is None


def test_pause_resume_and_checkpoint_completion(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    logger = get_logger("test.scheduler.pause_resume", cfg.log_dir, cfg.log_level)
    client = mongomock.MongoClient()
    repo = MongoPriceRepository(
        uri=None, db_name=cfg.mongodb_db_name, logger=logger, client=client
    )
    coord = MongoJobCoordinator(repo, logger, worker_id="worker-1", lease_seconds=30)

    processed_log: list[str] = []

    def fake_session(job, items, completed_keys):
        job_id = job["_id"]
        competitor = job["competitor"]
        for item in items:
            v_key = item["variantKey"]
            if v_key in completed_keys:
                continue

            sig = coord.poll_control_signal(job_id)
            if sig in {"PAUSE", "CANCEL"}:
                return sig

            # Process item
            repo.save_latest_price(
                competitor=competitor,
                brand=item["brand"],
                model=item["model"],
                storage=item["storage"],
                status="SUCCESS",
                upto_price=45000,
                source_url="https://www.cashify.in/test",
                crawl_job_id=job_id,
            )
            coord.record_item_completion(
                job_id=job_id,
                competitor=competitor,
                variant_key=v_key,
                outcome_status="SUCCESS",
                total_phones=len(items),
            )
            processed_log.append(v_key)

            # Simulate admin requesting PAUSE right after the 1st phone finishes
            if len(processed_log) == 1:
                coord.request_pause(competitor, job_id)

        return "COMPLETED"

    runner = CashifyCrawlRunner(
        cfg,
        logger,
        repo,
        coord,
        catalogue_loader=lambda _c, _b: _sample_catalogue(),
        session_runner=fake_session,
    )
    sched = CrawlerSchedulerService(cfg, logger, coord, runner)

    job_id, created = coord.enqueue_manual_job("Cashify", triggered_by="admin@sellit.co.in")
    assert created is True

    # Run 1 -> pauses cleanly after item 1
    outcome1 = sched.process_next_pending_job()
    assert outcome1 == "PAUSED"
    paused_doc = repo.crawl_jobs.find_one({"_id": job_id})
    assert paused_doc["status"] == "PAUSED"
    assert paused_doc["processedPhones"] == 1
    assert paused_doc["successful"] == 1
    assert paused_doc["pausedAt"] is not None

    # While PAUSED, another manual or scheduled job cannot overlap
    _, dup_created = coord.enqueue_scheduled_job("Cashify", "Cashify|2026-11-27|21:00IST")
    assert dup_created is False

    # Resume -> finishes remaining 2 items without reprocessing item 1
    coord.request_resume("Cashify", job_id)
    outcome2 = sched.process_next_pending_job()
    assert outcome2 == "COMPLETED"

    done_doc = repo.crawl_jobs.find_one({"_id": job_id})
    assert done_doc["status"] == "COMPLETED"
    assert done_doc["processedPhones"] == 3
    assert done_doc["successful"] == 3
    assert done_doc["resumeCount"] == 1
    assert done_doc["completedAt"] is not None
    assert len(processed_log) == 3
    assert len(set(processed_log)) == 3


def test_safe_cancel_and_worker_restart_recovery(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    logger = get_logger("test.scheduler.recovery", cfg.log_dir, cfg.log_level)
    client = mongomock.MongoClient()
    repo = MongoPriceRepository(
        uri=None, db_name=cfg.mongodb_db_name, logger=logger, client=client
    )

    # Worker 1 crashes midway after 1st variant (stale heartbeat > lease_seconds)
    coord1 = MongoJobCoordinator(repo, logger, worker_id="crashed-worker", lease_seconds=30)
    job_id, _ = coord1.enqueue_manual_job("Cashify", triggered_by="admin")
    claimed = coord1.claim_next_job("Cashify")
    assert claimed is not None

    catalogue = _sample_catalogue()
    coord1.record_item_completion(
        job_id=job_id,
        competitor="Cashify",
        variant_key=catalogue[0]["variantKey"],
        outcome_status="SUCCESS",
        total_phones=len(catalogue),
    )

    # Age heartbeat & lease to simulate Render worker restart after crash
    expired = datetime.now(timezone.utc) - timedelta(seconds=120)
    repo.crawl_jobs.update_one(
        {"_id": job_id}, {"$set": {"heartbeatAt": expired, "startedAt": expired}}
    )
    coord1.locks.update_one(
        {"_id": "lock:cashify"}, {"$set": {"leaseExpiresAt": expired}}
    )

    # Worker 2 boots up and reclaims incomplete RUNNING job from checkpoint
    coord2 = MongoJobCoordinator(repo, logger, worker_id="fresh-worker-2", lease_seconds=30)
    processed_by_worker2: list[str] = []

    def worker2_session(job, items, completed_keys):
        for item in items:
            if item["variantKey"] in completed_keys:
                continue
            processed_by_worker2.append(item["variantKey"])
            coord2.record_item_completion(
                job_id=job["_id"],
                competitor="Cashify",
                variant_key=item["variantKey"],
                outcome_status="SUCCESS",
                total_phones=len(items),
            )
            # Cancel after finishing 2nd item
            if len(processed_by_worker2) == 1:
                coord2.request_cancel("Cashify", job["_id"])
            if coord2.poll_control_signal(job["_id"]) == "CANCEL":
                return "CANCEL"
        return "COMPLETED"

    runner2 = CashifyCrawlRunner(
        cfg,
        logger,
        repo,
        coord2,
        catalogue_loader=lambda _c, _b: catalogue,
        session_runner=worker2_session,
    )
    sched2 = CrawlerSchedulerService(cfg, logger, coord2, runner2)
    outcome = sched2.process_next_pending_job()

    assert outcome == "CANCELLED"
    # Worker 2 skipped item 0 (already checkpointed) and processed only item 1 before cancelling
    assert processed_by_worker2 == [catalogue[1]["variantKey"]]

    final_doc = repo.crawl_jobs.find_one({"_id": job_id})
    assert final_doc["status"] == "CANCELLED"
    assert final_doc["resumeCount"] == 1
    assert final_doc["processedPhones"] == 2
    assert final_doc["cancelledAt"] is not None
    assert coord2.locks.count_documents({}) == 0
