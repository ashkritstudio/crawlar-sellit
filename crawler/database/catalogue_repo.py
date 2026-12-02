from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Protocol

from pymongo import ASCENDING, DESCENDING, MongoClient

from config import CrawlerConfig
from logger import StructuredLogger


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class CatalogueVariantInput:
    variant_key: str
    competitor: str
    brand: str
    model: str
    raw_model_name: str
    ram: Optional[str]
    storage: str
    ram_gb: Optional[float]
    storage_gb: Optional[float]
    raw_variant_label: str
    brand_href: str
    model_href: str
    variant_href: str


@dataclass
class DiscoveryRunState:
    run_id: str
    competitor: str
    scope: str
    status: str  # IN_PROGRESS, COMPLETED, COMPLETED_WITH_ERRORS, FAILED
    started_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime] = None
    last_successful_discovery_at: Optional[datetime] = None
    total_brands_discovered: int = 0
    total_models_discovered: int = 0
    total_storage_combinations_discovered: int = 0
    failed_discovery_count: int = 0
    completed_brands: list[str] = field(default_factory=list)
    completed_models: list[str] = field(default_factory=list)
    errors: list[dict[str, Any]] = field(default_factory=list)


class CatalogueRepository(Protocol):
    def save_brand(self, competitor: str, brand: str, href: str) -> None: ...

    def save_model(
        self, competitor: str, brand: str, model: str, raw_model_name: str, href: str
    ) -> None: ...

    def save_variant(self, item: CatalogueVariantInput) -> None: ...

    def create_or_resume_run(
        self, competitor: str, scope: str, resume: bool
    ) -> DiscoveryRunState: ...

    def save_run_checkpoint(self, state: DiscoveryRunState) -> None: ...

    def get_summary(self, competitor: str) -> dict[str, Any]: ...

    def close(self) -> None: ...


