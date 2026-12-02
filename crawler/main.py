from __future__ import annotations

import argparse
import json
import sys
from typing import Optional

from browser.browser_manager import BrowserSession
from browser.page_helpers import capture_screenshot, detect_access_block, open_homepage
from competitors.cashify_adapter import CashifyAdapter
from config import load_config
from database.catalogue_repo import create_catalogue_repository
from database.mongo_price_repo import MongoPriceRepository
from discovery.catalogue_discoverer import CatalogueDiscoverer
from extraction.price_extractor import CashifyPriceExtractor
from logger import get_logger
from validation.normalization import normalize_model_name


def run_homepage_smoke_test() -> int:
    config = load_config()
    logger = get_logger("cashify.crawler", log_dir=config.log_dir, level=config.log_level)

    logger.info(
        "Starting Cashify homepage smoke test",
        competitor=config.competitor_name,
        target_url=config.competitor_url,
        headless=config.headless,
    )

    try:
        with BrowserSession(
            config=config,
            logger=logger,
            session_name="cashify_homepage_test",
        ) as page:
            open_homepage(page=page, url=config.competitor_url, config=config, logger=logger)

            block_reason = detect_access_block(page)
            if block_reason:
                logger.warning(
                    "Access control or anti-bot challenge detected; stopping without bypass",
                    reason=block_reason,
                    url=page.url,
                )
                capture_screenshot(
                    page=page,
                    label="cashify_access_blocked",
                    screenshot_dir=config.screenshot_dir,
                    logger=logger,
                )
                return 2

            screenshot_path = capture_screenshot(
                page=page,
                label="cashify_homepage",
                screenshot_dir=config.screenshot_dir,
                logger=logger,
            )

            logger.info(
                "Homepage smoke test completed successfully",
                final_url=page.url,
                title=page.title(),
                screenshot_path=str(screenshot_path),
            )
            return 0
    except Exception as err:
        logger.error("Homepage smoke test failed", exc_info=True, error=str(err))
        return 1


def run_navigation_test(brand: str, model: str, storage: str) -> int:
    config = load_config()
    logger = get_logger("cashify.crawler", log_dir=config.log_dir, level=config.log_level)

    logger.info(
        "Starting Cashify UI navigation test",
        brand=brand,
        model=model,
        storage=storage,
        headless=config.headless,
    )

    try:
        with BrowserSession(
            config=config,
            logger=logger,
            session_name=f"cashify_nav_{brand}_{model}_{storage}",
        ) as page:
            adapter = CashifyAdapter(
                page=page,
                config=config,
                logger=logger,
                capture_step_screenshots=True,
            )

            adapter.open_homepage()
            adapter.open_sell_phone()

            brands = adapter.discover_brands()
            selected_brand = adapter.select_brand(brand)

            models = adapter.discover_models()
            selected_model = adapter.select_model(model)

            storage_options = adapter.discover_storage()
            selected_storage = adapter.select_storage(storage)

            logger.info(
                "Cashify UI navigation test completed successfully",
                discovered_brands=len(brands),
                selected_brand=selected_brand.name,
                discovered_models=len(models),
                selected_model=selected_model.name,
                discovered_storage=[s.label for s in storage_options],
                selected_storage=selected_storage.label,
                final_url=page.url,
                screenshots={k: str(v) for k, v in adapter.screenshots.items()},
            )
            return 0
    except Exception as err:
        logger.error("Cashify UI navigation test failed", exc_info=True, error=str(err))
        return 1


def run_price_extraction_test(
    brand: str, model: str, storage: str, save_db: bool = False
) -> int:
    config = load_config()
    logger = get_logger("cashify.crawler", log_dir=config.log_dir, level=config.log_level)

    logger.info(
        "Starting Cashify Up To price extraction test",
        brand=brand,
        model=model,
        storage=storage,
        save_db=save_db,
        headless=config.headless,
    )

    price_repo: Optional[MongoPriceRepository] = None
    job_id = None
    if save_db:
        price_repo = MongoPriceRepository(
            uri=config.mongodb_uri,
            db_name=config.mongodb_db_name,
            logger=logger,
        )
        job_id = price_repo.save_crawl_status(
            competitor=config.competitor_name,
            status="RUNNING",
            total_phones=1,
            trigger_type="MANUAL",
            triggered_by="cli_extract",
        )

    try:
        with BrowserSession(
            config=config,
            logger=logger,
            session_name=f"cashify_extract_{brand}_{model}_{storage}",
        ) as page:
            adapter = CashifyAdapter(
                page=page,
                config=config,
                logger=logger,
                capture_step_screenshots=True,
            )

            adapter.open_homepage()
            adapter.open_sell_phone()
            selected_brand = adapter.select_brand(brand)
            selected_model = adapter.select_model(model)
            selected_storage = adapter.select_storage(storage)

            extractor = CashifyPriceExtractor(config=config, logger=logger)
            clean_model = normalize_model_name(selected_brand.name, selected_model.name)
            result = extractor.extract(
                page=page,
                brand=selected_brand.name,
                model=clean_model,
                storage=selected_storage.label.replace(" ", "")
                if selected_storage.label.upper().endswith(("GB", "TB"))
                and "/" not in selected_storage.label
                else selected_storage.label,
                competitor=config.competitor_name,
            )

            if price_repo is not None and job_id is not None:
                status = result["status"]
                mapped_status = "UNAVAILABLE" if status == "SKIPPED_BLOCKED" else status
                save_res = price_repo.save_latest_price(
                    competitor=result["competitor"],
                    brand=result["brand"],
                    model=result["model"],
                    storage=result["storage"],
                    status=mapped_status,
                    upto_price=result.get("uptoPrice"),
                    source_url=result.get("sourceUrl"),
                    checked_at=result.get("checkedAt"),
                    crawl_job_id=job_id,
                    error_message=result.get("reason"),
                )
                price_repo.save_crawl_log(
                    crawl_job_id=job_id,
                    competitor=result["competitor"],
                    level="INFO" if mapped_status == "SUCCESS" else "WARN",
                    message=result.get("reason") or f"Extracted Up To price {result.get('uptoPrice')} INR",
                    brand=result["brand"],
                    model=result["model"],
                    storage=result["storage"],
                    scan_status=mapped_status,
                )
                price_repo.save_crawl_status(
                    crawl_job_id=job_id,
                    competitor=result["competitor"],
                    status="COMPLETED",
                    completed_at=result.get("checkedAt"),
                    total_phones=1,
                    successful=1 if mapped_status == "SUCCESS" else 0,
                    failed=1 if mapped_status == "FAILED" else 0,
                    unavailable=1 if mapped_status == "UNAVAILABLE" else 0,
                    extra_question_stopped=1 if mapped_status == "EXTRA_QUESTION_STOPPED" else 0,
                )
                result["historyRecorded"] = save_res["historyRecorded"]
                result["crawlJobId"] = str(job_id)

            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0 if result["status"] in {"SUCCESS", "EXTRA_QUESTION_STOPPED"} else 1
    except Exception as err:
        logger.error("Cashify Up To price extraction test failed", exc_info=True, error=str(err))
        if price_repo is not None and job_id is not None:
            price_repo.save_crawl_status(
                crawl_job_id=job_id,
                competitor=config.competitor_name,
                status="FAILED",
                total_phones=1,
                failed=1,
                error_message=str(err),
            )
        return 1
    finally:
        if price_repo is not None:
            price_repo.close()


