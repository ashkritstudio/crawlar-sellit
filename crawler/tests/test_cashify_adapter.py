from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock

CRAWLER_ROOT = Path(__file__).resolve().parent.parent
if str(CRAWLER_ROOT) not in sys.path:
    sys.path.insert(0, str(CRAWLER_ROOT))

from competitors.base_adapter import ModelOption, StorageOption  # noqa: E402
from competitors.cashify_adapter import (  # noqa: E402
    CashifyAdapter,
    normalize_storage_token,
    normalize_token,
)
from config import CrawlerConfig  # noqa: E402
from logger import get_logger  # noqa: E402


def _dummy_adapter(tmp_path: Path) -> CashifyAdapter:
    cfg = CrawlerConfig(
        competitor_name="Cashify",
        competitor_url="https://www.cashify.in/",
        mongodb_uri=None,
        mongodb_db_name="sellit_test",
        sqlite_fallback_path=tmp_path / "catalogue.db",
        headless=True,
        slow_mo_ms=0,
        viewport_width=1366,
        viewport_height=900,
        nav_timeout_ms=15000,
        action_timeout_ms=5000,
        action_delay_min_ms=0,
        action_delay_max_ms=0,
        enable_tracing=False,
        screenshot_on_error=False,
        screenshot_dir=tmp_path / "screenshots",
        trace_dir=tmp_path / "traces",
        log_dir=tmp_path / "logs",
        log_level="INFO",
    )
    logger = get_logger("test.cashify_adapter", log_dir=cfg.log_dir, level="INFO")
    adapter = CashifyAdapter(page=MagicMock(), config=cfg, logger=logger)
    adapter.current_brand = "Apple"
    return adapter


def test_normalization_helpers() -> None:
    assert normalize_token("  Apple   iPhone  13 ") == "apple iphone 13"
    assert normalize_storage_token("256 GB") == "256gb"
    assert normalize_storage_token("256GB") == "256gb"


def test_model_matching_prefers_exact_over_mini_or_pro(tmp_path: Path) -> None:
    adapter = _dummy_adapter(tmp_path)
    models = [
        ModelOption(name="Apple iPhone 13 Mini", href="/sell-old-mobile-phone/used-apple-iphone-13-mini"),
        ModelOption(name="Apple iPhone 13", href="/sell-old-mobile-phone/used-apple-iphone-13"),
        ModelOption(name="Apple iPhone 13 Pro", href="/sell-old-mobile-phone/used-apple-iphone-13-pro"),
    ]

    matched = adapter._match_model(models, "iPhone 13")
    assert matched is not None
    assert matched.name == "Apple iPhone 13"

    matched_pro = adapter._match_model(models, "Apple iPhone 13 Pro")
    assert matched_pro is not None
    assert matched_pro.name == "Apple iPhone 13 Pro"


def test_storage_matching_handles_spacing_and_ram_composite(tmp_path: Path) -> None:
    adapter = _dummy_adapter(tmp_path)

    apple_variants = [
        StorageOption(label="128 GB", href="/used-apple-iphone-13-4-gb-128-gb"),
        StorageOption(label="256 GB", href="/used-apple-iphone-13-4-gb-256-gb"),
        StorageOption(label="512 GB", href="/used-apple-iphone-13-4-gb-512-gb"),
    ]
    matched = adapter._match_storage(apple_variants, "256GB")
    assert matched is not None
    assert matched.label == "256 GB"

    samsung_variants = [
        StorageOption(label="4 GB/64 GB", href="/used-a14-4-64"),
        StorageOption(label="8 GB/128 GB", href="/used-a14-8-128"),
    ]
    matched_ram = adapter._match_storage(samsung_variants, "64GB")
    assert matched_ram is not None
    assert matched_ram.label == "4 GB/64 GB"