class MongoCatalogueRepository:
    """MongoDB Atlas repository for catalogue, brand/model records, and resumable checkpoints."""

    def __init__(self, uri: str, db_name: str, logger: StructuredLogger) -> None:
        self.logger = logger
        self.client = MongoClient(uri, serverSelectionTimeoutMS=10000)
        self.db = self.client[db_name]
        self.catalogue = self.db["catalogue"]
        self.brands = self.db["catalogue_brands"]
        self.models = self.db["catalogue_models"]
        self.runs = self.db["discovery_runs"]
        self._ensure_indexes()

    def _ensure_indexes(self) -> None:
        self.brands.create_index([("competitor", ASCENDING), ("brandKey", ASCENDING)], unique=True)
        self.models.create_index(
            [("competitor", ASCENDING), ("brandKey", ASCENDING), ("modelKey", ASCENDING)],
            unique=True,
        )
        self.catalogue.create_index([("variantKey", ASCENDING)], unique=True)
        self.catalogue.create_index(
            [("competitor", ASCENDING), ("brand", ASCENDING), ("model", ASCENDING)]
        )
        self.runs.create_index([("runId", ASCENDING)], unique=True)
        self.runs.create_index([("competitor", ASCENDING), ("startedAt", DESCENDING)])
        self.logger.info("MongoDB catalogue indexes ensured")

    def save_brand(self, competitor: str, brand: str, href: str) -> None:
        now = utc_now()
        self.brands.update_one(
            {"competitor": competitor, "brandKey": brand.strip().lower()},
            {
                "$set": {
                    "competitor": competitor,
                    "brand": brand.strip(),
                    "brandKey": brand.strip().lower(),
                    "href": href,
                    "lastSeenAt": now,
                },
                "$setOnInsert": {"discoveredAt": now},
            },
            upsert=True,
        )

    def save_model(
        self, competitor: str, brand: str, model: str, raw_model_name: str, href: str
    ) -> None:
        now = utc_now()
        self.models.update_one(
            {
                "competitor": competitor,
                "brandKey": brand.strip().lower(),
                "modelKey": model.strip().lower(),
            },
            {
                "$set": {
                    "competitor": competitor,
                    "brand": brand.strip(),
                    "brandKey": brand.strip().lower(),
                    "model": model.strip(),
                    "modelKey": model.strip().lower(),
                    "rawModelName": raw_model_name.strip(),
                    "href": href,
                    "lastSeenAt": now,
                },
                "$setOnInsert": {"discoveredAt": now},
            },
            upsert=True,
        )

    def save_variant(self, item: CatalogueVariantInput) -> None:
        now = utc_now()
        self.catalogue.update_one(
            {"variantKey": item.variant_key},
            {
                "$set": {
                    "variantKey": item.variant_key,
                    "competitor": item.competitor,
                    "brand": item.brand,
                    "model": item.model,
                    "rawModelName": item.raw_model_name,
                    "ram": item.ram,
                    "storage": item.storage,
                    "ramGb": item.ram_gb,
                    "storageGb": item.storage_gb,
                    "rawVariantLabel": item.raw_variant_label,
                    "brandHref": item.brand_href,
                    "modelHref": item.model_href,
                    "variantHref": item.variant_href,
                    "active": True,
                    "lastDiscoveredAt": now,
                },
                "$setOnInsert": {"createdAt": now},
            },
            upsert=True,
        )

    def create_or_resume_run(
        self, competitor: str, scope: str, resume: bool
    ) -> DiscoveryRunState:
        if resume:
            existing = self.runs.find_one(
                {
                    "competitor": competitor,
                    "scope": scope,
                    "status": {"$in": ["IN_PROGRESS", "FAILED", "COMPLETED_WITH_ERRORS"]},
                },
                sort=[("startedAt", DESCENDING)],
            )
            if existing:
                state = DiscoveryRunState(
                    run_id=existing["runId"],
                    competitor=existing["competitor"],
                    scope=existing["scope"],
                    status="IN_PROGRESS",
                    started_at=existing["startedAt"],
                    updated_at=utc_now(),
                    last_successful_discovery_at=existing.get("lastSuccessfulDiscoveryAt"),
                    total_brands_discovered=existing.get("totalBrandsDiscovered", 0),
                    total_models_discovered=existing.get("totalModelsDiscovered", 0),
                    total_storage_combinations_discovered=existing.get(
                        "totalStorageCombinationsDiscovered", 0
                    ),
                    failed_discovery_count=existing.get("failedDiscoveryCount", 0),
                    completed_brands=list(existing.get("completedBrands", [])),
                    completed_models=list(existing.get("completedModels", [])),
                    errors=list(existing.get("errors", [])),
                )
                self.save_run_checkpoint(state)
                return state

        now = utc_now()
        state = DiscoveryRunState(
            run_id=str(uuid.uuid4()),
            competitor=competitor,
            scope=scope,
            status="IN_PROGRESS",
            started_at=now,
            updated_at=now,
        )
        self.save_run_checkpoint(state)
        return state

    def save_run_checkpoint(self, state: DiscoveryRunState) -> None:
        state.updated_at = utc_now()
        self.runs.update_one(
            {"runId": state.run_id},
            {
                "$set": {
                    "runId": state.run_id,
                    "competitor": state.competitor,
                    "scope": state.scope,
                    "status": state.status,
                    "startedAt": state.started_at,
                    "updatedAt": state.updated_at,
                    "completedAt": state.completed_at,
                    "lastSuccessfulDiscoveryAt": state.last_successful_discovery_at,
                    "totalBrandsDiscovered": state.total_brands_discovered,
                    "totalModelsDiscovered": state.total_models_discovered,
                    "totalStorageCombinationsDiscovered": state.total_storage_combinations_discovered,
                    "failedDiscoveryCount": state.failed_discovery_count,
                    "completedBrands": state.completed_brands,
                    "completedModels": state.completed_models,
                    "errors": state.errors[-100:],
                }
            },
            upsert=True,
        )

    def get_summary(self, competitor: str) -> dict[str, Any]:
        latest_run = self.runs.find_one(
            {"competitor": competitor}, sort=[("startedAt", DESCENDING)]
        )
        return {
            "competitor": competitor,
            "total_brands_discovered": self.brands.count_documents({"competitor": competitor}),
            "total_models_discovered": self.models.count_documents({"competitor": competitor}),
            "total_storage_combinations_discovered": self.catalogue.count_documents(
                {"competitor": competitor}
            ),
            "failed_discovery_count": latest_run.get("failedDiscoveryCount", 0)
            if latest_run
            else 0,
            "last_successful_discovery_timestamp": (
                latest_run.get("lastSuccessfulDiscoveryAt").isoformat()
                if latest_run and latest_run.get("lastSuccessfulDiscoveryAt")
                else None
            ),
        }

    def close(self) -> None:
        self.client.close()


