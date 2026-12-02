from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any, Optional

import pytz
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from config import CrawlerConfig
from logger import StructuredLogger
from scheduling.crawl_runner import CashifyCrawlRunner
from scheduling.job_coordinator import MongoJobCoordinator


class CrawlerSchedulerService:
    """
    Persistent APScheduler + MongoDB job-queue worker service.

    Runs Cashify crawls twice daily at 9:00 AM and 9:00 PM IST (`Asia/Kolkata`),
    and continuously polls MongoDB `crawl_jobs` for:
      - Manual crawls queued from the Node.js Express Backend (`POST /api/crawler/run`)
      - Resume signals (`POST /api/crawler/resume`)
      - Interrupted RUNNING jobs after a worker restart
    """

    JOB_ID = "cashify_twice_daily_crawl"

    def __init__(
        self,
        config: CrawlerConfig,
        logger: StructuredLogger,
        coordinator: MongoJobCoordinator,
        runner: CashifyCrawlRunner,
        stop_event: Optional[threading.Event] = None,
    ) -> None:
        self.config = config
        self.logger = logger
        self.coordinator = coordinator
        self.runner = runner
        self.stop_event = stop_event or threading.Event()
        self.tz = pytz.timezone(config.crawl_timezone)
        self._exec_lock = threading.Lock()
        self._scheduler = BackgroundScheduler(timezone=self.tz)
        self._configure_schedule()

    def _configure_schedule(self) -> None:
        trigger = CronTrigger(
            hour=self.config.crawl_schedule_hours,
            minute=self.config.crawl_schedule_minute,
            second=0,
            timezone=self.tz,
        )
        self._scheduler.add_job(
            func=self.trigger_scheduled_slot,
            trigger=trigger,
            id=self.JOB_ID,
            name="Cashify Twice-Daily Crawl (9 AM & 9 PM IST)",
            max_instances=1,
            coalesce=True,
            misfire_grace_time=300,
            replace_existing=True,
        )

    @staticmethod
    def build_slot_key(competitor: str, when_dt: datetime, tz: pytz.BaseTzInfo) -> str:
        local_dt = when_dt.astimezone(tz) if when_dt.tzinfo else pytz.utc.localize(when_dt).astimezone(tz)
        return f"{competitor.strip()}|{local_dt.strftime('%Y-%m-%d|%H:%M')}IST"

    def trigger_scheduled_slot(self, now_dt: Optional[datetime] = None) -> tuple[Any, bool]:
        """
        Called by APScheduler at 09:00 and 21:00 Asia/Kolkata.
        Enqueues a `SCHEDULED` job in MongoDB only if no active/paused job exists
        and this date+hour slot has not already been enqueued.
        """
        current = now_dt or datetime.now(timezone.utc)
        slot_key = self.build_slot_key(self.config.competitor_name, current, self.tz)
        job_id, created = self.coordinator.enqueue_scheduled_job(
            competitor=self.config.competitor_name,
            slot_key=slot_key,
            triggered_by="apscheduler_ist",
        )
        if created:
            self.logger.info(
                "Scheduled IST crawl enqueued",
                slot_key=slot_key,
                job_id=str(job_id),
                timezone=self.config.crawl_timezone,
            )
        return job_id, created

    def process_next_pending_job(self) -> Optional[str]:
        """
        Claims at most one eligible job from MongoDB and executes it synchronously
        under `_exec_lock` to prevent any intra-process overlap.
        """
        if not self._exec_lock.acquire(blocking=False):
            return None

        try:
            job = self.coordinator.claim_next_job(self.config.competitor_name)
            if job is None:
                return None

            self.logger.info(
                "Executing claimed crawl job",
                job_id=str(job["_id"]),
                trigger_type=job.get("triggerType"),
                resume_count=job.get("resumeCount", 0),
            )
            return self.runner.run_job(job)
        finally:
            self._exec_lock.release()

    def get_next_run_times(self, count: int = 4) -> list[dict[str, str]]:
        """Computes upcoming scheduled 9:00 AM / 9:00 PM IST trigger timestamps."""
        job = self._scheduler.get_job(self.JOB_ID)
        if not job:
            return []

        trigger = job.trigger
        now_tz = datetime.now(self.tz)
        results: list[dict[str, str]] = []
        prev = None
        cursor = now_tz
        for _ in range(count):
            nxt = trigger.get_next_fire_time(prev, cursor)
            if nxt is None:
                break
            results.append(
                {
                    "ist": nxt.astimezone(self.tz).isoformat(),
                    "utc": nxt.astimezone(timezone.utc).isoformat(),
                }
            )
            prev = nxt
            cursor = nxt
        return results

    def start(self) -> None:
        if not self._scheduler.running:
            self._scheduler.start()
        next_runs = self.get_next_run_times(count=2)
        self.logger.info(
            "APScheduler started",
            timezone=self.config.crawl_timezone,
            hours=self.config.crawl_schedule_hours,
            minute=self.config.crawl_schedule_minute,
            next_runs=next_runs,
        )

    def shutdown(self) -> None:
        self.stop_event.set()
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)
        self.logger.info("Scheduler shutdown complete")

    def run_forever(self) -> None:
        self.start()
        try:
            while not self.stop_event.is_set():
                try:
                    self.process_next_pending_job()
                except Exception as loop_err:
                    self.logger.error(
                        "Error in worker queue polling loop",
                        error=str(loop_err),
                        exc_info=True,
                    )
                self.stop_event.wait(timeout=self.config.worker_poll_interval_seconds)
        finally:
            self.shutdown()
