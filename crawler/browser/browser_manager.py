from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from playwright.sync_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    sync_playwright,
)

from browser.page_helpers import capture_screenshot
from config import CrawlerConfig
from logger import StructuredLogger



HEAVY_RESOURCES = {"image", "media", "font"}
LOW_MEMORY_ARGS = [
    "--disable-dev-shm-usage",
    "--disable-gpu",
    "--disable-extensions",
    "--renderer-process-limit=1",
    "--js-flags=--max-old-space-size=256",
]

class BrowserSession:
    """Manages Playwright Chromium lifecycle, tracing, error screenshots, and safe shutdown."""

    def __init__(
        self,
        config: CrawlerConfig,
        logger: StructuredLogger,
        session_name: str = "cashify_session",
    ) -> None:
        self.config = config
        self.logger = logger
        self.session_name = session_name

        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self._page: Optional[Page] = None
        self._tracing_active: bool = False
        self.last_trace_path: Optional[Path] = None

    @property
    def page(self) -> Page:
        if self._page is None:
            raise RuntimeError("Browser page is not initialized. Enter BrowserSession context first.")
        return self._page

    def start(self) -> Page:
        self.logger.info(
            "Launching Chromium browser",
            headless=self.config.headless,
            slow_mo_ms=self.config.slow_mo_ms,
            nav_timeout_ms=self.config.nav_timeout_ms,
            action_timeout_ms=self.config.action_timeout_ms,
        )

        self._playwright = sync_playwright().start()
        low_memory = getattr(self.config, "low_memory", False)
        self._browser = self._playwright.chromium.launch(
            headless=self.config.headless,
            slow_mo=self.config.slow_mo_ms,
            args=LOW_MEMORY_ARGS if low_memory else [],
        )

        self._context = self._browser.new_context(
            viewport={
                "width": self.config.viewport_width,
                "height": self.config.viewport_height,
            },
            locale="en-IN",
            timezone_id="Asia/Kolkata",
        )
        self._context.set_default_navigation_timeout(self.config.nav_timeout_ms)
        self._context.set_default_timeout(self.config.action_timeout_ms)

        if self.config.enable_tracing:
            self._context.tracing.start(screenshots=True, snapshots=True, sources=True)
            self._tracing_active = True
            self.logger.info("Playwright tracing started")

        if low_memory:
            # Prices are text: skip pictures, fonts and video (less memory and data).
            self._context.route(
                "**/*",
                lambda route: route.abort()
                if route.request.resource_type in HEAVY_RESOURCES
                else route.continue_(),
            )
            self.logger.info("Low-memory mode: pictures, fonts and media are not loaded")

        self._page = self._context.new_page()
        return self._page

    def close(self, had_error: bool = False) -> None:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

        if had_error and self.config.screenshot_on_error and self._page is not None:
            try:
                if not self._page.is_closed():
                    capture_screenshot(
                        page=self._page,
                        label=f"{self.session_name}_error",
                        screenshot_dir=self.config.screenshot_dir,
                        logger=self.logger,
                    )
            except Exception as err:
                self.logger.warning("Failed to capture error screenshot", error=str(err))

        if self._tracing_active and self._context is not None:
            suffix = "error" if had_error else "trace"
            trace_path = self.config.trace_dir / f"{self.session_name}_{suffix}_{timestamp}.zip"
            try:
                self._context.tracing.stop(path=str(trace_path))
                self.last_trace_path = trace_path
                self.logger.info("Saved Playwright trace", trace_path=str(trace_path))
            except Exception as err:
                self.logger.warning("Failed to save Playwright trace", error=str(err))
            finally:
                self._tracing_active = False

        for resource_name, resource in (
            ("page", self._page),
            ("context", self._context),
            ("browser", self._browser),
        ):
            if resource is not None:
                try:
                    resource.close()
                except Exception as err:
                    self.logger.warning(
                        f"Error closing {resource_name}",
                        error=str(err),
                    )

        if self._playwright is not None:
            try:
                self._playwright.stop()
            except Exception as err:
                self.logger.warning("Error stopping Playwright", error=str(err))

        self._page = None
        self._context = None
        self._browser = None
        self._playwright = None
        self.logger.info("Browser session closed safely")

    def __enter__(self) -> Page:
        return self.start()

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        had_error = exc_type is not None
        if had_error:
            self.logger.error(
                "Unhandled exception inside browser session",
                error_type=getattr(exc_type, "__name__", str(exc_type)),
                error=str(exc_val),
            )
        self.close(had_error=had_error)