def run_verify_db() -> int:
    config = load_config()
    logger = get_logger("cashify.crawler", log_dir=config.log_dir, level=config.log_level)
    repo = MongoPriceRepository(
        uri=config.mongodb_uri,
        db_name=config.mongodb_db_name,
        logger=logger,
    )
    try:
        comp_id = repo.ensure_competitor(
            name=config.competitor_name,
            homepage=config.competitor_url,
        )
        print(
            json.dumps(
                {
                    "status": "connected",
                    "database": config.mongodb_db_name,
                    "competitorId": str(comp_id),
                },
                indent=2,
            )
        )
        return 0
    finally:
        repo.close()


def run_catalogue_discovery(
    brand: Optional[str],
    all_brands: bool,
    resume: bool,
    max_models: Optional[int],
) -> int:
    if not all_brands and not brand:
        print(
            "Error: specify either --brand <BrandName> (recommended first test) or --all-brands.",
            file=sys.stderr,
        )
        return 2

    target_brand = None if all_brands else brand
    config = load_config()
    logger = get_logger("cashify.crawler", log_dir=config.log_dir, level=config.log_level)
    repo = create_catalogue_repository(config=config, logger=logger)

    try:
        with BrowserSession(
            config=config,
            logger=logger,
            session_name=f"cashify_discovery_{target_brand or 'all'}",
        ) as page:
            adapter = CashifyAdapter(
                page=page,
                config=config,
                logger=logger,
                capture_step_screenshots=False,
            )
            discoverer = CatalogueDiscoverer(
                adapter=adapter,
                repo=repo,
                config=config,
                logger=logger,
            )
            summary = discoverer.run(
                target_brand=target_brand,
                resume=resume,
                max_models_per_brand=max_models,
            )
            print(json.dumps(summary, indent=2))
            return 0
    except Exception as err:
        logger.error("Catalogue discovery failed", exc_info=True, error=str(err))
        return 1
    finally:
        repo.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sellit Cashify Playwright Crawler Runner")
    parser.add_argument(
        "--mode",
        choices=["homepage", "navigate", "discover", "extract", "verify-db"],
        default="extract",
        help="Execution mode: homepage, navigate, discover, extract, or verify-db",
    )
    parser.add_argument("--brand", default="Apple", help="Brand name to target")
    parser.add_argument(
        "--all-brands",
        action="store_true",
        help="Discover all brands (only use after testing single brand)",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume latest incomplete discovery run from database checkpoint",
    )
    parser.add_argument(
        "--max-models",
        type=int,
        default=None,
        help="Optional cap on models per brand for fast testing",
    )
    parser.add_argument("--model", default="iPhone 16", help="Model name (for navigate/extract)")
    parser.add_argument("--storage", default="256GB", help="Storage variant (for navigate/extract)")
    parser.add_argument(
        "--save-db",
        action="store_true",
        help="Persist extracted result to MongoDB Atlas (requires MONGODB_URI)",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    if args.mode == "homepage":
        sys.exit(run_homepage_smoke_test())
    if args.mode == "navigate":
        sys.exit(run_navigation_test(brand=args.brand, model=args.model, storage=args.storage))
    if args.mode == "discover":
        sys.exit(
            run_catalogue_discovery(
                brand=args.brand,
                all_brands=args.all_brands,
                resume=args.resume,
                max_models=args.max_models,
            )
        )
    if args.mode == "verify-db":
        sys.exit(run_verify_db())
    sys.exit(
        run_price_extraction_test(
            brand=args.brand,
            model=args.model,
            storage=args.storage,
            save_db=args.save_db,
        )
    )
