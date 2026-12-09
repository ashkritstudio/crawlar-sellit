from __future__ import annotations

import re
from urllib.parse import urlparse
from pathlib import Path
from typing import Optional

from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError

from browser.page_helpers import (
    capture_screenshot,
    detect_access_block,
    open_homepage as helper_open_homepage,
    wait_for_page_ready,
)
from competitors.base_adapter import (
    BaseCompetitorAdapter,
    BrandOption,
    ModelOption,
    StorageOption,
)
from competitors.cashify_sitemap import CashifySitemap
from config import CrawlerConfig
from logger import StructuredLogger


def normalize_token(value: str) -> str:
    """Normalize text for reliable case- and whitespace-insensitive comparison."""
    return re.sub(r"\s+", " ", value.strip()).lower()


def normalize_storage_token(value: str) -> str:
    """Normalize storage labels such as '256 GB' and '256GB' to '256gb'."""
    return re.sub(r"\s+", "", value.strip()).lower()


class CashifyAdapter(BaseCompetitorAdapter):
    """
    Verified UI-driven Playwright adapter for Cashify (https://www.cashify.in/).

    Every selector in this class was verified against live Cashify DOM:
      - Homepage Sell Phone link: role='link', name='Sell Phone' (visible)
      - Brand directory expansion: a[href="/sell-old-mobile-phone/brands"]:visible
      - Brand cards: a[href*="/sell-old-mobile-phone/sell-"]:visible
      - Model cards: a[href*="/sell-old-mobile-phone/used-"]:visible
      - Storage / variant cards: ul li a[href*="/sell-old-mobile-phone/used-"]:visible
    """

    SELL_PHONE_LINK_NAME = "Sell Phone"
    MORE_BRANDS_SELECTOR = 'a[href="/sell-old-mobile-phone/brands"]:visible'
    BRAND_LINK_SELECTOR = 'a[href*="/sell-old-mobile-phone/sell-"]:visible'
    MODEL_LINK_SELECTOR = 'a[href*="/sell-old-mobile-phone/used-"]:visible'
    STORAGE_LINK_SELECTOR = 'ul li a[href*="/sell-old-mobile-phone/used-"]:visible'

    def __init__(
        self,
        page: Page,
        config: CrawlerConfig,
        logger: StructuredLogger,
        capture_step_screenshots: bool = True,
    ) -> None:
        self.page = page
        self.config = config
        self.logger = logger
        self.capture_step_screenshots = capture_step_screenshots
        self.current_brand: Optional[str] = None
        self.current_model: Optional[str] = None
        self.screenshots: dict[str, Path] = {}

    def _check_access_block(self, step: str) -> None:
        block_reason = detect_access_block(self.page)
        if block_reason:
            self._maybe_screenshot(f"blocked_{step}")
            raise RuntimeError(f"Access control detected at {step}: {block_reason}")

    def _maybe_screenshot(self, label: str) -> Optional[Path]:
        if not self.capture_step_screenshots:
            return None
        path = capture_screenshot(
            page=self.page,
            label=label,
            screenshot_dir=self.config.screenshot_dir,
            logger=self.logger,
        )
        self.screenshots[label] = path
        return path

    def open_homepage(self) -> None:
        helper_open_homepage(
            page=self.page,
            url=self.config.competitor_url,
            config=self.config,
            logger=self.logger,
        )
        self._check_access_block("homepage")
        self._maybe_screenshot("step1_cashify_homepage")

    def open_sell_phone(self) -> None:
        self.logger.info("Locating visible 'Sell Phone' / 'Sell Now' control on homepage")

        sell_link = (
            self.page.get_by_role("link", name=self.SELL_PHONE_LINK_NAME)
            .locator("visible=true")
            .first
        )
        sell_link.wait_for(state="visible", timeout=self.config.action_timeout_ms)
        sell_link.scroll_into_view_if_needed(timeout=self.config.action_timeout_ms)

        with self.page.expect_navigation(
            url=re.compile(r".*/sell-old-mobile-phone.*"),
            timeout=self.config.nav_timeout_ms,
        ):
            sell_link.click(timeout=self.config.action_timeout_ms)

        wait_for_page_ready(self.page, timeout_ms=self.config.nav_timeout_ms, logger=self.logger)
        self._check_access_block("sell_phone")

        # Expand full brand directory if "More Brands" link is visible
        more_brands = self.page.locator(self.MORE_BRANDS_SELECTOR).first
        try:
            more_brands.wait_for(state="visible", timeout=3000)
            self.logger.info("Expanding full brand list via visible 'More Brands' link")
            with self.page.expect_navigation(
                url=re.compile(r".*/sell-old-mobile-phone/brands.*"),
                timeout=self.config.nav_timeout_ms,
            ):
                more_brands.click(timeout=self.config.action_timeout_ms)
            wait_for_page_ready(
                self.page, timeout_ms=self.config.nav_timeout_ms, logger=self.logger
            )
        except PlaywrightTimeoutError:
            self.logger.debug("No 'More Brands' link visible; using current brand directory")

        self.page.locator(self.BRAND_LINK_SELECTOR).first.wait_for(
            state="visible", timeout=self.config.action_timeout_ms
        )
        self._maybe_screenshot("step2_sell_phone_brands")

    def discover_brands(self) -> list[BrandOption]:
        self.page.locator(self.BRAND_LINK_SELECTOR).first.wait_for(
            state="visible", timeout=self.config.action_timeout_ms
        )

        raw_brands: list[dict[str, Optional[str]]] = self.page.evaluate(
            """() => {
              const seen = new Set();
              const out = [];
              for (const anchor of document.querySelectorAll('a[href*="/sell-old-mobile-phone/sell-"]')) {
                const rect = anchor.getBoundingClientRect();
                if (rect.width <= 0 || rect.height <= 0) continue;
                const style = getComputedStyle(anchor);
                if (style.visibility === 'hidden' || style.display === 'none') continue;
                const href = anchor.getAttribute('href') || '';
                const img = anchor.querySelector('img');
                const text = (anchor.innerText || '').trim().replace(/\\s+/g, ' ');
                const label = text || (img && img.alt ? img.alt.trim() : '');
                if (!label || !href || seen.has(href)) continue;
                seen.add(href);
                out.push({ name: label, href });
              }
              return out;
            }"""
        )

        brands = [BrandOption(name=item["name"] or "", href=item["href"]) for item in raw_brands]
        self.logger.info("Discovered visible mobile brands", count=len(brands))
        return brands

    def click_brand_option(self, matched: BrandOption) -> BrandOption:
        if not matched.href:
            raise LookupError(f"Brand '{matched.name}' does not have a valid href.")

        self.logger.info("Selecting brand via UI link", brand=matched.name, href=matched.href)
        brand_locator = self.page.locator(f'a[href="{matched.href}"]:visible').first
        brand_locator.wait_for(state="visible", timeout=self.config.action_timeout_ms)
        brand_locator.scroll_into_view_if_needed(timeout=self.config.action_timeout_ms)

        with self.page.expect_navigation(
            url=re.compile(re.escape(matched.href)),
            timeout=self.config.nav_timeout_ms,
        ):
            brand_locator.click(timeout=self.config.action_timeout_ms)

        wait_for_page_ready(self.page, timeout_ms=self.config.nav_timeout_ms, logger=self.logger)
        self._check_access_block(f"brand_{matched.name}")
        self.page.locator(self.MODEL_LINK_SELECTOR).first.wait_for(
            state="visible", timeout=self.config.action_timeout_ms
        )

        self.current_brand = matched.name
        self._maybe_screenshot(f"step3_brand_{matched.name}")
        return matched

    def select_brand(self, brand_name: str) -> BrandOption:
        brands = self.discover_brands()
        target = normalize_token(brand_name)

        matched = next((b for b in brands if normalize_token(b.name) == target), None)
        if matched is None:
            matched = next((b for b in brands if target in normalize_token(b.name)), None)

        if matched is None or not matched.href:
            available = [b.name for b in brands]
            raise LookupError(
                f"Brand '{brand_name}' not found in visible brand directory. Available: {available}"
            )

        return self.click_brand_option(matched)

    def go_back_to_brands(self) -> None:
        self.logger.info("Returning to Cashify brands directory via UI navigation")
        more_or_sell = self.page.locator(
            'a[href="/sell-old-mobile-phone/brands"]:visible, a[href="/sell-old-mobile-phone"]:visible'
        ).first
        try:
            more_or_sell.wait_for(state="visible", timeout=3000)
            more_or_sell.click(timeout=self.config.action_timeout_ms)
            wait_for_page_ready(
                self.page, timeout_ms=self.config.nav_timeout_ms, logger=self.logger
            )
            more_brands = self.page.locator(self.MORE_BRANDS_SELECTOR).first
            try:
                more_brands.wait_for(state="visible", timeout=2000)
                more_brands.click(timeout=self.config.action_timeout_ms)
                wait_for_page_ready(
                    self.page, timeout_ms=self.config.nav_timeout_ms, logger=self.logger
                )
            except PlaywrightTimeoutError:
                pass
        except PlaywrightTimeoutError:
            self.page.go_back(wait_until="domcontentloaded", timeout=self.config.nav_timeout_ms)
            wait_for_page_ready(
                self.page, timeout_ms=self.config.nav_timeout_ms, logger=self.logger
            )

        self.page.locator(self.BRAND_LINK_SELECTOR).first.wait_for(
            state="visible", timeout=self.config.action_timeout_ms
        )

    def _load_dynamic_models_if_present(self) -> None:
        """Handles lazy-loaded or paginated model lists if Cashify renders additional items."""
        previous_count = -1
        for _ in range(5):
            current_count = self.page.locator(self.MODEL_LINK_SELECTOR).count()
            if current_count == previous_count:
                break
            previous_count = current_count

            load_more = self.page.get_by_role(
                "button", name=re.compile(r"^(load more|view more|show more)$", re.I)
            ).locator("visible=true").first
            try:
                load_more.wait_for(state="visible", timeout=1000)
                load_more.scroll_into_view_if_needed(timeout=self.config.action_timeout_ms)
                load_more.click(timeout=self.config.action_timeout_ms)
                wait_for_page_ready(
                    self.page, timeout_ms=self.config.action_timeout_ms, logger=self.logger
                )
            except PlaywrightTimeoutError:
                break

    def discover_models(self) -> list[ModelOption]:
        self.page.locator(self.MODEL_LINK_SELECTOR).first.wait_for(
            state="visible", timeout=self.config.action_timeout_ms
        )
        self._load_dynamic_models_if_present()

        raw_models: list[dict[str, Optional[str]]] = self.page.evaluate(
            """() => {
              const seen = new Set();
              const out = [];
              for (const anchor of document.querySelectorAll('a[href*="/sell-old-mobile-phone/used-"]')) {
                const rect = anchor.getBoundingClientRect();
                if (rect.width <= 0 || rect.height <= 0) continue;
                const style = getComputedStyle(anchor);
                if (style.visibility === 'hidden' || style.display === 'none') continue;
                const href = anchor.getAttribute('href') || '';
                const text = (anchor.innerText || '').trim().replace(/\\s+/g, ' ');
                if (!text || !href || seen.has(href)) continue;
                seen.add(href);
                out.push({ name: text, href });
              }
              return out;
            }"""
        )

        models = [ModelOption(name=item["name"] or "", href=item["href"]) for item in raw_models]
        self.logger.info(
            "Discovered visible models for brand",
            brand=self.current_brand,
            count=len(models),
        )
        return models

    def _match_model(self, models: list[ModelOption], model_name: str) -> Optional[ModelOption]:
        target = normalize_token(model_name)
        brand_prefix = normalize_token(self.current_brand or "")

        def strip_brand(text: str) -> str:
            norm = normalize_token(text)
            if brand_prefix and norm.startswith(f"{brand_prefix} "):
                return norm[len(brand_prefix) + 1 :].strip()
            return norm

        # 1. Exact match on full name or brand-stripped name (prevents 'iPhone 13' matching 'iPhone 13 Mini')
        for m in models:
            if normalize_token(m.name) == target or strip_brand(m.name) == target:
                return m

        # 2. Exact match with brand prepended
        if brand_prefix and not target.startswith(brand_prefix):
            combined = f"{brand_prefix} {target}"
            for m in models:
                if normalize_token(m.name) == combined:
                    return m

        # 3. Fallback word-boundary match
        pattern = re.compile(rf"(?:^|\b){re.escape(target)}(?:$|\b)")
        for m in models:
            if pattern.search(normalize_token(m.name)):
                return m

        return None

    def click_model_option(self, matched: ModelOption) -> ModelOption:
        if not matched.href:
            raise LookupError(f"Model '{matched.name}' does not have a valid href.")

        self.logger.info("Selecting model via UI link", model=matched.name, href=matched.href)
        model_locator = self.page.locator(f'a[href="{matched.href}"]:visible').first
        model_locator.wait_for(state="visible", timeout=self.config.action_timeout_ms)
        model_locator.scroll_into_view_if_needed(timeout=self.config.action_timeout_ms)

        with self.page.expect_navigation(
            url=re.compile(re.escape(matched.href)),
            timeout=self.config.nav_timeout_ms,
        ):
            model_locator.click(timeout=self.config.action_timeout_ms)

        wait_for_page_ready(self.page, timeout_ms=self.config.nav_timeout_ms, logger=self.logger)
        self._check_access_block(f"model_{matched.name}")

        self.current_model = matched.name
        self._maybe_screenshot(f"step4_model_{matched.name}")
        return matched

    _sitemap: Optional[CashifySitemap] = None  # shared: loaded once per process

    @classmethod
    def sitemap(cls) -> CashifySitemap:
        if cls._sitemap is None:
            cls._sitemap = CashifySitemap().load()
        return cls._sitemap

    def _find_model_in_sitemap(self, model_name: str) -> Optional[ModelOption]:
        """A brand page only lists its popular phones (Samsung shows no Galaxy S24), so
        models missing there are looked up in Cashify's public sitemap and opened directly."""
        try:
            found = self.sitemap().resolve(self.current_brand or "", model_name, None)
        except Exception as exc:  # noqa: BLE001 - best effort fallback
            self.logger.warning("Could not read Cashify sitemap", error=str(exc))
            return None
        return ModelOption(name=model_name, href=found.href) if found else None

    def open_model_page(self, matched: ModelOption) -> ModelOption:
        self.logger.info("Opening model page from sitemap", model=matched.name, href=matched.href)
        self.page.goto(
            f"https://www.cashify.in{matched.href}",
            wait_until="domcontentloaded",
            timeout=self.config.nav_timeout_ms,
        )
        wait_for_page_ready(self.page, timeout_ms=self.config.nav_timeout_ms, logger=self.logger)
        self._check_access_block(f"model_{matched.name}")
        self.current_model = matched.name
        self._maybe_screenshot(f"step4_model_{matched.name}")
        return matched

    def select_model(self, model_name: str) -> ModelOption:
        models = self.discover_models()
        matched = self._match_model(models, model_name)

        if matched is None or not matched.href:
            from_sitemap = self._find_model_in_sitemap(model_name)
            if from_sitemap is not None:
                return self.open_model_page(from_sitemap)
            sample = [m.name for m in models[:15]]
            raise LookupError(
                f"Model '{model_name}' not found under brand '{self.current_brand}'. "
                f"Sample available models: {sample}"
            )

        return self.click_model_option(matched)

    def go_back_to_brand(self, brand: BrandOption) -> None:
        self.logger.debug("Returning to brand model list via UI breadcrumb", brand=brand.name)
        if brand.href:
            breadcrumb = self.page.locator(f'a[href="{brand.href}"]:visible').first
            try:
                breadcrumb.wait_for(state="visible", timeout=2500)
                with self.page.expect_navigation(
                    url=re.compile(re.escape(brand.href)),
                    timeout=self.config.nav_timeout_ms,
                ):
                    breadcrumb.click(timeout=self.config.action_timeout_ms)
                wait_for_page_ready(
                    self.page, timeout_ms=self.config.nav_timeout_ms, logger=self.logger
                )
                self.page.locator(self.MODEL_LINK_SELECTOR).first.wait_for(
                    state="visible", timeout=self.config.action_timeout_ms
                )
                return
            except PlaywrightTimeoutError:
                pass

        self.page.go_back(wait_until="domcontentloaded", timeout=self.config.nav_timeout_ms)
        wait_for_page_ready(self.page, timeout_ms=self.config.nav_timeout_ms, logger=self.logger)
        self.page.locator(self.MODEL_LINK_SELECTOR).first.wait_for(
            state="visible", timeout=self.config.action_timeout_ms
        )

    def discover_storage(self) -> list[StorageOption]:
        # Wait briefly for storage variant list if this model has selectable variants
        try:
            self.page.locator(self.STORAGE_LINK_SELECTOR).first.wait_for(
                state="visible", timeout=3500
            )
        except PlaywrightTimeoutError:
            self.logger.debug(
                "No multi-variant storage list visible; checking single-variant page state",
                url=self.page.url,
            )

        raw_variants: list[dict[str, Optional[str]]] = self.page.evaluate(
            """() => {
              const seen = new Set();
              const out = [];
              for (const anchor of document.querySelectorAll('ul li a[href*="/sell-old-mobile-phone/used-"]')) {
                const rect = anchor.getBoundingClientRect();
                if (rect.width <= 0 || rect.height <= 0) continue;
                const style = getComputedStyle(anchor);
                if (style.visibility === 'hidden' || style.display === 'none') continue;
                const href = anchor.getAttribute('href') || '';
                const text = (anchor.innerText || '').trim().replace(/\\s+/g, ' ');
                if (!text || !href || seen.has(href)) continue;
                seen.add(href);
                out.push({ label: text, href });
              }
              return out;
            }"""
        )

        options = [StorageOption(label=item["label"] or "", href=item["href"]) for item in raw_variants]

        # Single-variant fallback: e.g. H1 "Sell Old Samsung Galaxy A03 Core (2 GB/32 GB)"
        if not options:
            h1_text = ""
            try:
                h1_text = self.page.locator("h1").first.inner_text(timeout=3000).strip()
            except PlaywrightTimeoutError:
                h1_text = ""
            match = re.search(
                r"\(\s*((?:\d+\s*(?:MB|GB|TB)\s*/\s*)?\d+\s*(?:MB|GB|TB))\s*\)",
                h1_text,
                re.IGNORECASE,
            )
            if match:
                current_path = urlparse(self.page.url).path
                options = [StorageOption(label=match.group(1).strip(), href=current_path)]

        self.logger.info(
            "Discovered storage variants",
            model=self.current_model,
            variants=[o.label for o in options],
        )
        return options

    def _match_storage(
        self, options: list[StorageOption], storage_name: str
    ) -> Optional[StorageOption]:
        target_compact = normalize_storage_token(storage_name)

        # 1. Exact compact match (e.g. '256GB' == '256 GB')
        for opt in options:
            if normalize_storage_token(opt.label) == target_compact:
                return opt

        # 2. RAM/Storage composite match (e.g. '256GB' matches '8 GB/256 GB' ending in '/256gb')
        for opt in options:
            compact_label = normalize_storage_token(opt.label)
            if compact_label.endswith(f"/{target_compact}"):
                return opt

        return None

    def go_back_to_model(self, model: ModelOption) -> None:
        """Returns from a storage price page back to the model's storage-variant page via UI."""
        self.logger.debug("Returning to model variant selector via UI", model=model.name)
        if model.href:
            if urlparse(self.page.url).path.rstrip("/") == model.href.rstrip("/"):
                return
            breadcrumb = self.page.locator(f'a[href="{model.href}"]:visible').first
            try:
                breadcrumb.wait_for(state="visible", timeout=2500)
                with self.page.expect_navigation(
                    url=re.compile(re.escape(model.href)),
                    timeout=self.config.nav_timeout_ms,
                ):
                    breadcrumb.click(timeout=self.config.action_timeout_ms)
                wait_for_page_ready(
                    self.page, timeout_ms=self.config.nav_timeout_ms, logger=self.logger
                )
                return
            except PlaywrightTimeoutError:
                pass

        self.page.go_back(wait_until="domcontentloaded", timeout=self.config.nav_timeout_ms)
        wait_for_page_ready(self.page, timeout_ms=self.config.nav_timeout_ms, logger=self.logger)

    def select_storage(self, storage_name: str) -> StorageOption:
        options = self.discover_storage()
        if not options:
            raise LookupError(
                f"No selectable storage variants found on page for model '{self.current_model}' ({self.page.url})."
            )

        matched = self._match_storage(options, storage_name)
        if matched is None or not matched.href:
            available = [o.label for o in options]
            raise LookupError(
                f"Storage '{storage_name}' not found for '{self.current_model}'. Available: {available}"
            )

        current_path = urlparse(self.page.url).path.rstrip("/")
        if current_path == matched.href.rstrip("/"):
            self.logger.info(
                "Single-variant storage page already active",
                storage=matched.label,
                href=matched.href,
            )
            wait_for_page_ready(self.page, timeout_ms=self.config.nav_timeout_ms, logger=self.logger)
            self._check_access_block(f"storage_{matched.label}")
            self._maybe_screenshot(f"step5_storage_{matched.label}")
            return matched

        self.logger.info(
            "Selecting storage variant via UI link",
            storage=matched.label,
            href=matched.href,
        )
        storage_locator = self.page.locator(f'a[href="{matched.href}"]:visible').first
        storage_locator.wait_for(state="visible", timeout=self.config.action_timeout_ms)
        storage_locator.scroll_into_view_if_needed(timeout=self.config.action_timeout_ms)

        with self.page.expect_navigation(
            url=re.compile(re.escape(matched.href)),
            timeout=self.config.nav_timeout_ms,
        ):
            storage_locator.click(timeout=self.config.action_timeout_ms)

        wait_for_page_ready(self.page, timeout_ms=self.config.nav_timeout_ms, logger=self.logger)
        self._check_access_block(f"storage_{matched.label}")

        self._maybe_screenshot(f"step5_storage_{matched.label}")
        return matched
