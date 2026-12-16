from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(dotenv_path=BASE_DIR / ".env")


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None or value.strip() == "":
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"Invalid boolean configuration value: {value!r}")


def _parse_int(value: str | None, default: int, min_value: int = 0) -> int:
    if value is None or value.strip() == "":
        return default
    parsed = int(value.strip())
    if parsed < min_value:
        raise ValueError(f"Integer configuration value {parsed} must be >= {min_value}")
    return parsed


def _resolve_dir(raw_path: str | None, default_name: str) -> Path:
    target = Path((raw_path or default_name).strip())
    if not target.is_absolute():
        target = BASE_DIR / target
    target.mkdir(parents=True, exist_ok=True)
    return target


def _resolve_file_path(raw_path: str | None, default_name: str) -> Path:
    target = Path((raw_path or default_name).strip())
    if not target.is_absolute():
        target = BASE_DIR / target
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


@dataclass(frozen=True)
class CrawlerConfig:
    competitor_name: str
    competitor_url: str
    mongodb_uri: str | None
    mongodb_db_name: str
    sqlite_fallback_path: Path
    headless: bool
    slow_mo_ms: int
    viewport_width: int
    viewport_height: int
    nav_timeout_ms: int
    action_timeout_ms: int
    action_delay_min_ms: int
    action_delay_max_ms: int
    enable_tracing: bool
    screenshot_on_error: bool
    screenshot_dir: Path
    trace_dir: Path
    log_dir: Path
    log_level: str
    crawl_timezone: str = "Asia/Kolkata"
    crawl_schedule_hours: str = "9,21"
    crawl_schedule_minute: int = 0
    worker_poll_interval_seconds: int = 5
    worker_lease_seconds: int = 120
    worker_heartbeat_interval_seconds: int = 15
    auto_discover_on_empty: bool = True
    # "phoneclub": crawl Phone Club's own live models (collection below), opening each size's
    # Cashify page directly. "cashify": the original discovered `catalogue` + click-through.
    catalogue_source: str = "cashify"
    phoneclub_models_collection: str = "sellmodels"
    # Small servers (e.g. 1 GB): Chromium skips pictures, fonts and video (prices are text) and
    # keeps one page process; the run pauses (and resumes next time) when free memory drops below
    # MIN_FREE_MEMORY_MB (0 = never).
    low_memory: bool = False
    min_free_memory_mb: int = 0
    # Phone Club list: start a fresh browser every N sizes (0 = one browser for the whole run).
    browser_restart_every: int = 0
    # Phone Club list: read each size's price over plain HTTP; the browser only for what that misses.
    cashify_http: bool = False
    # Free memory needed before a browser is opened (0 = no check); short of it the run resumes later.
    min_browser_memory_mb: int = 0


def load_config() -> CrawlerConfig:
    competitor_url = os.getenv("COMPETITOR_URL", "https://www.cashify.in/").strip()
    if not competitor_url.startswith(("http://", "https://")):
        raise ValueError(f"COMPETITOR_URL must start with http:// or https://, got {competitor_url!r}")

    log_level = os.getenv("LOG_LEVEL", "INFO").strip().upper()
    if log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        raise ValueError(f"Invalid LOG_LEVEL: {log_level!r}")

    raw_mongo_uri = os.getenv("MONGODB_URI", "").strip()
    mongodb_uri = raw_mongo_uri if raw_mongo_uri else None

    delay_min = _parse_int(os.getenv("ACTION_DELAY_MIN_MS"), default=800, min_value=0)
    delay_max = _parse_int(os.getenv("ACTION_DELAY_MAX_MS"), default=1500, min_value=delay_min)

    return CrawlerConfig(
        competitor_name=os.getenv("COMPETITOR_NAME", "Cashify").strip(),
        competitor_url=competitor_url,
        mongodb_uri=mongodb_uri,
        mongodb_db_name=os.getenv("MONGODB_DB_NAME", "sellit_price_tracker").strip(),
        sqlite_fallback_path=_resolve_file_path(
            os.getenv("SQLITE_FALLBACK_PATH"), "data/catalogue_cache.db"
        ),
        headless=_parse_bool(os.getenv("HEADLESS"), default=False),
        slow_mo_ms=_parse_int(os.getenv("SLOW_MO_MS"), default=150, min_value=0),
        viewport_width=_parse_int(os.getenv("VIEWPORT_WIDTH"), default=1366, min_value=320),
        viewport_height=_parse_int(os.getenv("VIEWPORT_HEIGHT"), default=900, min_value=320),
        nav_timeout_ms=_parse_int(os.getenv("NAV_TIMEOUT_MS"), default=30000, min_value=1000),
        action_timeout_ms=_parse_int(os.getenv("ACTION_TIMEOUT_MS"), default=15000, min_value=500),
        action_delay_min_ms=delay_min,
        action_delay_max_ms=delay_max,
        enable_tracing=_parse_bool(os.getenv("ENABLE_TRACING"), default=True),
        screenshot_on_error=_parse_bool(os.getenv("SCREENSHOT_ON_ERROR"), default=True),
        screenshot_dir=_resolve_dir(os.getenv("SCREENSHOT_DIR"), "screenshots"),
        trace_dir=_resolve_dir(os.getenv("TRACE_DIR"), "traces"),
        log_dir=_resolve_dir(os.getenv("LOG_DIR"), "logs"),
        log_level=log_level,
        crawl_timezone=os.getenv("CRAWL_TIMEZONE", "Asia/Kolkata").strip(),
        crawl_schedule_hours=os.getenv("CRAWL_SCHEDULE_HOURS", "9,21").strip(),
        crawl_schedule_minute=_parse_int(os.getenv("CRAWL_SCHEDULE_MINUTE"), default=0, min_value=0),
        worker_poll_interval_seconds=_parse_int(
            os.getenv("WORKER_POLL_INTERVAL_SECONDS"), default=5, min_value=1
        ),
        worker_lease_seconds=_parse_int(
            os.getenv("WORKER_LEASE_SECONDS"), default=120, min_value=30
        ),
        worker_heartbeat_interval_seconds=_parse_int(
            os.getenv("WORKER_HEARTBEAT_INTERVAL_SECONDS"), default=15, min_value=5
        ),
        auto_discover_on_empty=_parse_bool(
            os.getenv("AUTO_DISCOVER_ON_EMPTY"), default=True
        ),
        catalogue_source=_catalogue_source(os.getenv("CATALOGUE_SOURCE")),
        low_memory=_parse_bool(os.getenv("LOW_MEMORY"), default=False),
        min_free_memory_mb=_parse_int(os.getenv("MIN_FREE_MEMORY_MB"), default=0, min_value=0),
        browser_restart_every=_parse_int(os.getenv("BROWSER_RESTART_EVERY"), default=0, min_value=0),
        cashify_http=_parse_bool(os.getenv("CASHIFY_HTTP"), default=True),
        min_browser_memory_mb=_parse_int(os.getenv("MIN_BROWSER_MEMORY_MB"), default=0, min_value=0),
        phoneclub_models_collection=(
            os.getenv("PHONECLUB_MODELS_COLLECTION", "sellmodels").strip() or "sellmodels"
        ),
    )


def _catalogue_source(value: str | None) -> str:
    source = (value or "cashify").strip().lower()
    if source not in {"cashify", "phoneclub"}:
        raise ValueError(f"CATALOGUE_SOURCE must be 'cashify' or 'phoneclub', got {value!r}")
    return source
