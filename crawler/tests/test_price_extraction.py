from __future__ import annotations

import sys
from pathlib import Path

import pytest

CRAWLER_ROOT = Path(__file__).resolve().parent.parent
if str(CRAWLER_ROOT) not in sys.path:
    sys.path.insert(0, str(CRAWLER_ROOT))

from browser.browser_manager import BrowserSession  # noqa: E402
from config import CrawlerConfig  # noqa: E402
from extraction.price_extractor import CashifyPriceExtractor  # noqa: E402
from logger import get_logger  # noqa: E402
from validation.price_validator import validate_upto_price  # noqa: E402
from validation.question_detector import analyze_dom_snapshot, detect_extra_question  # noqa: E402


def _make_cfg(tmp_path: Path) -> CrawlerConfig:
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
        screenshot_on_error=True,
        screenshot_dir=tmp_path / "screenshots",
        trace_dir=tmp_path / "traces",
        log_dir=tmp_path / "logs",
        log_level="INFO",
    )


def test_price_validator_accepts_valid_inr_and_rejects_malformed() -> None:
    ok = validate_upto_price("₹54,720")
    assert ok.valid is True
    assert ok.amount == 54720
    assert ok.currency == "INR"

    ok_rs = validate_upto_price("Rs. 25,330")
    assert ok_rs.valid is True
    assert ok_rs.amount == 25330

    assert validate_upto_price("").valid is False
    assert validate_upto_price("₹10,000 - ₹20,000").valid is False
    assert validate_upto_price("₹10,000 ₹20,000").valid is False
    assert validate_upto_price("₹0").valid is False
    assert validate_upto_price("₹999,999").valid is False
    assert validate_upto_price("54720").valid is False


@pytest.mark.parametrize(
    "prompt",
    [
        "Select your device condition",
        "Is there any scratch or crack on the screen?",
        "How is the display quality?",
        "What is the battery health percentage?",
        "Are there any functionality issues with camera or speaker?",
        "Do you have a valid bill or invoice?",
        "Is your phone under warranty?",
        "Any physical damage or repair history?",
    ],
)
def test_question_detector_catches_all_strict_stop_categories(prompt: str) -> None:
    snapshot = {
        "radioCount": 0,
        "checkboxCount": 0,
        "yesNoButtons": ["yes", "no"],
        "promptTexts": [prompt],
    }
    res = analyze_dom_snapshot(snapshot)
    assert res.detected is True
    assert len(res.matched_signals) > 0


def test_extractor_extracts_verified_upto_price_and_ignores_other_rupee_values(
    tmp_path: Path,
) -> None:
    cfg = _make_cfg(tmp_path)
    logger = get_logger("test.extractor", log_dir=cfg.log_dir)
    extractor = CashifyPriceExtractor(config=cfg, logger=logger)

    with BrowserSession(config=cfg, logger=logger, session_name="extract_ok") as page:
        page.set_content(
            """
            <html>
              <body>
                <header><a>Sell Phone</a></header>
                <main>
                  <h1>Sell Old Apple iPhone 16 (8 GB/256 GB)</h1>
                  <div class="flex flex-col">
                    <div class="inherit body4 mb-2">Get Upto</div>
                    <span class="display5 text-error">₹54,720</span>
                  </div>
                  <button>Get Exact Value</button>
                  <section>
                    <p>Buy Refurbished Phone from ₹99,999</p>
                  </section>
                </main>
                <footer>
                  <a href="/warranty-policy">Warranty Policy</a>
                </footer>
              </body>
            </html>
            """
        )
        assert detect_extra_question(page).detected is False
        result = extractor.extract(
            page=page,
            brand="Apple",
            model="iPhone 16",
            storage="256GB",
        )

    assert result["status"] == "SUCCESS"
    assert result["uptoPrice"] == 54720
    assert result["currency"] == "INR"
    assert result["brand"] == "Apple"
    assert result["model"] == "iPhone 16"
    assert result["storage"] == "256GB"


def test_extractor_stops_immediately_on_extra_question_and_captures_screenshot(
    tmp_path: Path,
) -> None:
    cfg = _make_cfg(tmp_path)
    logger = get_logger("test.extractor_stop", log_dir=cfg.log_dir)
    extractor = CashifyPriceExtractor(config=cfg, logger=logger)

    with BrowserSession(config=cfg, logger=logger, session_name="extract_stop") as page:
        page.set_content(
            """
            <html>
              <body>
                <main>
                  <h1>Tell us more about your device</h1>
                  <p>Does the screen have any scratches or dead pixels?</p>
                  <button>Yes</button>
                  <button>No</button>
                  <div>Get Upto</div><span>₹54,720</span>
                </main>
              </body>
            </html>
            """
        )
        result = extractor.extract(
            page=page,
            brand="Apple",
            model="iPhone 16",
            storage="256GB",
        )

    assert result["status"] == "EXTRA_QUESTION_STOPPED"
    assert result["uptoPrice"] is None
    assert len(list(cfg.screenshot_dir.glob("extra_question_*.png"))) == 1


def test_extractor_rejects_page_without_upto_label_even_if_rupee_present(
    tmp_path: Path,
) -> None:
    cfg = _make_cfg(tmp_path)
    logger = get_logger("test.extractor_missing", log_dir=cfg.log_dir)
    extractor = CashifyPriceExtractor(config=cfg, logger=logger)

    with BrowserSession(config=cfg, logger=logger, session_name="extract_missing") as page:
        page.set_content(
            """
            <html>
              <body>
                <main>
                  <h1>Apple iPhone 16</h1>
                  <p>Refurbished price ₹48,000</p>
                </main>
              </body>
            </html>
            """
        )
        result = extractor.extract(
            page=page,
            brand="Apple",
            model="iPhone 16",
            storage="256GB",
        )

    assert result["status"] == "FAILED"
    assert result["uptoPrice"] is None
    assert len(list(cfg.screenshot_dir.glob("missing_upto_price_*.png"))) == 1
