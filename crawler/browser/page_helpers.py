from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Union

from playwright.sync_api import Locator, Page, TimeoutError as PlaywrightTimeoutError

from config import CrawlerConfig
from logger import StructuredLogger

SelectorOrLocator = Union[str, Locator]

ACCESS_BLOCK_PATTERNS = (
    "verify you are human",
    "checking your browser",
    "attention required",
    "cloudflare",
    "access denied",
    "captcha",
)


def _sanitize_label(label: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", label.strip()).strip("_")
    return cleaned or "artifact"


def resolve_locator(page: Page, target: SelectorOrLocator) -> Locator:
    if isinstance(target, str):
        return page.locator(target)
    return target


def capture_screenshot(
    page: Page,
    label: str,
    screenshot_dir: Path,
    logger: StructuredLogger,
    full_page: bool = True,
) -> Path:
    screenshot_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"{_sanitize_label(label)}_{timestamp}.png"
    output_path = screenshot_dir / filename

    page.screenshot(path=str(output_path), full_page=full_page)
    logger.info("Captured screenshot", screenshot_path=str(output_path), url=page.url)
    return output_path


def wait_for_page_ready(
    page: Page,
    timeout_ms: int,
    logger: StructuredLogger,
) -> None:
    page.wait_for_load_state("domcontentloaded", timeout=timeout_ms)
    page.locator("body").wait_for(state="visible", timeout=timeout_ms)

    # Best-effort wait for initial network requests to settle without failing on long-polling
    try:
        page.wait_for_load_state("networkidle", timeout=min(timeout_ms, 8000))
    except PlaywrightTimeoutError:
        logger.debug("Network idle wait timed out; continuing with visible DOM", url=page.url)


def open_homepage(
    page: Page,
    url: str,
    config: CrawlerConfig,
    logger: StructuredLogger,
) -> None:
    logger.info("Opening target homepage", url=url)
    response = page.goto(url, wait_until="domcontentloaded", timeout=config.nav_timeout_ms)
    status_code = response.status if response is not None else None

    wait_for_page_ready(page, timeout_ms=config.nav_timeout_ms, logger=logger)

    logger.info(
        "Homepage loaded",
        requested_url=url,
        final_url=page.url,
        http_status=status_code,
        page_title=page.title(),
    )

    if status_code is not None and status_code >= 400:
        raise RuntimeError(f"Homepage returned HTTP {status_code} at {page.url}")


def detect_access_block(page: Page) -> str | None:
    title = (page.title() or "").lower()
    for pattern in ACCESS_BLOCK_PATTERNS:
        if pattern in title:
            return f"Blocked page title matched '{pattern}'"

    try:
        body_text = page.locator("body").inner_text(timeout=3000).lower()
    except Exception:
        return None

    for pattern in ACCESS_BLOCK_PATTERNS:
        if pattern in body_text[:2000]:
            return f"Blocked page content matched '{pattern}'"

    return None


def is_element_visible(
    page: Page,
    target: SelectorOrLocator,
    timeout_ms: int = 3000,
) -> bool:
    locator = resolve_locator(page, target).first
    try:
        locator.wait_for(state="visible", timeout=timeout_ms)
        return True
    except PlaywrightTimeoutError:
        return False


def safe_click(
    page: Page,
    target: SelectorOrLocator,
    logger: StructuredLogger,
    timeout_ms: int | None = None,
    description: str = "",
) -> None:
    locator = resolve_locator(page, target).first
    label = description or str(target)
    logger.debug("Clicking element", element=label)
    locator.wait_for(state="visible", timeout=timeout_ms)
    locator.scroll_into_view_if_needed(timeout=timeout_ms)
    locator.click(timeout=timeout_ms)


def safe_fill(
    page: Page,
    target: SelectorOrLocator,
    value: str,
    logger: StructuredLogger,
    timeout_ms: int | None = None,
    description: str = "",
) -> None:
    locator = resolve_locator(page, target).first
    label = description or str(target)
    logger.debug("Filling input element", element=label)
    locator.wait_for(state="visible", timeout=timeout_ms)
    locator.fill(value, timeout=timeout_ms)


def get_visible_text(
    page: Page,
    target: SelectorOrLocator,
    timeout_ms: int = 5000,
) -> str:
    locator = resolve_locator(page, target).first
    locator.wait_for(state="visible", timeout=timeout_ms)
    return locator.inner_text(timeout=timeout_ms).strip()
