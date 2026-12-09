from __future__ import annotations

import os
import socket
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError

from database.mongo_price_repo import MongoPriceRepository
from logger import StructuredLogger


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def default_worker_id() -> str:
    host = socket.gethostname()
    pid = os.getpid()
    short = uuid.uuid4().hex[:8]
    return f"{host}:{pid}:{short}"


class MongoJobCoordinator:
    """
    Coordinates scheduled and manual crawl jobs in MongoDB Atlas with:
      - Overlapping job prevention (active-job check + distributed lease + sparse unique slot key)
      - Checkpoint persistence (`crawl_checkpoints`) for safe resume across pause or worker restart
      - Cooperative pause / resume / cancel signals
      - Heartbeats and stale-worker crash recovery
    """

    ACTIVE_STATUSES = ["PENDING", "RUNNING", "PAUSED"]

    def __init__(
        self,
        price_repo: MongoPriceRepository,
        logger: StructuredLogger,
        worker_id: Optional[str] = None,
        lease_seconds: int = 120,
    ) -> None:
        self.repo = price_repo
        self.db = price_repo.db
        self.crawl_jobs = price_repo.crawl_jobs
        self.crawl_logs = price_repo.crawl_logs
        self.checkpoints = self.db["crawl_checkpoints"]
        self.locks = self.db["crawler_locks"]
        self.logger = logger
        self.worker_id = worker_id or default_worker_id()
        self.lease_seconds = max(30, int(lease_seconds))
        self._ensure_indexes()

    def _ensure_indexes(self) -> None:
        self.checkpoints.create_index([("crawlJobId", ASCENDING)], unique=True)
        self.crawl_jobs.create_index(
            [("scheduleSlotKey", ASCENDING)], unique=True, sparse=True
        )
        self.crawl_jobs.create_index([("status", ASCENDING), ("createdAt", ASCENDING)])

    def _lock_id(self, competitor: str) -> str:
        return f"lock:{competitor.strip().lower()}"

    def acquire_worker_lease(self, competitor: str, job_id: ObjectId) -> bool:
        now = utc_now()
        expires = now + timedelta(seconds=self.lease_seconds)
        lock_id = self._lock_id(competitor)

        existing = self.locks.find_one({"_id": lock_id})
        if existing is None:
            try:
                self.locks.insert_one(
                    {
                        "_id": lock_id,
                        "competitor": competitor.strip(),
                        "workerId": self.worker_id,
                        "jobId": job_id,
                        "acquiredAt": now,
                        "heartbeatAt": now,
                        "leaseExpiresAt": expires,
                    }
                )
                return True
            except DuplicateKeyError:
                pass

        updated = self.locks.find_one_and_update(
            {
                "_id": lock_id,
                "$or": [
                    {"workerId": self.worker_id},
                    {"leaseExpiresAt": {"$lte": now}},
                ],
            },
            {
                "$set": {
                    "competitor": competitor.strip(),
                    "workerId": self.worker_id,
                    "jobId": job_id,
                    "heartbeatAt": now,
                    "leaseExpiresAt": expires,
                }
            },
            return_document=ReturnDocument.AFTER,
        )
        return updated is not None and updated.get("workerId") == self.worker_id

    def renew_worker_lease(self, competitor: str, job_id: ObjectId) -> None:
        now = utc_now()
        expires = now + timedelta(seconds=self.lease_seconds)
        self.locks.update_one(
            {"_id": self._lock_id(competitor), "workerId": self.worker_id},
            {
                "$set": {
                    "jobId": job_id,
                    "heartbeatAt": now,
                    "leaseExpiresAt": expires,
                }
            },
        )
        self.crawl_jobs.update_one(
            {"_id": job_id, "workerId": self.worker_id},
            {"$set": {"heartbeatAt": now}},
        )

    def release_worker_lease(self, competitor: str) -> None:
        self.locks.delete_one(
            {"_id": self._lock_id(competitor), "workerId": self.worker_id}
        )

    def has_active_or_paused_job(self, competitor: str) -> Optional[dict[str, Any]]:
        return self.crawl_jobs.find_one(
            {
                "competitor": competitor.strip(),
                "status": {"$in": self.ACTIVE_STATUSES},
            },
            sort=[("createdAt", DESCENDING)],
        )

    def enqueue_scheduled_job(
        self,
        competitor: str,
        slot_key: str,
        triggered_by: str = "apscheduler_ist",
        brand_filter: Optional[str] = None,
    ) -> tuple[Optional[ObjectId], bool]:
        """
        Enqueues a scheduled crawl job only if:
          1. No PENDING / RUNNING / PAUSED job exists for this competitor.
          2. This `scheduleSlotKey` has never been created before (prevents duplicate
             schedules from triggering twice on clock jitter or multi-worker overlap).
        """
        active = self.has_active_or_paused_job(competitor)
        if active is not None:
            self.logger.warning(
                "Skipping scheduled crawl because an active or paused job already exists",
                competitor=competitor,
                slot_key=slot_key,
                existing_job_id=str(active["_id"]),
                existing_status=active.get("status"),
            )
            return None, False

        comp_id = self.repo.ensure_competitor(competitor)
        now = utc_now()
        doc: dict[str, Any] = {
            "competitor": competitor.strip(),
            "competitorId": comp_id,
            "status": "PENDING",
            "controlSignal": "NONE",
            "triggerType": "SCHEDULED",
            "triggeredBy": triggered_by,
            "scheduleSlotKey": slot_key,
            "brandFilter": brand_filter.strip() if brand_filter else None,
            "totalPhones": 0,
            "processedPhones": 0,
            "successful": 0,
            "failed": 0,
            "unavailable": 0,
            "extraQuestionStopped": 0,
            "progressPercent": 0,
            "resumeCount": 0,
            "currentItem": None,
            "startedAt": None,
            "completedAt": None,
            "pausedAt": None,
            "resumedAt": None,
            "cancelledAt": None,
            "heartbeatAt": None,
            "workerId": None,
            "errorMessage": None,
            "createdAt": now,
        }

        try:
            res = self.crawl_jobs.insert_one(doc)
        except DuplicateKeyError:
            self.logger.warning(
                "Duplicate schedule slot blocked by unique index",
                competitor=competitor,
                slot_key=slot_key,
            )
            return None, False

        job_id = res.inserted_id
        self.repo.save_crawl_log(
            crawl_job_id=job_id,
            competitor=competitor,
            level="INFO",
            message=f"Scheduled crawl job queued for slot {slot_key}",
            metadata={"triggerType": "SCHEDULED", "slotKey": slot_key},
        )
        return job_id, True

    def enqueue_manual_job(
        self,
        competitor: str,
        triggered_by: str = "cli_manual",
        brand_filter: Optional[str] = None,
        model_filter: Optional[str] = None,
    ) -> tuple[Optional[ObjectId], bool]:
        active = self.has_active_or_paused_job(competitor)
        if active is not None:
            return active["_id"], False

        comp_id = self.repo.ensure_competitor(competitor)
        now = utc_now()
        res = self.crawl_jobs.insert_one(
            {
                "competitor": competitor.strip(),
                "competitorId": comp_id,
                "status": "PENDING",
                "controlSignal": "NONE",
                "triggerType": "MANUAL",
                "triggeredBy": triggered_by,
                "brandFilter": brand_filter.strip() if brand_filter else None,
                "modelFilter": model_filter.strip() if model_filter else None,
                "totalPhones": 0,
                "processedPhones": 0,
                "successful": 0,
                "failed": 0,
                "unavailable": 0,
                "extraQuestionStopped": 0,
                "progressPercent": 0,
                "resumeCount": 0,
                "currentItem": None,
                "startedAt": None,
                "completedAt": None,
                "pausedAt": None,
                "resumedAt": None,
                "cancelledAt": None,
                "heartbeatAt": None,
                "workerId": None,
                "errorMessage": None,
                "createdAt": now,
            }
        )
        job_id = res.inserted_id
        self.repo.save_crawl_log(
            crawl_job_id=job_id,
            competitor=competitor,
            level="INFO",
            message=f"Manual crawl job queued by {triggered_by}",
            metadata={"triggerType": "MANUAL"},
        )
        return job_id, True

    def claim_next_job(self, competitor: str) -> Optional[dict[str, Any]]:
        """
        Safely claims the next job to execute for `competitor`:
          1. Recover an interrupted RUNNING job whose worker heartbeat expired (crash recovery).
          2. Resume a PAUSED job whose `controlSignal` is `RESUME`.
          3. Claim the oldest PENDING job (only when no RUNNING or PAUSED job exists).
        """
        comp_clean = competitor.strip()
        now = utc_now()
        stale_before = now - timedelta(seconds=self.lease_seconds)

        # 1. Crash/restart recovery: stale RUNNING job
        stale_running = self.crawl_jobs.find_one(
            {
                "competitor": comp_clean,
                "status": "RUNNING",
                "$or": [
                    {"heartbeatAt": {"$lte": stale_before}},
                    {"heartbeatAt": None, "startedAt": {"$lte": stale_before}},
                    {"heartbeatAt": {"$exists": False}, "startedAt": {"$lte": stale_before}},
                ],
            },
            sort=[("startedAt", ASCENDING)],
        )
        if stale_running is not None:
            job_id = stale_running["_id"]
            if self.acquire_worker_lease(comp_clean, job_id):
                reclaimed = self.crawl_jobs.find_one_and_update(
                    {"_id": job_id, "status": "RUNNING"},
                    {
                        "$set": {
                            "workerId": self.worker_id,
                            "heartbeatAt": now,
                            "resumedAt": now,
                            "controlSignal": "NONE",
                        },
                        "$inc": {"resumeCount": 1},
                    },
                    return_document=ReturnDocument.AFTER,
                )
                if reclaimed is not None:
                    self.repo.save_crawl_log(
                        crawl_job_id=job_id,
                        competitor=comp_clean,
                        level="WARN",
                        message="Worker restart recovery: reclaimed incomplete RUNNING job from checkpoint.",
                        metadata={"workerId": self.worker_id, "resumeCount": reclaimed.get("resumeCount", 1)},
                    )
                    return reclaimed
            return None

        # If another live RUNNING job exists, do not overlap
        live_running = self.crawl_jobs.find_one(
            {"competitor": comp_clean, "status": "RUNNING"}
        )
        if live_running is not None:
            return None

        # 2. Resume PAUSED job when requested
        resume_candidate = self.crawl_jobs.find_one(
            {
                "competitor": comp_clean,
                "status": "PAUSED",
                "controlSignal": "RESUME",
            },
            sort=[("createdAt", ASCENDING)],
        )
        if resume_candidate is not None:
            job_id = resume_candidate["_id"]
            if self.acquire_worker_lease(comp_clean, job_id):
                resumed = self.crawl_jobs.find_one_and_update(
                    {"_id": job_id, "status": "PAUSED", "controlSignal": "RESUME"},
                    {
                        "$set": {
                            "status": "RUNNING",
                            "controlSignal": "NONE",
                            "workerId": self.worker_id,
                            "heartbeatAt": now,
                            "resumedAt": now,
                        },
                        "$inc": {"resumeCount": 1},
                    },
                    return_document=ReturnDocument.AFTER,
                )
                if resumed is not None:
                    self.repo.save_crawl_log(
                        crawl_job_id=job_id,
                        competitor=comp_clean,
                        level="INFO",
                        message="Resumed paused crawl job from checkpoint.",
                        metadata={"workerId": self.worker_id, "resumeCount": resumed.get("resumeCount", 1)},
                    )
                    return resumed
            return None

        # If a PAUSED job is waiting (not cancelled/resumed), do not start a new overlapping PENDING job
        paused_job = self.crawl_jobs.find_one(
            {"competitor": comp_clean, "status": "PAUSED"}
        )
        if paused_job is not None:
            return None

        # 3. Claim oldest PENDING job
        pending = self.crawl_jobs.find_one(
            {"competitor": comp_clean, "status": "PENDING"},
            sort=[("createdAt", ASCENDING)],
        )
        if pending is None:
            return None

        job_id = pending["_id"]
        if not self.acquire_worker_lease(comp_clean, job_id):
            return None

        claimed = self.crawl_jobs.find_one_and_update(
            {"_id": job_id, "status": "PENDING"},
            {
                "$set": {
                    "status": "RUNNING",
                    "controlSignal": "NONE",
                    "workerId": self.worker_id,
                    "startedAt": pending.get("startedAt") or now,
                    "heartbeatAt": now,
                }
            },
            return_document=ReturnDocument.AFTER,
        )
        if claimed is None:
            self.release_worker_lease(comp_clean)
            return None

        self.repo.save_crawl_log(
            crawl_job_id=job_id,
            competitor=comp_clean,
            level="INFO",
            message=f"Worker {self.worker_id} claimed crawl job.",
            metadata={"triggerType": claimed.get("triggerType")},
        )
        return claimed

    def get_completed_variant_keys(self, job_id: ObjectId) -> set[str]:
        doc = self.checkpoints.find_one({"crawlJobId": job_id})
        if not doc:
            return set()
        return set(doc.get("completedVariantKeys", []))

    def initialize_job_total(
        self, job_id: ObjectId, total_phones: int, completed_count: int = 0
    ) -> None:
        progress = (
            round((completed_count / total_phones) * 100, 1)
            if total_phones > 0
            else 0
        )
        self.crawl_jobs.update_one(
            {"_id": job_id},
            {
                "$set": {
                    "totalPhones": int(total_phones),
                    "processedPhones": int(completed_count),
                    "progressPercent": progress,
                    "heartbeatAt": utc_now(),
                }
            },
        )

    def update_current_item(
        self,
        job_id: ObjectId,
        brand: str,
        model: str,
        storage: str,
        variant_key: str,
    ) -> None:
        self.crawl_jobs.update_one(
            {"_id": job_id},
            {
                "$set": {
                    "currentItem": {
                        "brand": brand,
                        "model": model,
                        "storage": storage,
                        "variantKey": variant_key,
                    },
                    "heartbeatAt": utc_now(),
                }
            },
        )

    def record_item_completion(
        self,
        job_id: ObjectId,
        competitor: str,
        variant_key: str,
        outcome_status: str,
        total_phones: int,
    ) -> dict[str, Any]:
        now = utc_now()
        self.checkpoints.update_one(
            {"crawlJobId": job_id},
            {
                "$setOnInsert": {"crawlJobId": job_id, "competitor": competitor.strip()},
                "$addToSet": {"completedVariantKeys": variant_key},
                "$set": {"lastVariantKey": variant_key, "updatedAt": now},
            },
            upsert=True,
        )

        checkpoint = self.checkpoints.find_one({"crawlJobId": job_id})
        processed_count = len(checkpoint.get("completedVariantKeys", [])) if checkpoint else 0
        progress = (
            min(100.0, round((processed_count / total_phones) * 100, 1))
            if total_phones > 0
            else 0.0
        )

        inc_field = {
            "SUCCESS": "successful",
            "FAILED": "failed",
            "UNAVAILABLE": "unavailable",
            "EXTRA_QUESTION_STOPPED": "extraQuestionStopped",
        }.get(outcome_status, "failed")

        updated = self.crawl_jobs.find_one_and_update(
            {"_id": job_id},
            {
                "$inc": {inc_field: 1},
                "$set": {
                    "processedPhones": processed_count,
                    "progressPercent": progress,
                    "heartbeatAt": now,
                },
            },
            return_document=ReturnDocument.AFTER,
        )
        return updated or {}

    def poll_control_signal(self, job_id: ObjectId) -> str:
        doc = self.crawl_jobs.find_one({"_id": job_id}, {"controlSignal": 1, "status": 1})
        if not doc:
            return "CANCEL"
        if doc.get("status") == "CANCELLED":
            return "CANCEL"
        if doc.get("status") == "PAUSED":
            return "PAUSE"
        return str(doc.get("controlSignal") or "NONE")

    def request_pause(
        self, competitor: str, job_id: ObjectId | str | None = None
    ) -> Optional[dict[str, Any]]:
        now = utc_now()
        flt: dict[str, Any] = {"competitor": competitor.strip()}
        if job_id is not None:
            flt["_id"] = ObjectId(job_id) if isinstance(job_id, str) else job_id
        else:
            flt["status"] = {"$in": ["PENDING", "RUNNING"]}

        job = self.crawl_jobs.find_one(flt, sort=[("createdAt", DESCENDING)])
        if not job:
            return None

        if job["status"] == "PENDING":
            return self.crawl_jobs.find_one_and_update(
                {"_id": job["_id"], "status": "PENDING"},
                {"$set": {"status": "PAUSED", "pausedAt": now, "controlSignal": "NONE"}},
                return_document=ReturnDocument.AFTER,
            )

        if job["status"] == "RUNNING":
            return self.crawl_jobs.find_one_and_update(
                {"_id": job["_id"], "status": "RUNNING"},
                {"$set": {"controlSignal": "PAUSE"}},
                return_document=ReturnDocument.AFTER,
            )

        return job

    def request_resume(
        self, competitor: str, job_id: ObjectId | str | None = None
    ) -> Optional[dict[str, Any]]:
        flt: dict[str, Any] = {"competitor": competitor.strip(), "status": "PAUSED"}
        if job_id is not None:
            flt["_id"] = ObjectId(job_id) if isinstance(job_id, str) else job_id

        return self.crawl_jobs.find_one_and_update(
            flt,
            {"$set": {"controlSignal": "RESUME"}},
            sort=[("createdAt", DESCENDING)],
            return_document=ReturnDocument.AFTER,
        )

    def request_cancel(
        self, competitor: str, job_id: ObjectId | str | None = None
    ) -> Optional[dict[str, Any]]:
        now = utc_now()
        flt: dict[str, Any] = {"competitor": competitor.strip()}
        if job_id is not None:
            flt["_id"] = ObjectId(job_id) if isinstance(job_id, str) else job_id
        else:
            flt["status"] = {"$in": self.ACTIVE_STATUSES}

        job = self.crawl_jobs.find_one(flt, sort=[("createdAt", DESCENDING)])
        if not job:
            return None

        if job["status"] in {"PENDING", "PAUSED"}:
            return self.crawl_jobs.find_one_and_update(
                {"_id": job["_id"]},
                {
                    "$set": {
                        "status": "CANCELLED",
                        "controlSignal": "NONE",
                        "cancelledAt": now,
                        "completedAt": now,
                        "currentItem": None,
                    }
                },
                return_document=ReturnDocument.AFTER,
            )

        if job["status"] == "RUNNING":
            return self.crawl_jobs.find_one_and_update(
                {"_id": job["_id"], "status": "RUNNING"},
                {"$set": {"controlSignal": "CANCEL"}},
                return_document=ReturnDocument.AFTER,
            )

        return job

    def mark_paused(self, job_id: ObjectId, competitor: str, reason: str = "Paused safely") -> None:
        now = utc_now()
        self.crawl_jobs.update_one(
            {"_id": job_id},
            {
                "$set": {
                    "status": "PAUSED",
                    "controlSignal": "NONE",
                    "pausedAt": now,
                    "heartbeatAt": now,
                }
            },
        )
        self.repo.save_crawl_log(
            crawl_job_id=job_id,
            competitor=competitor,
            level="INFO",
            message=reason,
        )
        self.release_worker_lease(competitor)

    def mark_cancelled(
        self, job_id: ObjectId, competitor: str, reason: str = "Cancelled safely by request"
    ) -> None:
        now = utc_now()
        self.crawl_jobs.update_one(
            {"_id": job_id},
            {
                "$set": {
                    "status": "CANCELLED",
                    "controlSignal": "NONE",
                    "cancelledAt": now,
                    "completedAt": now,
                    "currentItem": None,
                    "heartbeatAt": now,
                }
            },
        )
        self.repo.save_crawl_log(
            crawl_job_id=job_id,
            competitor=competitor,
            level="WARN",
            message=reason,
        )
        self.release_worker_lease(competitor)

    def mark_completed(self, job_id: ObjectId, competitor: str) -> None:
        now = utc_now()
        self.crawl_jobs.update_one(
            {"_id": job_id},
            {
                "$set": {
                    "status": "COMPLETED",
                    "controlSignal": "NONE",
                    "completedAt": now,
                    "currentItem": None,
                    "progressPercent": 100.0,
                    "heartbeatAt": now,
                }
            },
        )
        self.repo.save_crawl_log(
            crawl_job_id=job_id,
            competitor=competitor,
            level="INFO",
            message="Crawl job completed successfully.",
        )
        self.release_worker_lease(competitor)

    def mark_failed(self, job_id: ObjectId, competitor: str, error_message: str) -> None:
        now = utc_now()
        self.crawl_jobs.update_one(
            {"_id": job_id},
            {
                "$set": {
                    "status": "FAILED",
                    "controlSignal": "NONE",
                    "completedAt": now,
                    "currentItem": None,
                    "errorMessage": error_message,
                    "heartbeatAt": now,
                }
            },
        )
        self.repo.save_crawl_log(
            crawl_job_id=job_id,
            competitor=competitor,
            level="ERROR",
            message=f"Crawl job failed: {error_message}",
        )
        self.release_worker_lease(competitor)

    def mark_aborted_blocked(
        self, job_id: ObjectId, competitor: str, reason: str
    ) -> None:
        now = utc_now()
        self.crawl_jobs.update_one(
            {"_id": job_id},
            {
                "$set": {
                    "status": "ABORTED_BLOCKED",
                    "controlSignal": "NONE",
                    "completedAt": now,
                    "currentItem": None,
                    "errorMessage": reason,
                    "heartbeatAt": now,
                }
            },
        )
        self.repo.save_crawl_log(
            crawl_job_id=job_id,
            competitor=competitor,
            level="ERROR",
            message=f"Crawl job aborted due to access control: {reason}",
        )
        self.release_worker_lease(competitor)
