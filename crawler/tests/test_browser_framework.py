from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

CRAWLER_ROOT = Path(__file__).resolve().parent.parent
if str(CRAWLER_ROOT) not in sys.path:
    sys.path.insert(0, str(CRAWLER_ROOT))

from browser.browser_manager import BrowserSession  # noqa: E402
from browser.page_helpers import (  # noqa: E402
    capture_screenshot,
    detect_access_block,
    get_visible_text,
    is_element_visible,
    safe_click,
    safe_fill,
)
from config import CrawlerConfig, load_config  # noqa: E402
from logger import get_logger  # noqa: E402


def _make_test_config(tmp_path: Path, headless: bool = True) -> CrawlerConfig:
    return CrawlerConfig(
        competitor_name="Cashify",
        competitor_url="https://www.cashify.in/",
        mongodb_uri=None,
        mongodb_db_name="sellit_test",
        sqlite_fallback_path=tmp_path / "catalogue.db",
        headless=headless,
        slow_mo_ms=0,
        viewport_width=1280,
        viewport_height=800,
        nav_timeout_ms=15000,
        action_timeout_ms=5000,
        action_delay_min_ms=0,
        action_delay_max_ms=0,
        enable_tracing=True,
        screenshot_on_error=True,
        screenshot_dir=tmp_path / "screenshots",
        trace_dir=tmp_path / "traces",
        log_dir=tmp_path / "logs",
        log_level="INFO",
    )


def test_load_config_defaults(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("COMPETITOR_URL", "https://www.cashify.in/")
    monkeypatch.setenv("HEADLESS", "false")
    monkeypatch.setenv("NAV_TIMEOUT_MS", "25000")
    monkeypatch.setenv("SCREENSHOT_DIR", str(tmp_path / "shots"))
    monkeypatch.setenv("TRACE_DIR", str(tmp_path / "traces"))
    monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))

    cfg = load_config()
    assert cfg.competitor_url == "https://www.cashify.in/"
    assert cfg.headless is False
    assert cfg.nav_timeout_ms == 25000
    assert cfg.screenshot_dir.exists()
    assert cfg.trace_dir.exists()
    assert cfg.log_dir.exists()


def test_structured_json_logger_writes_log_file(tmp_path: Path) -> None:
    log_dir = tmp_path / "logs"
    logger = get_logger("test.logger", log_dir=log_dir, level="INFO")
    logger.info("Test message", step="smoke", count=1)

    log_file = log_dir / "crawler.log"
    assert log_file.exists()
    lines = log_file.read_text(encoding="utf-8").strip().splitlines()
    payload = json.loads(lines[-1])
    assert payload["level"] == "INFO"
    assert payload["message"] == "Test message"
    assert payload["context"] == {"step": "smoke", "count": 1}


def test_browser_session_helpers_trace_and_error_screenshot(tmp_path: Path) -> None:
    cfg = _make_test_config(tmp_path, headless=True)
    logger = get_logger("test.browser", log_dir=cfg.log_dir, level="INFO")

    # 1. Verify normal session: page helpers, screenshot, and trace generation
    with BrowserSession(config=cfg, logger=logger, session_name="unit_ok") as page:
        page.set_content(
            """
            <html>
              <head><title>Cashify Mock</title></head>
              <body>
                <h1>Sell Old Mobile Phone</h1>
                <input id="search" type="text" />
                <button id="go" onclick="document.getElementById('out').innerText='Clicked'">Go</button>
                <div id="out"></div>
              </body>
            </html>
            """
        )
        assert is_element_visible(page, "h1")
        safe_fill(page, "#search", "iPhone 14", logger=logger)
        safe_click(page, "#go", logger=logger)
        assert get_visible_text(page, "#out") == "Clicked"
        assert detect_access_block(page) is None

        shot = capture_screenshot(page, "unit_page", cfg.screenshot_dir, logger=logger)
        assert shot.exists()

    traces = list(cfg.trace_dir.glob("unit_ok_trace_*.zip"))
    assert len(traces) == 1

    # 2. Verify error screenshot & safe shutdown on exception
    with pytest.raises(RuntimeError, match="boom"):
        with BrowserSession(config=cfg, logger=logger, session_name="unit_err") as page:
            page.set_content("<html><body><p>Error State</p></body></html>")
            raise RuntimeError("boom")

    err_shots = list(cfg.screenshot_dir.glob("unit_err_error_*.png"))
    err_traces = list(cfg.trace_dir.glob("unit_err_error_*.zip"))
    assert len(err_shots) == 1
    assert len(err_traces) == 1
