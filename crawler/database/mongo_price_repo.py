from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.errors import DuplicateKeyError

from logger import StructuredLogger


LOG_DAYS = 90


def _parse_utc_timestamp(value: datetime | str | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _normalize_storage_key(storage: str) -> str:
    return "".join(storage.strip().lower().split())


class MongoPriceRepository:
    """
    MongoDB Atlas persistence layer for competitor prices, price history,
    crawl jobs, and crawl logs.

    Compatible with both the Python Playwright crawler and the Node.js Express
    Mongoose schemas (`competitors`, `competitor_prices`, `price_history`,
    `crawl_jobs`, `crawl_logs`).
    """

    VALID_PRICE_STATUSES = {"SUCCESS", "FAILED", "UNAVAILABLE", "EXTRA_QUESTION_STOPPED"}
    VALID_JOB_STATUSES = {
        "PENDING",
        "RUNNING",
        "PAUSED",
        "COMPLETED",
        "CANCELLED",
        "FAILED",
        "ABORTED_BLOCKED",
    }

    def __init__(
        self,
        uri: Optional[str],
        db_name: str,
        logger: StructuredLogger,
        client: Optional[MongoClient] = None,
    ) -> None:
        self.logger = logger
        if client is not None:
            self.client = client
        else:
            if not uri:
                raise ValueError("MONGODB_URI is required to connect MongoPriceRepository.")
            self.client = MongoClient(uri, serverSelectionTimeoutMS=10000)
            self.client.admin.command("ping")

        self.db = self.client[db_name]
        self.competitors = self.db["competitors"]
        self.competitor_prices = self.db["competitor_prices"]
        self.price_history = self.db["price_history"]
        self.crawl_jobs = self.db["crawl_jobs"]
        self.crawl_logs = self.db["crawl_logs"]

        self.ensure_indexes()

    def ensure_indexes(self) -> None:
        self.competitors.create_index([("name", ASCENDING)], unique=True)

        # Unique logical key: competitor + brand + model + storage (and competitorId + ...)
        self.competitor_prices.create_index(
            [
                ("competitor", ASCENDING),
                ("brand", ASCENDING),
                ("model", ASCENDING),
                ("storageKey", ASCENDING),
            ],
            unique=True,
        )
        self.competitor_prices.create_index(
            [
                ("competitorId", ASCENDING),
                ("brand", ASCENDING),
                ("model", ASCENDING),
                ("storage", ASCENDING),
            ],
            unique=True,
        )
        self.competitor_prices.create_index(
            [("brand", ASCENDING), ("model", ASCENDING), ("storage", ASCENDING)]
        )
        self.competitor_prices.create_index([("status", ASCENDING), ("checkedAt", DESCENDING)])
        self.competitor_prices.create_index([("checkedAt", DESCENDING)])

        self.price_history.create_index(
            [
                ("competitor", ASCENDING),
                ("brand", ASCENDING),
                ("model", ASCENDING),
                ("storageKey", ASCENDING),
                ("checkedAt", DESCENDING),
            ]
        )
        self.price_history.create_index(
            [
                ("competitorId", ASCENDING),
                ("brand", ASCENDING),
                ("model", ASCENDING),
                ("storage", ASCENDING),
                ("checkedAt", DESCENDING),
            ]
        )
        self.price_history.create_index([("crawlJobId", ASCENDING)])
        self.price_history.create_index([("checkedAt", DESCENDING)])

        self.crawl_jobs.create_index([("status", ASCENDING), ("createdAt", DESCENDING)])
        self.crawl_jobs.create_index([("competitor", ASCENDING), ("startedAt", DESCENDING)])
        self.crawl_jobs.create_index(
            [("scheduleSlotKey", ASCENDING)], unique=True, sparse=True
        )

        self.crawl_logs.create_index([("crawlJobId", ASCENDING), ("createdAt", DESCENDING)])
        self.crawl_logs.create_index(
            [("competitor", ASCENDING), ("level", ASCENDING), ("createdAt", DESCENDING)]
        )
        # Old log lines go by themselves; prices, price history and the list of runs stay.
        self.crawl_logs.create_index([("createdAt", ASCENDING)], expireAfterSeconds=LOG_DAYS * 86400)
        self.logger.info("MongoDB price & crawl indexes verified")

    def ensure_competitor(
        self,
        name: str = "Cashify",
        homepage: str = "https://www.cashify.in/",
        crawler_type: str = "playwright_ui",
    ) -> ObjectId:
        clean_name = name.strip()
        existing = self.competitors.find_one({"name": clean_name})
        if existing:
            return existing["_id"]

        try:
            res = self.competitors.insert_one(
                {
                    "name": clean_name,
                    "homepage": homepage.strip(),
                    "active": True,
                    "crawlerType": crawler_type,
                    "createdAt": datetime.now(timezone.utc),
                }
            )
            return res.inserted_id
        except DuplicateKeyError:
            doc = self.competitors.find_one({"name": clean_name})
            assert doc is not None
            return doc["_id"]

    def _logical_filter(
        self, competitor: str, brand: str, model: str, storage: str
    ) -> dict[str, Any]:
        return {
            "competitor": competitor.strip(),
            "brand": brand.strip(),
            "model": model.strip(),
            "storageKey": _normalize_storage_key(storage),
        }

    def get_previous_price(
        self,
        competitor: str,
        brand: str,
        model: str,
        storage: str,
    ) -> Optional[int]:
        """Returns the current stored uptoPrice in competitor_prices for this device, if any."""
        doc = self.competitor_prices.find_one(
            self._logical_filter(competitor, brand, model, storage),
            {"uptoPrice": 1},
        )
        if not doc:
            return None
        price = doc.get("uptoPrice")
        return int(price) if isinstance(price, (int, float)) else None

    def get_last_successful_price(
        self,
        competitor: str,
        brand: str,
        model: str,
        storage: str,
    ) -> Optional[int]:
        """
        Returns the last valid successful Up To price for this device.
        Checks `competitor_prices` first and falls back to `price_history`.
        """
        doc = self.competitor_prices.find_one(
            self._logical_filter(competitor, brand, model, storage),
            {"uptoPrice": 1},
        )
        if doc and isinstance(doc.get("uptoPrice"), (int, float)):
            return int(doc["uptoPrice"])

        hist = self.price_history.find_one(
            {
                **self._logical_filter(competitor, brand, model, storage),
                "uptoPrice": {"$ne": None},
            },
            sort=[("checkedAt", DESCENDING)],
        )
        if hist and isinstance(hist.get("uptoPrice"), (int, float)):
            return int(hist["uptoPrice"])

        return None

    def save_price_history(
        self,
        competitor: str,
        brand: str,
        model: str,
        storage: str,
        upto_price: int,
        previous_price: Optional[int],
        checked_at: datetime | str | None = None,
        crawl_job_id: ObjectId | str | None = None,
        source_url: Optional[str] = None,
        competitor_id: Optional[ObjectId] = None,
    ) -> ObjectId:
        """Appends a price change record to `price_history`."""
        comp_id = competitor_id or self.ensure_competitor(competitor)
        job_oid = ObjectId(crawl_job_id) if isinstance(crawl_job_id, str) else crawl_job_id
        ts = _parse_utc_timestamp(checked_at)

        doc = {
            "competitorId": comp_id,
            "competitor": competitor.strip(),
            "brand": brand.strip(),
            "model": model.strip(),
            "storage": storage.strip(),
            "storageKey": _normalize_storage_key(storage),
            "uptoPrice": int(upto_price),
            "previousPrice": int(previous_price) if previous_price is not None else None,
            "sourceUrl": source_url,
            "checkedAt": ts,
            "crawlJobId": job_oid,
        }
        result = self.price_history.insert_one(doc)
        self.logger.info(
            "Saved price history change",
            competitor=competitor,
            brand=brand,
            model=model,
            storage=storage,
            previous_price=previous_price,
            new_price=upto_price,
        )
        return result.inserted_id

    def save_latest_price(
        self,
        competitor: str,
        brand: str,
        model: str,
        storage: str,
        status: str,
        upto_price: Optional[int] = None,
        source_url: Optional[str] = None,
        checked_at: datetime | str | None = None,
        crawl_job_id: ObjectId | str | None = None,
        error_message: Optional[str] = None,
    ) -> dict[str, Any]:
        """
        Safely saves or updates `competitor_prices` using unique key
        (competitor + brand + model + storage):
          - On SUCCESS: updates price, timestamp, URL; writes `price_history` if price changed.
          - On FAILED / UNAVAILABLE / EXTRA_QUESTION_STOPPED: preserves last successful price
            and never overwrites `uptoPrice` or `price_history` with null.
        """
        if status not in self.VALID_PRICE_STATUSES:
            raise ValueError(f"Unsupported price status: {status!r}")

        comp_id = self.ensure_competitor(competitor)
        job_oid = ObjectId(crawl_job_id) if isinstance(crawl_job_id, str) else crawl_job_id
        ts = _parse_utc_timestamp(checked_at)
        key_filter = self._logical_filter(competitor, brand, model, storage)

        existing = self.competitor_prices.find_one(key_filter)
        previous_price = self.get_previous_price(competitor, brand, model, storage)
        history_recorded = False

        if status == "SUCCESS":
            if upto_price is None or upto_price < 0:
                raise ValueError("upto_price must be a non-negative integer when status is SUCCESS")

            price_int = int(upto_price)
            if previous_price is None or previous_price != price_int:
                self.save_price_history(
                    competitor=competitor,
                    brand=brand,
                    model=model,
                    storage=storage,
                    upto_price=price_int,
                    previous_price=previous_price,
                    checked_at=ts,
                    crawl_job_id=job_oid,
                    source_url=source_url,
                    competitor_id=comp_id,
                )
                history_recorded = True

            update_fields = {
                "competitorId": comp_id,
                "competitor": competitor.strip(),
                "brand": brand.strip(),
                "model": model.strip(),
                "storage": storage.strip(),
                "storageKey": _normalize_storage_key(storage),
                "uptoPrice": price_int,
                "currency": "INR",
                "status": "SUCCESS",
                "sourceUrl": source_url,
                "checkedAt": ts,
                "lastSuccessfulAt": ts,
                "crawlJobId": job_oid,
                "lastError": None,
            }
        else:
            # Failed, unavailable, or EXTRA_QUESTION_STOPPED:
            # Strictly preserve the last successful price & sourceUrl if available.
            last_valid = self.get_last_successful_price(competitor, brand, model, storage)
            preserved_url = source_url or (existing.get("sourceUrl") if existing else None)
            preserved_last_ok = existing.get("lastSuccessfulAt") if existing else None

            update_fields = {
                "competitorId": comp_id,
                "competitor": competitor.strip(),
                "brand": brand.strip(),
                "model": model.strip(),
                "storage": storage.strip(),
                "storageKey": _normalize_storage_key(storage),
                "uptoPrice": last_valid,
                "currency": "INR",
                "status": status,
                "sourceUrl": preserved_url,
                "checkedAt": ts,
                "lastSuccessfulAt": preserved_last_ok,
                "crawlJobId": job_oid,
                "lastError": error_message,
            }

        try:
            self.competitor_prices.update_one(
                key_filter,
                {"$set": update_fields},
                upsert=True,
            )
        except DuplicateKeyError:
            # Safe idempotent retry if concurrent insert raced on first write
            self.competitor_prices.update_one(
                key_filter,
                {"$set": update_fields},
                upsert=False,
            )

        saved_doc = self.competitor_prices.find_one(key_filter)
        return {
            "record": saved_doc,
            "historyRecorded": history_recorded,
            "previousPrice": previous_price,
        }

    def save_crawl_log(
        self,
        crawl_job_id: ObjectId | str | None,
        competitor: str,
        level: str,
        message: str,
        brand: Optional[str] = None,
        model: Optional[str] = None,
        storage: Optional[str] = None,
        scan_status: Optional[str] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> ObjectId:
        job_oid = ObjectId(crawl_job_id) if isinstance(crawl_job_id, str) else crawl_job_id
        doc = {
            "crawlJobId": job_oid,
            "competitor": competitor.strip(),
            "level": level.upper(),
            "message": message,
            "brand": brand.strip() if brand else None,
            "model": model.strip() if model else None,
            "storage": storage.strip() if storage else None,
            "scanStatus": scan_status,
            "metadata": metadata or {},
            "createdAt": datetime.now(timezone.utc),
        }
        res = self.crawl_logs.insert_one(doc)
        return res.inserted_id

    def save_crawl_status(
        self,
        competitor: str,
        status: str,
        crawl_job_id: ObjectId | str | None = None,
        started_at: datetime | str | None = None,
        completed_at: datetime | str | None = None,
        total_phones: int = 0,
        successful: int = 0,
        failed: int = 0,
        unavailable: int = 0,
        extra_question_stopped: int = 0,
        trigger_type: str = "MANUAL",
        triggered_by: str = "crawler",
        error_message: Optional[str] = None,
    ) -> ObjectId:
        if status not in self.VALID_JOB_STATUSES:
            raise ValueError(f"Unsupported crawl job status: {status!r}")

        comp_id = self.ensure_competitor(competitor)
        now = datetime.now(timezone.utc)

        payload: dict[str, Any] = {
            "competitor": competitor.strip(),
            "competitorId": comp_id,
            "status": status,
            "totalPhones": int(total_phones),
            "successful": int(successful),
            "failed": int(failed),
            "unavailable": int(unavailable),
            "extraQuestionStopped": int(extra_question_stopped),
            "triggerType": trigger_type,
            "triggeredBy": triggered_by,
            "errorMessage": error_message,
        }
        if started_at is not None:
            payload["startedAt"] = _parse_utc_timestamp(started_at)
        if completed_at is not None:
            payload["completedAt"] = _parse_utc_timestamp(completed_at)

        if crawl_job_id is not None:
            job_oid = ObjectId(crawl_job_id) if isinstance(crawl_job_id, str) else crawl_job_id
            self.crawl_jobs.update_one({"_id": job_oid}, {"$set": payload})
            return job_oid

        payload.setdefault("startedAt", now)
        payload["createdAt"] = now
        res = self.crawl_jobs.insert_one(payload)
        return res.inserted_id

    def close(self) -> None:
        self.client.close()
