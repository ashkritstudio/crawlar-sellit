from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import threading
from typing import Optional

from config import load_config
from database.mongo_price_repo import MongoPriceRepository
from logger import get_logger
from scheduling.crawl_runner import CashifyCrawlRunner
from scheduling.job_coordinator import MongoJobCoordinator
from scheduling.missed import missed_sites
from scheduling.scheduler import CrawlerSchedulerService


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Sellit Persistent Crawler Worker (APScheduler 9 AM & 9 PM IST + Manual Job Queue)"
    )
    parser.add_argument(
        "--dry-schedule",
        action="store_true",
        help="Print the next scheduled 9:00 AM / 9:00 PM IST run times and exit.",
    )
    parser.add_argument(
        "--run-once",
        action="store_true",
        help="Enqueue (if no job is active) and run a single crawl pass, then exit.",
    )
    parser.add_argument(
        "--process-queue-once",
        action="store_true",
        help="Process one queued/resumed/incomplete job from MongoDB if present and exit.",
    )
    parser.add_argument(
        "--brand",
        default=None,
        help="Optional brand filter when testing with --run-once (e.g. Apple).",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Optional model name with --run-once (Phone Club catalogue only, e.g. 'iPhone 13').",
    )
    parser.add_argument(
        "--triggered-by",
        default="worker_cli_run_once",
        help="Who started the run, saved on the crawl job (e.g. nightly, admin:<request id>).",
    )
    parser.add_argument(
        "--missed-only",
        action="store_true",
        help="With --run-once: check only the sites the last night did not price properly.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = load_config()
    logger = get_logger(
        name="sellit.crawler.worker",
        log_dir=config.log_dir,
        level=config.log_level,
    )

    if args.dry_schedule:
        # Does not require live MongoDB to preview APScheduler IST trigger times
        import pytz
        from apscheduler.schedulers.background import BackgroundScheduler
        from apscheduler.triggers.cron import CronTrigger
        from datetime import datetime, timezone

        tz = pytz.timezone(config.crawl_timezone)
        sched = BackgroundScheduler(timezone=tz)
        trigger = CronTrigger(
            hour=config.crawl_schedule_hours,
            minute=config.crawl_schedule_minute,
            second=0,
            timezone=tz,
        )
        now_tz = datetime.now(tz)
        upcoming = []
        prev = None
        for _ in range(6):
            nxt = trigger.get_next_fire_time(prev, now_tz)
            if nxt is None:
                break
            upcoming.append(
                {
                    "ist": nxt.astimezone(tz).isoformat(),
                    "utc": nxt.astimezone(timezone.utc).isoformat(),
                }
            )
            prev = nxt
            now_tz = nxt

        print(
            json.dumps(
                {
                    "timezone": config.crawl_timezone,
                    "scheduleHours": config.crawl_schedule_hours,
                    "scheduleMinute": config.crawl_schedule_minute,
                    "upcomingRuns": upcoming,
                },
                indent=2,
            )
        )
        return 0

    if not config.mongodb_uri:
        logger.error(
            "MONGODB_URI is required for persistent worker execution.",
            hint="Set MONGODB_URI in crawler/.env before starting worker.py.",
        )
        return 1

    stop_event = threading.Event()

    def _handle_signal(signum: int, _frame: Optional[object]) -> None:
        logger.warning("Received shutdown signal; stopping gracefully", signal=signum)
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    price_repo = MongoPriceRepository(
        uri=config.mongodb_uri,
        db_name=config.mongodb_db_name,
        logger=logger,
    )
    coordinator = MongoJobCoordinator(
        price_repo=price_repo,
        logger=logger,
        lease_seconds=config.worker_lease_seconds,
    )
    runner = CashifyCrawlRunner(
        config=config,
        logger=logger,
        price_repo=price_repo,
        coordinator=coordinator,
        stop_event=stop_event,
    )
    scheduler_service = CrawlerSchedulerService(
        config=config,
        logger=logger,
        coordinator=coordinator,
        runner=runner,
        stop_event=stop_event,
    )

    try:
        if args.run_once:
            # BBK / CFP first (plain HTTP, light); whatever happens there, Cashify still runs.
            light = os.getenv("LIGHT_SITES", "").strip()
            if args.missed_only:
                from light_run import site_names

                sites = [*site_names(light), config.competitor_name]
                missed = missed_sites(price_repo.crawl_jobs, sites)
                logger.info("Sites the night missed", missed=missed)
                light = ",".join(s for s in missed if s != config.competitor_name)
                args.triggered_by = "nightly"
            if light:
                try:
                    from light_run import run as run_light, site_names

                    run_light(
                        site_names(light), price_repo, logger, args.triggered_by,
                        args.brand, args.model, config.phoneclub_models_collection,
                    )
                except Exception as err:  # noqa: BLE001
                    logger.error("BBK / CFP price check could not run", error=str(err)[:300])
            if args.missed_only and config.competitor_name not in missed:
                return 0
            job_id, created = coordinator.enqueue_manual_job(
                competitor=config.competitor_name,
                triggered_by=args.triggered_by,
                brand_filter=args.brand,
                model_filter=args.model,
            )
            logger.info(
                "Worker run-once triggered",
                job_id=str(job_id),
                newly_queued=created,
                brand_filter=args.brand,
                model_filter=args.model,
            )
            outcome = scheduler_service.process_next_pending_job()
            # newlyQueued false: an unfinished earlier run was continued instead of this one.
            print(json.dumps({"jobId": str(job_id), "outcome": outcome, "newlyQueued": created}, indent=2))
            # INTERRUPTED_FOR_RESUME: stopped at a checkpoint (low memory / shutdown); next run resumes.
            return 0 if outcome in {"COMPLETED", "PAUSED", "CANCELLED", "INTERRUPTED_FOR_RESUME"} else 1

        if args.process_queue_once:
            outcome = scheduler_service.process_next_pending_job()
            print(json.dumps({"outcome": outcome}, indent=2))
            return 0

        logger.info(
            "Starting persistent Sellit crawler worker",
            competitor=config.competitor_name,
            timezone=config.crawl_timezone,
            schedule_hours=config.crawl_schedule_hours,
            worker_id=coordinator.worker_id,
        )
        scheduler_service.run_forever()
        return 0
    finally:
        price_repo.close()


if __name__ == "__main__":
    sys.exit(main())
