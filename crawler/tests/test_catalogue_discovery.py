from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

CRAWLER_ROOT = Path(__file__).resolve().parent.parent
if str(CRAWLER_ROOT) not in sys.path:
    sys.path.insert(0, str(CRAWLER_ROOT))

from competitors.base_adapter import BrandOption, ModelOption, StorageOption  # noqa: E402
from config import CrawlerConfig  # noqa: E402
from database.catalogue_repo import CatalogueVariantInput, SqliteCatalogueRepository  # noqa: E402
from discovery.catalogue_discoverer import CatalogueDiscoverer  # noqa: E402
from logger import get_logger  # noqa: E402
from validation.normalization import (  # noqa: E402
    build_variant_key,
    normalize_model_name,
    parse_ram_and_storage,
)


def _make_config(tmp_path: Path) -> CrawlerConfig:
    return CrawlerConfig(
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


def test_model_and_variant_normalization_prevents_collisions() -> None:
    m1 = normalize_model_name("Apple", "Apple iPhone 13")
    m2 = normalize_model_name("Apple", "Apple iPhone 13 Pro")
    m3 = normalize_model_name("Apple", "Apple iPhone 13 Pro Max")
    m4 = normalize_model_name("Samsung", "Samsung Galaxy A03 Core (2 GB/32 GB)")

    assert m1 == "iPhone 13"
    assert m2 == "iPhone 13 Pro"
    assert m3 == "iPhone 13 Pro Max"
    assert m4 == "Galaxy A03 Core"

    v_128 = parse_ram_and_storage("128 GB")
    v_256 = parse_ram_and_storage("256GB")
    v_ram_storage = parse_ram_and_storage("4 GB/64 GB")

    assert v_128.ram is None and v_128.storage == "128 GB"
    assert v_256.ram is None and v_256.storage == "256 GB"
    assert v_ram_storage.ram == "4 GB" and v_ram_storage.storage == "64 GB"

    keys = {
        build_variant_key("Cashify", "Apple", m1, v_128.ram, v_128.storage),
        build_variant_key("Cashify", "Apple", m1, v_256.ram, v_256.storage),
        build_variant_key("Cashify", "Apple", m2, v_256.ram, v_256.storage),
        build_variant_key("Cashify", "Apple", m3, v_256.ram, v_256.storage),
        build_variant_key("Cashify", "Samsung", m4, v_ram_storage.ram, v_ram_storage.storage),
    }
    assert len(keys) == 5


def test_sqlite_catalogue_repo_deduplicates_variants(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    logger = get_logger("test.repo", log_dir=cfg.log_dir)
    repo = SqliteCatalogueRepository(cfg.sqlite_fallback_path, logger)

    v_key = build_variant_key("Cashify", "Apple", "iPhone 13", None, "256 GB")
    item = CatalogueVariantInput(
        variant_key=v_key,
        competitor="Cashify",
        brand="Apple",
        model="iPhone 13",
        raw_model_name="Apple iPhone 13",
        ram=None,
        storage="256 GB",
        ram_gb=None,
        storage_gb=256.0,
        raw_variant_label="256 GB",
        brand_href="/sell-old-mobile-phone/sell-apple",
        model_href="/sell-old-mobile-phone/used-apple-iphone-13",
        variant_href="/sell-old-mobile-phone/used-apple-iphone-13-4-gb-256-gb",
    )
    repo.save_variant(item)
    repo.save_variant(item)

    summary = repo.get_summary("Cashify")
    assert summary["total_storage_combinations_discovered"] == 1
    repo.close()


def test_resumable_discovery_skips_completed_models_on_retry(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    logger = get_logger("test.resume", log_dir=cfg.log_dir)
    repo = SqliteCatalogueRepository(cfg.sqlite_fallback_path, logger)

    apple = BrandOption(name="Apple", href="/sell-old-mobile-phone/sell-apple")
    m1 = ModelOption(name="Apple iPhone 13", href="/sell-old-mobile-phone/used-apple-iphone-13")
    m2 = ModelOption(
        name="Apple iPhone 13 Pro", href="/sell-old-mobile-phone/used-apple-iphone-13-pro"
    )

    adapter = MagicMock()
    adapter.page.url = "https://www.cashify.in/sell-old-mobile-phone/sell-apple"
    adapter.discover_brands.return_value = [apple]
    adapter.discover_models.return_value = [m1, m2]

    call_state = {"attempt": 0, "clicked_models": []}

    def click_model_side_effect(model: ModelOption) -> ModelOption:
        call_state["clicked_models"].append(model.name)
        if model.name == "Apple iPhone 13 Pro" and call_state["attempt"] == 0:
            call_state["attempt"] += 1
            raise RuntimeError("Access control detected at model: simulated abort")
        return model

    adapter.click_model_option.side_effect = click_model_side_effect
    adapter.discover_storage.side_effect = [
        [StorageOption(label="128 GB", href="/128"), StorageOption(label="256 GB", href="/256")],
        [StorageOption(label="256 GB", href="/pro-256")],
    ]

    discoverer = CatalogueDiscoverer(adapter=adapter, repo=repo, config=cfg, logger=logger)

    # First run aborts on model 2 (m1 already checkpointed)
    with pytest.raises(RuntimeError, match="Access control detected"):
        discoverer.run(target_brand="Apple", resume=False)

    # Resume run must skip 'Apple iPhone 13' and only click 'Apple iPhone 13 Pro'
    call_state["clicked_models"].clear()
    summary = discoverer.run(target_brand="Apple", resume=True)

    assert call_state["clicked_models"] == ["Apple iPhone 13 Pro"]
    assert summary["total_brands_discovered"] == 1
    assert summary["total_models_discovered"] == 2
    assert summary["total_storage_combinations_discovered"] == 3
    assert summary["failed_discovery_count"] == 0
    assert summary["last_successful_discovery_timestamp"] is not None
    repo.close()
