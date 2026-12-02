from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import mongomock
import pytest
from pymongo.errors import DuplicateKeyError

CRAWLER_ROOT = Path(__file__).resolve().parent.parent
if str(CRAWLER_ROOT) not in sys.path:
    sys.path.insert(0, str(CRAWLER_ROOT))

from database.mongo_price_repo import MongoPriceRepository  # noqa: E402
from logger import get_logger  # noqa: E402


@pytest.fixture()
def repo(tmp_path: Path) -> MongoPriceRepository:
    logger = get_logger("test.mongo_price_repo", log_dir=tmp_path / "logs")
    client = mongomock.MongoClient()
    repository = MongoPriceRepository(
        uri=None,
        db_name="sellit_price_tracker_test",
        logger=logger,
        client=client,
    )
    yield repository
    repository.close()


def test_full_price_lifecycle_and_failed_scan_preservation(
    repo: MongoPriceRepository,
) -> None:
    job_id = repo.save_crawl_status(
        competitor="Cashify",
        status="RUNNING",
        total_phones=1,
    )

    url = "https://www.cashify.in/sell-old-mobile-phone/used-apple-iphone-16-8-gb-256-gb"

    # 1. First successful price -> saves latest + 1st history entry (previousPrice=None)
    t1 = datetime(2026, 11, 27, 3, 30, 0, tzinfo=timezone.utc)
    res1 = repo.save_latest_price(
        competitor="Cashify",
        brand="Apple",
        model="iPhone 16",
        storage="256GB",
        status="SUCCESS",
        upto_price=54720,
        source_url=url,
        checked_at=t1,
        crawl_job_id=job_id,
    )
    assert res1["historyRecorded"] is True
    assert res1["record"]["uptoPrice"] == 54720
    assert res1["record"]["status"] == "SUCCESS"
    assert res1["record"]["checkedAt"].replace(tzinfo=timezone.utc) == t1
    assert repo.get_previous_price("Cashify", "Apple", "iPhone 16", "256GB") == 54720
    assert repo.get_last_successful_price("Cashify", "Apple", "iPhone 16", "256GB") == 54720

    # 2. Same price scanned again -> updates checkedAt, NO duplicate latest or history entry
    t2 = datetime(2026, 11, 27, 15, 30, 0, tzinfo=timezone.utc)
    res2 = repo.save_latest_price(
        competitor="Cashify",
        brand="Apple",
        model="iPhone 16",
        storage="256 GB",  # normalized storage key matches '256GB'
        status="SUCCESS",
        upto_price=54720,
        source_url=url,
        checked_at=t2,
        crawl_job_id=job_id,
    )
    assert res2["historyRecorded"] is False
    assert repo.competitor_prices.count_documents({}) == 1
    assert repo.price_history.count_documents({}) == 1
    assert res2["record"]["checkedAt"].replace(tzinfo=timezone.utc) == t2

    # 3. Price increase -> updates latest + creates history with previousPrice=54720
    t3 = datetime(2026, 11, 28, 3, 30, 0, tzinfo=timezone.utc)
    res3 = repo.save_latest_price(
        competitor="Cashify",
        brand="Apple",
        model="iPhone 16",
        storage="256GB",
        status="SUCCESS",
        upto_price=56000,
        source_url=url,
        checked_at=t3,
        crawl_job_id=job_id,
    )
    assert res3["historyRecorded"] is True
    assert res3["record"]["uptoPrice"] == 56000
    assert repo.price_history.count_documents({}) == 2

    # 4. Price decrease -> updates latest + creates history with previousPrice=56000
    t4 = datetime(2026, 11, 28, 15, 30, 0, tzinfo=timezone.utc)
    res4 = repo.save_latest_price(
        competitor="Cashify",
        brand="Apple",
        model="iPhone 16",
        storage="256GB",
        status="SUCCESS",
        upto_price=52500,
        source_url=url,
        checked_at=t4,
        crawl_job_id=job_id,
    )
    assert res4["historyRecorded"] is True
    assert res4["record"]["uptoPrice"] == 52500
    assert repo.price_history.count_documents({}) == 3

    # 5. Failed extraction -> preserves last successful price (52500) & never pollutes history
    t5 = datetime(2026, 11, 29, 3, 30, 0, tzinfo=timezone.utc)
    res5 = repo.save_latest_price(
        competitor="Cashify",
        brand="Apple",
        model="iPhone 16",
        storage="256GB",
        status="FAILED",
        upto_price=None,
        source_url=url,
        checked_at=t5,
        crawl_job_id=job_id,
        error_message="Timeout locating Get Upto element",
    )
    assert res5["historyRecorded"] is False
    assert res5["record"]["status"] == "FAILED"
    assert res5["record"]["uptoPrice"] == 52500
    assert repo.get_last_successful_price("Cashify", "Apple", "iPhone 16", "256GB") == 52500
    assert repo.price_history.count_documents({}) == 3

    repo.save_crawl_log(
        crawl_job_id=job_id,
        competitor="Cashify",
        level="ERROR",
        message="Timeout locating Get Upto element",
        brand="Apple",
        model="iPhone 16",
        storage="256GB",
        scan_status="FAILED",
    )

    # 6. Extra question stop -> status=EXTRA_QUESTION_STOPPED, preserves 52500
    t6 = datetime(2026, 11, 29, 15, 30, 0, tzinfo=timezone.utc)
    res6 = repo.save_latest_price(
        competitor="Cashify",
        brand="Apple",
        model="iPhone 16",
        storage="256GB",
        status="EXTRA_QUESTION_STOPPED",
        upto_price=None,
        source_url=url,
        checked_at=t6,
        crawl_job_id=job_id,
        error_message="Device condition question appeared after storage selection",
    )
    assert res6["historyRecorded"] is False
    assert res6["record"]["status"] == "EXTRA_QUESTION_STOPPED"
    assert res6["record"]["uptoPrice"] == 52500
    assert repo.get_last_successful_price("Cashify", "Apple", "iPhone 16", "256GB") == 52500
    assert repo.price_history.count_documents({}) == 3

    repo.save_crawl_log(
        crawl_job_id=job_id,
        competitor="Cashify",
        level="WARN",
        message="Extra condition question stopped scan",
        brand="Apple",
        model="iPhone 16",
        storage="256GB",
        scan_status="EXTRA_QUESTION_STOPPED",
    )

    # Update final crawl status
    repo.save_crawl_status(
        crawl_job_id=job_id,
        competitor="Cashify",
        status="COMPLETED",
        completed_at=t6,
        total_phones=6,
        successful=4,
        failed=1,
        unavailable=0,
        extra_question_stopped=1,
    )

    job_doc = repo.crawl_jobs.find_one({"_id": job_id})
    assert job_doc is not None
    assert job_doc["status"] == "COMPLETED"
    assert job_doc["extraQuestionStopped"] == 1
    assert repo.crawl_logs.count_documents({"crawlJobId": job_id}) == 2

    # Verify history chronological sequence
    history_rows = list(repo.price_history.find().sort("checkedAt", 1))
    assert [(h["previousPrice"], h["uptoPrice"]) for h in history_rows] == [
        (None, 54720),
        (54720, 56000),
        (56000, 52500),
    ]


def test_unavailable_initial_scan_and_unique_index_protection(
    repo: MongoPriceRepository,
) -> None:
    res = repo.save_latest_price(
        competitor="Cashify",
        brand="Apple",
        model="iPhone 12 Mini",
        storage="64GB",
        status="UNAVAILABLE",
        upto_price=None,
        source_url="https://www.cashify.in/sell-old-mobile-phone/used-apple-iphone-12-mini",
    )
    assert res["record"]["uptoPrice"] is None
    assert res["record"]["status"] == "UNAVAILABLE"
    assert repo.price_history.count_documents({}) == 0

    # Unique logical index rejects direct duplicate insertion
    with pytest.raises(DuplicateKeyError):
        repo.competitor_prices.insert_one(
            {
                "competitorId": res["record"]["competitorId"],
                "competitor": "Cashify",
                "brand": "Apple",
                "model": "iPhone 12 Mini",
                "storage": "64GB",
                "storageKey": "64gb",
                "uptoPrice": 15000,
                "currency": "INR",
                "status": "SUCCESS",
                "checkedAt": datetime.now(timezone.utc),
            }
        )
