from __future__ import annotations

import random
import threading
import time
from collections import defaultdict
from typing import Any, Callable, Optional

from bson import ObjectId

from browser.browser_manager import BrowserSession
from competitors.cashify_adapter import CashifyAdapter
from competitors.cashify_http import BASE, CashifyPages
from competitors.light_sites import DOWN, SiteBlocked, SiteDown
from config import CrawlerConfig
from database.catalogue_repo import MongoCatalogueRepository
from database.mongo_price_repo import MongoPriceRepository
from competitors.base_adapter import ModelOption
from discovery.catalogue_discoverer import CatalogueDiscoverer
from discovery.phoneclub_catalogue import load_phoneclub_catalogue
from extraction.price_extractor import CashifyPriceExtractor
from logger import StructuredLogger
from scheduling.job_coordinator import MongoJobCoordinator



# Plain HTTP: after this many sizes in a row without a price, the rest go to the browser (the page
# changed), or the run stops (the site is down).
HTTP_MAX_IN_A_ROW = 8


def available_memory_mb() -> Optional[int]:
    """MemAvailable from /proc/meminfo (Linux); None elsewhere."""
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except OSError:
        return None
    return None


class CashifyCrawlRunner:
    """
    Executes a single claimed `crawl_jobs` run across all active Cashify catalogue
    combinations using visible UI navigation (Homepage -> Sell Phone -> Brand ->
    Model -> Storage -> Extract Up To price).

    Supports:
      - Safe resume from `crawl_checkpoints` (skips already completed `variantKey`s)
      - Cooperative pause/cancel & worker shutdown handling between variants
      - Automatic discovery if the `catalogue` collection is empty (`auto_discover_on_empty`)
      - Safe price preservation on FAILED / UNAVAILABLE / EXTRA_QUESTION_STOPPED
    """

    def __init__(
        self,
        config: CrawlerConfig,
        logger: StructuredLogger,
        price_repo: MongoPriceRepository,
        coordinator: MongoJobCoordinator,
        stop_event: Optional[threading.Event] = None,
        catalogue_loader: Optional[Callable[[str, Optional[str]], list[dict[str, Any]]]] = None,
        session_runner: Optional[
            Callable[[dict[str, Any], list[dict[str, Any]], set[str]], str]
        ] = None,
    ) -> None:
        self.config = config
        self.logger = logger
        self.price_repo = price_repo
        self.coordinator = coordinator
        self.stop_event = stop_event or threading.Event()
        self._catalogue_loader = catalogue_loader
        self._session_runner = session_runner
        self._cashify_pages: Optional[CashifyPages] = None  # tests put a pretend site here

    def _human_delay(self) -> None:
        low = self.config.action_delay_min_ms
        high = self.config.action_delay_max_ms
        if high <= 0:
            return
        time.sleep(random.randint(low, high) / 1000.0)

    def _load_active_catalogue(
        self,
        competitor: str,
        brand_filter: Optional[str] = None,
        model_filter: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        if self._catalogue_loader is not None:
            return self._catalogue_loader(competitor, brand_filter)

        if self.config.catalogue_source == "phoneclub":
            items = load_phoneclub_catalogue(
                db=self.price_repo.db,
                sitemap=CashifyAdapter.sitemap(),
                competitor=competitor,
                brand_filter=brand_filter,
                collection=self.config.phoneclub_models_collection,
                model_filter=model_filter,
            )
            self.logger.info(
                "Loaded Phone Club models to crawl",
                sizes=len(items),
                on_cashify=sum(1 for i in items if i.get("pageHref")),
            )
            return items

        catalogue_col = self.price_repo.db["catalogue"]
        query: dict[str, Any] = {"competitor": competitor, "active": True}
        if brand_filter:
            query["brand"] = brand_filter.strip()

        items = list(
            catalogue_col.find(query).sort(
                [("brand", 1), ("model", 1), ("storageGb", 1), ("storage", 1)]
            )
        )
        if items:
            return items

        if not self.config.auto_discover_on_empty:
            return []

        self.logger.info(
            "Active Cashify catalogue is empty; running initial UI discovery",
            competitor=competitor,
            brand_filter=brand_filter,
        )
        cat_repo = MongoCatalogueRepository(
            uri=self.config.mongodb_uri or "",
            db_name=self.config.mongodb_db_name,
            logger=self.logger,
        )
        try:
            with BrowserSession(
                config=self.config,
                logger=self.logger,
                session_name="auto_discover_catalogue",
            ) as page:
                adapter = CashifyAdapter(
                    page=page,
                    config=self.config,
                    logger=self.logger,
                    capture_step_screenshots=False,
                )
                discoverer = CatalogueDiscoverer(
                    adapter=adapter,
                    repo=cat_repo,
                    config=self.config,
                    logger=self.logger,
                )
                discoverer.run(target_brand=brand_filter, resume=True)
        finally:
            cat_repo.close()

        return list(
            catalogue_col.find(query).sort(
                [("brand", 1), ("model", 1), ("storageGb", 1), ("storage", 1)]
            )
        )

    def _check_interrupt(self, job_id: ObjectId, competitor: str) -> Optional[str]:
        """Returns 'PAUSE' or 'CANCEL' if execution should stop gracefully before next item."""
        free_mb = available_memory_mb()
        if self.config.min_free_memory_mb and free_mb is not None and free_mb < self.config.min_free_memory_mb:
            self.logger.warning(
                "Free memory is low; stopping and resuming next run",
                free_mb=free_mb,
                min_free_mb=self.config.min_free_memory_mb,
            )
            return "LOW_MEMORY"
        if self.stop_event.is_set():
            # On worker SIGTERM/SIGINT, keep job status as RUNNING (or release lease) so
            # restarted worker automatically picks up incomplete work from checkpoint!
            return "WORKER_SHUTDOWN"
        signal = self.coordinator.poll_control_signal(job_id)
        if signal in {"PAUSE", "CANCEL"}:
            return signal
        self.coordinator.renew_worker_lease(competitor, job_id)
        return None

    def _execute_playwright_crawl(
        self,
        job: dict[str, Any],
        items: list[dict[str, Any]],
        completed_keys: set[str],
    ) -> str:
        if any("pageKind" in item for item in items):
            return self._execute_direct_crawl(job, items, completed_keys)

        job_id: ObjectId = job["_id"]
        competitor: str = job["competitor"]
        total_phones = len(items)

        # Group remaining items by brand -> model -> [variants]
        grouped: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(
            lambda: defaultdict(list)
        )
        for item in items:
            v_key = item["variantKey"]
            if v_key in completed_keys:
                continue
            grouped[item["brand"]][item["model"]].append(item)

        if not grouped:
            return "COMPLETED"

        with BrowserSession(
            config=self.config,
            logger=self.logger,
            session_name=f"crawl_job_{str(job_id)}",
        ) as page:
            adapter = CashifyAdapter(
                page=page,
                config=self.config,
                logger=self.logger,
                capture_step_screenshots=False,
            )
            extractor = CashifyPriceExtractor(config=self.config, logger=self.logger)

            adapter.open_homepage()
            self._human_delay()
            adapter.open_sell_phone()
            discovered_brands = adapter.discover_brands()
            brand_option_map = {b.name.strip().lower(): b for b in discovered_brands}

            brand_names = list(grouped.keys())
            for b_idx, brand_name in enumerate(brand_names):
                interrupt = self._check_interrupt(job_id, competitor)
                if interrupt:
                    return interrupt

                brand_opt = brand_option_map.get(brand_name.strip().lower())
                try:
                    self._human_delay()
                    if brand_opt is not None:
                        adapter.click_brand_option(brand_opt)
                    else:
                        brand_opt = adapter.select_brand(brand_name)
                except Exception as brand_err:
                    if "Access control detected" in str(brand_err):
                        raise
                    # Mark all remaining variants of this brand UNAVAILABLE/FAILED cleanly
                    for model_name, variants in grouped[brand_name].items():
                        for v in variants:
                            self._record_non_success(
                                job_id=job_id,
                                competitor=competitor,
                                item=v,
                                status="UNAVAILABLE",
                                error_message=str(brand_err),
                                total_phones=total_phones,
                            )
                    continue

                models_dict = grouped[brand_name]
                for model_name, variants in models_dict.items():
                    interrupt = self._check_interrupt(job_id, competitor)
                    if interrupt:
                        return interrupt

                    try:
                        self._human_delay()
                        model_opt = adapter.select_model(model_name)
                    except Exception as model_err:
                        if "Access control detected" in str(model_err):
                            raise
                        for v in variants:
                            self._record_non_success(
                                job_id=job_id,
                                competitor=competitor,
                                item=v,
                                status="UNAVAILABLE",
                                error_message=str(model_err),
                                total_phones=total_phones,
                            )
                        try:
                            adapter.go_back_to_brand(brand_opt)
                        except Exception:
                            adapter.open_homepage()
                            adapter.open_sell_phone()
                            adapter.click_brand_option(brand_opt)
                        continue

                    for v_idx, variant in enumerate(variants):
                        interrupt = self._check_interrupt(job_id, competitor)
                        if interrupt:
                            return interrupt

                        v_key = variant["variantKey"]
                        storage_display = variant["storage"]
                        variant_selector = variant.get("rawVariantLabel") or storage_display

                        self.coordinator.update_current_item(
                            job_id=job_id,
                            brand=brand_name,
                            model=model_name,
                            storage=storage_display,
                            variant_key=v_key,
                        )

                        try:
                            self._human_delay()
                            adapter.select_storage(variant_selector)
                            result = extractor.extract(
                                page=page,
                                brand=brand_name,
                                model=model_name,
                                storage=storage_display,
                                competitor=competitor,
                            )

                            self._save_result(job_id, competitor, variant, result, total_phones)

                        except Exception as var_err:
                            if "Access control detected" in str(var_err):
                                raise

                            outcome = (
                                "UNAVAILABLE"
                                if isinstance(var_err, LookupError)
                                else "FAILED"
                            )
                            self._record_non_success(
                                job_id=job_id,
                                competitor=competitor,
                                item=variant,
                                status=outcome,
                                error_message=str(var_err),
                                total_phones=total_phones,
                            )

                        # Navigate back to model variant page if another variant remains for this model
                        if v_idx < len(variants) - 1:
                            try:
                                adapter.go_back_to_model(model_opt)
                            except Exception:
                                adapter.go_back_to_brand(brand_opt)
                                model_opt = adapter.select_model(model_name)

                    # Return to brand model list before next model
                    try:
                        adapter.go_back_to_brand(brand_opt)
                    except Exception:
                        adapter.open_homepage()
                        adapter.open_sell_phone()
                        adapter.click_brand_option(brand_opt)

                if b_idx < len(brand_names) - 1:
                    try:
                        adapter.go_back_to_brands()
                    except Exception:
                        adapter.open_homepage()
                        adapter.open_sell_phone()

        return "COMPLETED"

    def _save_result(
        self,
        job_id: ObjectId,
        competitor: str,
        item: dict[str, Any],
        result: dict[str, Any],
        total_phones: int,
    ) -> None:
        brand_name = item["brand"]
        model_name = item["model"]
        storage_display = item["storage"]
        v_key = item["variantKey"]
        status = result["status"]
        if status not in {"SUCCESS", "SKIPPED_BLOCKED"}:
            self.logger.warning(
                "No price for this size",
                brand=item["brand"],
                model=item["model"],
                storage=item["storage"],
                status=status,
                error=str(result.get("reason") or "")[:300],
            )
        if status == "SKIPPED_BLOCKED":
            raise RuntimeError(
                f"Access control detected during extraction: {result.get('reason')}"
            )

        self.price_repo.save_latest_price(
            competitor=competitor,
            brand=brand_name,
            model=model_name,
            storage=storage_display,
            status=status,
            upto_price=result.get("uptoPrice"),
            source_url=result.get("sourceUrl"),
            checked_at=result.get("checkedAt"),
            crawl_job_id=job_id,
            error_message=result.get("reason"),
        )
        log_level = (
            "INFO"
            if status == "SUCCESS"
            else ("WARN" if status == "EXTRA_QUESTION_STOPPED" else "ERROR")
        )
        self.price_repo.save_crawl_log(
            crawl_job_id=job_id,
            competitor=competitor,
            level=log_level,
            message=(
                f"Extracted {status}"
                + (
                    f": ₹{result.get('uptoPrice')}"
                    if status == "SUCCESS"
                    else f": {result.get('reason')}"
                )
            ),
            brand=brand_name,
            model=model_name,
            storage=storage_display,
            scan_status=status,
            metadata={"sourceUrl": result.get("sourceUrl")},
        )
        self.coordinator.record_item_completion(
            job_id=job_id,
            competitor=competitor,
            variant_key=v_key,
            outcome_status=status,
            total_phones=total_phones,
        )

    def _execute_direct_crawl(
        self,
        job: dict[str, Any],
        items: list[dict[str, Any]],
        completed_keys: set[str],
    ) -> str:
        """Phone Club list: open each size's Cashify page directly (one page load per price).

        Prices are read over plain HTTP first (_http_pass); the browser opens only for the rest.
        The browser is restarted every BROWSER_RESTART_EVERY sizes (a long session grows until a
        small server runs out of memory), and sizes that fail are tried once more at the end in
        a fresh browser."""
        job_id: ObjectId = job["_id"]
        competitor: str = job["competitor"]
        total_phones = len(items)
        todo = [i for i in items if i["variantKey"] not in completed_keys]

        for item in [i for i in todo if not i.get("pageHref")]:
            self._record_non_success(
                job_id=job_id,
                competitor=competitor,
                item=item,
                status="UNAVAILABLE",
                error_message="Not on Cashify (no page for this model and size)",
                total_phones=total_phones,
            )
        todo = [i for i in todo if i.get("pageHref")]
        if self.config.cashify_http:
            outcome, todo = self._http_pass(job_id, competitor, todo, total_phones)
            if outcome:
                return outcome
        need, free = self.config.min_browser_memory_mb, available_memory_mb()
        if todo and need and free is not None and free < need:
            self.logger.warning("Too little free memory for the browser; resuming next run", free_mb=free, sizes=len(todo))
            return "LOW_MEMORY"
        every = self.config.browser_restart_every or len(todo) or 1

        again: list[dict[str, Any]] = []
        for start in range(0, len(todo), every):
            outcome = self._direct_batch(job_id, competitor, todo[start : start + every], False, again, total_phones)
            if outcome:
                return outcome

        if again:
            self.logger.info("Trying the sizes that failed once more", sizes=len(again))
        for start in range(0, len(again), every):
            outcome = self._direct_batch(job_id, competitor, again[start : start + every], True, [], total_phones)
            if outcome:
                return outcome
        return "COMPLETED"

    def _http_pass(
        self,
        job_id: ObjectId,
        competitor: str,
        todo: list[dict[str, Any]],
        total_phones: int,
    ) -> tuple[Optional[str], list[dict[str, Any]]]:
        """Prices over plain HTTP. Returns (interrupt reason or None, the sizes left for the browser)."""
        pages = self._cashify_pages or CashifyPages()
        # A model page needs its size picked on the page: browser only.
        left = [i for i in todo if i["pageKind"] != "size"]
        sizes = [i for i in todo if i["pageKind"] == "size"]
        in_a_row = 0
        for n, item in enumerate(sizes):
            interrupt = self._check_interrupt(job_id, competitor)
            if interrupt:
                return interrupt, []
            self.coordinator.update_current_item(
                job_id=job_id, brand=item["brand"], model=item["model"],
                storage=item["storage"], variant_key=item["variantKey"],
            )
            try:
                price = pages.price(item)
            except SiteBlocked as err:
                # Refused: stop here. The browser is never used to get around it.
                raise RuntimeError(f"Access control detected: {err}") from err
            except Exception as err:  # noqa: BLE001 - this size goes to the browser
                in_a_row += 1
                left.append(item)
                self.logger.info(
                    "No price over HTTP; left for the browser",
                    model=item["model"], storage=item["storage"], reason=(str(err) or type(err).__name__)[:200],
                )
                if in_a_row >= HTTP_MAX_IN_A_ROW:
                    if isinstance(err, SiteDown):
                        raise RuntimeError(DOWN) from err
                    self.logger.warning("Cashify's pages look different; using the browser for the rest", sizes=len(sizes) - n - 1)
                    left.extend(sizes[n + 1 :])
                    break
                continue
            in_a_row = 0
            result = {"status": "SUCCESS", "uptoPrice": price, "sourceUrl": f"{BASE}{item['pageHref']}"}
            self._save_result(job_id, competitor, item, result, total_phones)
            self.logger.info(
                "Extracted verified Cashify Up To price",
                brand=item["brand"], model=item["model"], storage=item["storage"], uptoPrice=price, via="http",
            )
        self.logger.info("Cashify prices over HTTP done", sizes=len(todo), left_for_browser=len(left))
        return None, left

    def _direct_batch(
        self,
        job_id: ObjectId,
        competitor: str,
        batch: list[dict[str, Any]],
        last_try: bool,
        again: list[dict[str, Any]],
        total_phones: int,
    ) -> Optional[str]:
        """Prices one batch of sizes in its own browser; returns an interrupt reason or None."""
        with BrowserSession(
            config=self.config,
            logger=self.logger,
            session_name=f"crawl_job_{str(job_id)}",
        ) as page:
            adapter = CashifyAdapter(
                page=page,
                config=self.config,
                logger=self.logger,
                capture_step_screenshots=False,
            )
            extractor = CashifyPriceExtractor(config=self.config, logger=self.logger)
            for item in batch:
                interrupt = self._check_interrupt(job_id, competitor)
                if interrupt:
                    return interrupt
                self.coordinator.update_current_item(
                    job_id=job_id,
                    brand=item["brand"],
                    model=item["model"],
                    storage=item["storage"],
                    variant_key=item["variantKey"],
                )
                try:
                    self._human_delay()
                    adapter.current_brand = item["brand"]
                    adapter.open_model_page(ModelOption(name=item["model"], href=item["pageHref"]))
                    if item["pageKind"] == "model":
                        adapter.select_storage(item["rawVariantLabel"])
                    result = extractor.extract(
                        page=page,
                        brand=item["brand"],
                        model=item["model"],
                        storage=item["storage"],
                        competitor=competitor,
                    )
                    if result["status"] == "FAILED" and not last_try:
                        again.append(item)  # e.g. the price did not show in time
                        continue
                    self._save_result(job_id, competitor, item, result, total_phones)
                except Exception as err:
                    if "Access control detected" in str(err):
                        raise
                    if not isinstance(err, LookupError) and not last_try:
                        self.logger.warning(
                            "Size failed; trying it again at the end",
                            model=item["model"],
                            storage=item["storage"],
                            error=(str(err) or type(err).__name__)[:300],
                        )
                        again.append(item)
                        if page.is_closed():
                            again.extend(i for i in batch[batch.index(item) + 1 :])
                            return None  # the browser died: the rest of this batch waits too
                        continue
                    self._record_non_success(
                        job_id=job_id,
                        competitor=competitor,
                        item=item,
                        status="UNAVAILABLE" if isinstance(err, LookupError) else "FAILED",
                        error_message=str(err) or type(err).__name__,
                        total_phones=total_phones,
                    )
        return None

    def _record_non_success(
        self,
        job_id: ObjectId,
        competitor: str,
        item: dict[str, Any],
        status: str,
        error_message: str,
        total_phones: int,
    ) -> None:
        self.logger.warning(
            "No price for this size",
            brand=item["brand"],
            model=item["model"],
            storage=item["storage"],
            status=status,
            error=(error_message or "")[:300],
        )
        self.price_repo.save_latest_price(
            competitor=competitor,
            brand=item["brand"],
            model=item["model"],
            storage=item["storage"],
            status=status,
            upto_price=None,
            source_url=None,
            crawl_job_id=job_id,
            error_message=error_message,
        )
        self.price_repo.save_crawl_log(
            crawl_job_id=job_id,
            competitor=competitor,
            level="WARN" if status == "UNAVAILABLE" else "ERROR",
            message=error_message,
            brand=item["brand"],
            model=item["model"],
            storage=item["storage"],
            scan_status=status,
        )
        self.coordinator.record_item_completion(
            job_id=job_id,
            competitor=competitor,
            variant_key=item["variantKey"],
            outcome_status=status,
            total_phones=total_phones,
        )

    def run_job(self, job: dict[str, Any]) -> str:
        """
        Executes a claimed `crawl_jobs` document end-to-end and finalizes its status.
        Returns the resulting terminal/paused state string.
        """
        job_id: ObjectId = job["_id"]
        competitor: str = job["competitor"]
        brand_filter: Optional[str] = job.get("brandFilter")
        model_filter: Optional[str] = job.get("modelFilter")

        try:
            items = self._load_active_catalogue(competitor, brand_filter, model_filter)
            completed_keys = self.coordinator.get_completed_variant_keys(job_id)
            self.coordinator.initialize_job_total(
                job_id=job_id,
                total_phones=len(items),
                completed_count=len(completed_keys),
            )

            if not items:
                self.coordinator.mark_failed(
                    job_id,
                    competitor,
                    "No active catalogue combinations found to crawl.",
                )
                return "FAILED"

            if self._session_runner is not None:
                outcome = self._session_runner(job, items, completed_keys)
            else:
                outcome = self._execute_playwright_crawl(job, items, completed_keys)

            if outcome == "PAUSE":
                self.coordinator.mark_paused(
                    job_id, competitor, "Job paused cleanly at checkpoint."
                )
                return "PAUSED"
            if outcome == "CANCEL":
                self.coordinator.mark_cancelled(
                    job_id, competitor, "Job cancelled cleanly at checkpoint."
                )
                return "CANCELLED"
            if outcome in {"WORKER_SHUTDOWN", "LOW_MEMORY"}:
                # Keep RUNNING so restarting worker reclaims & resumes from checkpoint,
                # but release lease immediately so restart doesn't have to wait for TTL.
                self.price_repo.save_crawl_log(
                    crawl_job_id=job_id,
                    competitor=competitor,
                    level="WARN",
                    message=(
                        "Free memory was low; stopped at a checkpoint and resumes next run."
                        if outcome == "LOW_MEMORY"
                        else "Worker received shutdown signal; releasing lease for safe resume on restart."
                    ),
                )
                self.coordinator.release_worker_lease(competitor)
                return "INTERRUPTED_FOR_RESUME"

            self.coordinator.mark_completed(job_id, competitor)
            return "COMPLETED"

        except Exception as err:
            msg = str(err)
            if "Access control detected" in msg:
                self.coordinator.mark_aborted_blocked(job_id, competitor, msg)
                return "ABORTED_BLOCKED"

            self.logger.error(
                "Crawl job failed with unhandled exception",
                job_id=str(job_id),
                error=msg,
                exc_info=True,
            )
            self.coordinator.mark_failed(job_id, competitor, msg)
            return "FAILED"