class SqliteCatalogueRepository:
    """Zero-config local SQLite repository used when MONGODB_URI is not configured."""

    def __init__(self, db_path: Path, logger: StructuredLogger) -> None:
        self.logger = logger
        self.db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(db_path))
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        cur = self.conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS catalogue_brands (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                competitor TEXT NOT NULL,
                brand TEXT NOT NULL,
                brand_key TEXT NOT NULL,
                href TEXT NOT NULL,
                discovered_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                UNIQUE (competitor, brand_key)
            );

            CREATE TABLE IF NOT EXISTS catalogue_models (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                competitor TEXT NOT NULL,
                brand TEXT NOT NULL,
                brand_key TEXT NOT NULL,
                model TEXT NOT NULL,
                model_key TEXT NOT NULL,
                raw_model_name TEXT NOT NULL,
                href TEXT NOT NULL,
                discovered_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                UNIQUE (competitor, brand_key, model_key)
            );

            CREATE TABLE IF NOT EXISTS catalogue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                variant_key TEXT NOT NULL UNIQUE,
                competitor TEXT NOT NULL,
                brand TEXT NOT NULL,
                model TEXT NOT NULL,
                raw_model_name TEXT NOT NULL,
                ram TEXT,
                storage TEXT NOT NULL,
                ram_gb REAL,
                storage_gb REAL,
                raw_variant_label TEXT NOT NULL,
                brand_href TEXT NOT NULL,
                model_href TEXT NOT NULL,
                variant_href TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                last_discovered_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS discovery_runs (
                run_id TEXT PRIMARY KEY,
                competitor TEXT NOT NULL,
                scope TEXT NOT NULL,
                status TEXT NOT NULL,
                started_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT,
                last_successful_discovery_at TEXT,
                total_brands_discovered INTEGER NOT NULL DEFAULT 0,
                total_models_discovered INTEGER NOT NULL DEFAULT 0,
                total_storage_combinations_discovered INTEGER NOT NULL DEFAULT 0,
                failed_discovery_count INTEGER NOT NULL DEFAULT 0,
                completed_brands_json TEXT NOT NULL DEFAULT '[]',
                completed_models_json TEXT NOT NULL DEFAULT '[]',
                errors_json TEXT NOT NULL DEFAULT '[]'
            );
            """
        )
        self.conn.commit()
        self.logger.info("SQLite catalogue schema verified", db_path=str(self.db_path))

    def save_brand(self, competitor: str, brand: str, href: str) -> None:
        now = utc_now().isoformat()
        self.conn.execute(
            """
            INSERT INTO catalogue_brands (competitor, brand, brand_key, href, discovered_at, last_seen_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(competitor, brand_key) DO UPDATE SET
                brand = excluded.brand,
                href = excluded.href,
                last_seen_at = excluded.last_seen_at
            """,
            (competitor, brand.strip(), brand.strip().lower(), href, now, now),
        )
        self.conn.commit()

    def save_model(
        self, competitor: str, brand: str, model: str, raw_model_name: str, href: str
    ) -> None:
        now = utc_now().isoformat()
        self.conn.execute(
            """
            INSERT INTO catalogue_models (
                competitor, brand, brand_key, model, model_key, raw_model_name, href, discovered_at, last_seen_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(competitor, brand_key, model_key) DO UPDATE SET
                brand = excluded.brand,
                model = excluded.model,
                raw_model_name = excluded.raw_model_name,
                href = excluded.href,
                last_seen_at = excluded.last_seen_at
            """,
            (
                competitor,
                brand.strip(),
                brand.strip().lower(),
                model.strip(),
                model.strip().lower(),
                raw_model_name.strip(),
                href,
                now,
                now,
            ),
        )
        self.conn.commit()

    def save_variant(self, item: CatalogueVariantInput) -> None:
        now = utc_now().isoformat()
        self.conn.execute(
            """
            INSERT INTO catalogue (
                variant_key, competitor, brand, model, raw_model_name,
                ram, storage, ram_gb, storage_gb, raw_variant_label,
                brand_href, model_href, variant_href, active, created_at, last_discovered_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
            ON CONFLICT(variant_key) DO UPDATE SET
                brand = excluded.brand,
                model = excluded.model,
                raw_model_name = excluded.raw_model_name,
                ram = excluded.ram,
                storage = excluded.storage,
                ram_gb = excluded.ram_gb,
                storage_gb = excluded.storage_gb,
                raw_variant_label = excluded.raw_variant_label,
                brand_href = excluded.brand_href,
                model_href = excluded.model_href,
                variant_href = excluded.variant_href,
                active = 1,
                last_discovered_at = excluded.last_discovered_at
            """,
            (
                item.variant_key,
                item.competitor,
                item.brand,
                item.model,
                item.raw_model_name,
                item.ram,
                item.storage,
                item.ram_gb,
                item.storage_gb,
                item.raw_variant_label,
                item.brand_href,
                item.model_href,
                item.variant_href,
                now,
                now,
            ),
        )
        self.conn.commit()

    def create_or_resume_run(
        self, competitor: str, scope: str, resume: bool
    ) -> DiscoveryRunState:
        if resume:
            row = self.conn.execute(
                """
                SELECT * FROM discovery_runs
                WHERE competitor = ? AND scope = ?
                  AND status IN ('IN_PROGRESS', 'FAILED', 'COMPLETED_WITH_ERRORS')
                ORDER BY started_at DESC LIMIT 1
                """,
                (competitor, scope),
            ).fetchone()
            if row:
                state = DiscoveryRunState(
                    run_id=row["run_id"],
                    competitor=row["competitor"],
                    scope=row["scope"],
                    status="IN_PROGRESS",
                    started_at=datetime.fromisoformat(row["started_at"]),
                    updated_at=utc_now(),
                    last_successful_discovery_at=(
                        datetime.fromisoformat(row["last_successful_discovery_at"])
                        if row["last_successful_discovery_at"]
                        else None
                    ),
                    total_brands_discovered=row["total_brands_discovered"],
                    total_models_discovered=row["total_models_discovered"],
                    total_storage_combinations_discovered=row[
                        "total_storage_combinations_discovered"
                    ],
                    failed_discovery_count=row["failed_discovery_count"],
                    completed_brands=json.loads(row["completed_brands_json"]),
                    completed_models=json.loads(row["completed_models_json"]),
                    errors=json.loads(row["errors_json"]),
                )
                self.save_run_checkpoint(state)
                return state

        now = utc_now()
        state = DiscoveryRunState(
            run_id=str(uuid.uuid4()),
            competitor=competitor,
            scope=scope,
            status="IN_PROGRESS",
            started_at=now,
            updated_at=now,
        )
        self.save_run_checkpoint(state)
        return state

    def save_run_checkpoint(self, state: DiscoveryRunState) -> None:
        state.updated_at = utc_now()
        self.conn.execute(
            """
            INSERT INTO discovery_runs (
                run_id, competitor, scope, status, started_at, updated_at, completed_at,
                last_successful_discovery_at, total_brands_discovered, total_models_discovered,
                total_storage_combinations_discovered, failed_discovery_count,
                completed_brands_json, completed_models_json, errors_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(run_id) DO UPDATE SET
                status = excluded.status,
                updated_at = excluded.updated_at,
                completed_at = excluded.completed_at,
                last_successful_discovery_at = excluded.last_successful_discovery_at,
                total_brands_discovered = excluded.total_brands_discovered,
                total_models_discovered = excluded.total_models_discovered,
                total_storage_combinations_discovered = excluded.total_storage_combinations_discovered,
                failed_discovery_count = excluded.failed_discovery_count,
                completed_brands_json = excluded.completed_brands_json,
                completed_models_json = excluded.completed_models_json,
                errors_json = excluded.errors_json
            """,
            (
                state.run_id,
                state.competitor,
                state.scope,
                state.status,
                state.started_at.isoformat(),
                state.updated_at.isoformat(),
                state.completed_at.isoformat() if state.completed_at else None,
                (
                    state.last_successful_discovery_at.isoformat()
                    if state.last_successful_discovery_at
                    else None
                ),
                state.total_brands_discovered,
                state.total_models_discovered,
                state.total_storage_combinations_discovered,
                state.failed_discovery_count,
                json.dumps(state.completed_brands),
                json.dumps(state.completed_models),
                json.dumps(state.errors[-100:]),
            ),
        )
        self.conn.commit()

    def get_summary(self, competitor: str) -> dict[str, Any]:
        brands_count = self.conn.execute(
            "SELECT COUNT(*) FROM catalogue_brands WHERE competitor = ?", (competitor,)
        ).fetchone()[0]
        models_count = self.conn.execute(
            "SELECT COUNT(*) FROM catalogue_models WHERE competitor = ?", (competitor,)
        ).fetchone()[0]
        variants_count = self.conn.execute(
            "SELECT COUNT(*) FROM catalogue WHERE competitor = ?", (competitor,)
        ).fetchone()[0]
        latest = self.conn.execute(
            """
            SELECT failed_discovery_count, last_successful_discovery_at
            FROM discovery_runs WHERE competitor = ?
            ORDER BY started_at DESC LIMIT 1
            """,
            (competitor,),
        ).fetchone()
        return {
            "competitor": competitor,
            "total_brands_discovered": brands_count,
            "total_models_discovered": models_count,
            "total_storage_combinations_discovered": variants_count,
            "failed_discovery_count": latest["failed_discovery_count"] if latest else 0,
            "last_successful_discovery_timestamp": (
                latest["last_successful_discovery_at"] if latest else None
            ),
        }

    def close(self) -> None:
        self.conn.close()


def create_catalogue_repository(
    config: CrawlerConfig, logger: StructuredLogger
) -> CatalogueRepository:
    if config.mongodb_uri:
        logger.info("Connecting catalogue repository to MongoDB Atlas", db_name=config.mongodb_db_name)
        return MongoCatalogueRepository(
            uri=config.mongodb_uri,
            db_name=config.mongodb_db_name,
            logger=logger,
        )

    logger.info(
        "MONGODB_URI not set; using local SQLite catalogue repository",
        db_path=str(config.sqlite_fallback_path),
    )
    return SqliteCatalogueRepository(db_path=config.sqlite_fallback_path, logger=logger)
