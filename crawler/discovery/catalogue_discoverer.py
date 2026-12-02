from __future__ import annotations

import random
import time
from typing import Any, Optional

from competitors.base_adapter import BrandOption
from competitors.cashify_adapter import CashifyAdapter, normalize_token
from config import CrawlerConfig
from database.catalogue_repo import (
    CatalogueRepository,
    CatalogueVariantInput,
    DiscoveryRunState,
    utc_now,
)
from logger import StructuredLogger
from validation.normalization import (
    build_variant_key,
    normalize_brand_name,
    normalize_model_name,
    parse_ram_and_storage,
)


class CatalogueDiscoverer:
    """
    Resumable UI-driven catalogue discovery orchestrator for Cashify.

    Walks Brand -> Model -> Storage strictly through visible UI navigation,
    normalizes RAM vs. Storage and model qualifiers, checkpoints progress after
    every model, and persists deduplicated entries to the `catalogue` collection/table.
    """

    def __init__(
        self,
        adapter: CashifyAdapter,
        repo: CatalogueRepository,
        config: CrawlerConfig,
        logger: StructuredLogger,
    ) -> None:
        self.adapter = adapter
        self.repo = repo
        self.config = config
        self.logger = logger

    def _human_delay(self) -> None:
        low = self.config.action_delay_min_ms
        high = self.config.action_delay_max_ms
        if high <= 0:
            return
        delay_ms = random.randint(low, high)
        time.sleep(delay_ms / 1000.0)

    def _select_target_brands(
        self, discovered: list[BrandOption], target_brand: Optional[str]
    ) -> list[BrandOption]:
        if not target_brand:
            return discovered

        target_norm = normalize_token(target_brand)
        exact = [b for b in discovered if normalize_token(b.name) == target_norm]
        if exact:
            return exact

        partial = [b for b in discovered if target_norm in normalize_token(b.name)]
        if partial:
            return partial

        raise LookupError(
            f"Requested brand '{target_brand}' was not found in Cashify brand directory. "
            f"Available: {[b.name for b in discovered]}"
        )

    def run(
        self,
        target_brand: Optional[str] = None,
        resume: bool = False,
        max_models_per_brand: Optional[int] = None,
    ) -> dict[str, Any]:
        scope = f"brand:{target_brand.strip().lower()}" if target_brand else "all_brands"
        state: DiscoveryRunState = self.repo.create_or_resume_run(
            competitor=self.config.competitor_name,
            scope=scope,
            resume=resume,
        )

        self.logger.info(
            "Starting Cashify catalogue discovery",
            run_id=state.run_id,
            scope=scope,
            resume=resume,
            already_completed_brands=len(state.completed_brands),
            already_completed_models=len(state.completed_models),
        )

        try:
            self.adapter.open_homepage()
            self._human_delay()
            self.adapter.open_sell_phone()

            all_brands = self.adapter.discover_brands()
            for brand in all_brands:
                brand_clean = normalize_brand_name(brand.name)
                self.repo.save_brand(
                    competitor=self.config.competitor_name,
                    brand=brand_clean,
                    href=brand.href or "",
                )

            state.total_brands_discovered = len(all_brands)
            self.repo.save_run_checkpoint(state)

            brands_to_process = self._select_target_brands(all_brands, target_brand)
            completed_brand_set = set(state.completed_brands)
            completed_model_set = set(state.completed_models)

            for idx, brand in enumerate(brands_to_process):
                brand_clean = normalize_brand_name(brand.name)
                brand_key = brand_clean.lower()

                if brand_key in completed_brand_set:
                    self.logger.info(
                        "Skipping already completed brand from checkpoint",
                        brand=brand_clean,
                        run_id=state.run_id,
                    )
                    continue

                self._human_delay()
                self.adapter.click_brand_option(brand)
                models = self.adapter.discover_models()

                if not resume:
                    state.total_models_discovered += len(models)
                else:
                    # On resume, ensure total reflects at least discovered unique count
                    state.total_models_discovered = max(
                        state.total_models_discovered, len(models)
                    )

                for m in models:
                    clean_model = normalize_model_name(brand_clean, m.name)
                    self.repo.save_model(
                        competitor=self.config.competitor_name,
                        brand=brand_clean,
                        model=clean_model,
                        raw_model_name=m.name,
                        href=m.href or "",
                    )
                self.repo.save_run_checkpoint(state)

                models_slice = (
                    models[:max_models_per_brand]
                    if max_models_per_brand is not None
                    else models
                )

                for m_idx, model in enumerate(models_slice, start=1):
                    clean_model = normalize_model_name(brand_clean, model.name)
                    model_checkpoint_key = f"{brand_key}|{clean_model.lower()}"

                    if model_checkpoint_key in completed_model_set:
                        self.logger.debug(
                            "Skipping already completed model from checkpoint",
                            brand=brand_clean,
                            model=clean_model,
                        )
                        continue

                    try:
                        self._human_delay()
                        self.adapter.click_model_option(model)
                        storage_options = self.adapter.discover_storage()

                        if not storage_options:
                            raise ValueError(
                                f"No storage variants discovered for {brand_clean} {clean_model} at {self.adapter.page.url}"
                            )

                        for variant in storage_options:
                            parsed = parse_ram_and_storage(variant.label)
                            v_key = build_variant_key(
                                competitor=self.config.competitor_name,
                                brand=brand_clean,
                                model=clean_model,
                                ram=parsed.ram,
                                storage=parsed.storage,
                            )
                            self.repo.save_variant(
                                CatalogueVariantInput(
                                    variant_key=v_key,
                                    competitor=self.config.competitor_name,
                                    brand=brand_clean,
                                    model=clean_model,
                                    raw_model_name=model.name,
                                    ram=parsed.ram,
                                    storage=parsed.storage,
                                    ram_gb=parsed.ram_gb,
                                    storage_gb=parsed.storage_gb,
                                    raw_variant_label=parsed.raw_label,
                                    brand_href=brand.href or "",
                                    model_href=model.href or "",
                                    variant_href=variant.href or "",
                                )
                            )
                            state.total_storage_combinations_discovered += 1

                        completed_model_set.add(model_checkpoint_key)
                        state.completed_models.append(model_checkpoint_key)
                        state.last_successful_discovery_at = utc_now()
                        self.repo.save_run_checkpoint(state)

                        self.logger.info(
                            "Discovered model variants",
                            brand=brand_clean,
                            model=clean_model,
                            progress=f"{m_idx}/{len(models_slice)}",
                            variants_count=len(storage_options),
                        )

                    except Exception as model_err:
                        # Respect access blocks immediately without retrying or continuing
                        if "Access control detected" in str(model_err):
                            raise

                        state.failed_discovery_count += 1
                        state.errors.append(
                            {
                                "brand": brand_clean,
                                "model": clean_model,
                                "error": str(model_err),
                                "timestamp": utc_now().isoformat(),
                            }
                        )
                        self.repo.save_run_checkpoint(state)
                        self.logger.warning(
                            "Failed to discover model variants; continuing with next model",
                            brand=brand_clean,
                            model=clean_model,
                            error=str(model_err),
                        )
                    finally:
                        # Always return to the brand page via UI breadcrumb before next model
                        if self.adapter.page.url != f"{self.config.competitor_url.rstrip('/')}{brand.href}":
                            try:
                                self.adapter.go_back_to_brand(brand)
                            except Exception as back_err:
                                self.logger.warning(
                                    "Breadcrumb return failed; re-navigating via Sell Phone UI",
                                    error=str(back_err),
                                )
                                self.adapter.open_homepage()
                                self.adapter.open_sell_phone()
                                self.adapter.click_brand_option(brand)

                if max_models_per_brand is None or max_models_per_brand >= len(models):
                    completed_brand_set.add(brand_key)
                    state.completed_brands.append(brand_key)
                    self.repo.save_run_checkpoint(state)

                if idx < len(brands_to_process) - 1:
                    self._human_delay()
                    self.adapter.go_back_to_brands()

            state.status = (
                "COMPLETED_WITH_ERRORS"
                if state.failed_discovery_count > 0
                else "COMPLETED"
            )
            state.completed_at = utc_now()
            self.repo.save_run_checkpoint(state)

            summary = self.repo.get_summary(self.config.competitor_name)
            summary["run_id"] = state.run_id
            summary["run_status"] = state.status
            summary["run_storage_combinations_discovered"] = (
                state.total_storage_combinations_discovered
            )
            self.logger.info("Catalogue discovery run finished", **summary)
            return summary

        except Exception as fatal_err:
            state.status = "FAILED"
            state.errors.append(
                {
                    "brand": None,
                    "model": None,
                    "error": str(fatal_err),
                    "timestamp": utc_now().isoformat(),
                }
            )
            self.repo.save_run_checkpoint(state)
            self.logger.error(
                "Catalogue discovery aborted; checkpoint saved for resume",
                run_id=state.run_id,
                error=str(fatal_err),
                exc_info=True,
            )
            raise
