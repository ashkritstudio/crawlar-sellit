from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError

from browser.page_helpers import capture_screenshot, detect_access_block, wait_for_page_ready
from config import CrawlerConfig
from logger import StructuredLogger
from validation.price_validator import validate_upto_price
from validation.question_detector import detect_extra_question


def _iso_utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class CashifyPriceExtractor:
    """
    Extracts and validates ONLY the visible 'Get Upto' / 'Up To' price on Cashify
    after Brand -> Model -> Storage selection, strictly enforcing EXTRA_QUESTION_STOPPED.
    """

    UPTO_LABEL_LOCATOR = 'main >> text=/^\\s*(?:get\\s*)?up\\s*to\\s*$/i'

    def __init__(self, config: CrawlerConfig, logger: StructuredLogger) -> None:
        self.config = config
        self.logger = logger

    def _wait_for_price_or_question(self, page: Page) -> None:
        wait_for_page_ready(page, timeout_ms=self.config.nav_timeout_ms, logger=self.logger)
        try:
            page.locator(self.UPTO_LABEL_LOCATOR).locator("visible=true").first.wait_for(
                state="visible",
                timeout=min(self.config.action_timeout_ms, 8000),
            )
        except PlaywrightTimeoutError:
            self.logger.debug(
                "Up To label did not appear within wait window; inspecting DOM state",
                url=page.url,
            )

    def _locate_upto_price_candidates(self, page: Page) -> list[dict[str, str]]:
        """
        Locates visible price values directly paired with the verified 'Get Upto' / 'Up To'
        label inside <main>, avoiding arbitrary rupee numbers elsewhere on the page.
        """
        return page.evaluate(
            """() => {
              const isVisible = (el) => {
                if (!el) return false;
                const rect = el.getBoundingClientRect();
                if (rect.width <= 0 || rect.height <= 0) return false;
                const style = getComputedStyle(el);
                return style.visibility !== 'hidden' && style.display !== 'none';
              };

              const root = document.querySelector('main') || document.body;
              if (!root) return [];

              const labelRegex = /^(?:get\\s*)?up\\s*to$/i;
              const results = [];
              const seenBoxes = new Set();

              for (const el of root.querySelectorAll('div, span, p, label')) {
                if (!isVisible(el)) continue;
                const txt = (el.innerText || '').trim().replace(/\\s+/g, ' ');
                if (!labelRegex.test(txt)) continue;

                // Cashify verified DOM places <div ...>Get Upto</div> and <span ...>₹54,720</span>
                // inside the same immediate parent container.
                const container = el.parentElement;
                if (!container || !isVisible(container) || seenBoxes.has(container)) continue;
                seenBoxes.add(container);

                const priceTexts = [];
                for (const child of container.children) {
                  if (child === el || !isVisible(child)) continue;
                  const cText = (child.innerText || '').trim().replace(/\\s+/g, ' ');
                  if (cText && /(?:₹|rs\\.?|inr)/i.test(cText)) {
                    priceTexts.push(cText);
                  }
                }

                results.push({
                  labelText: txt,
                  containerText: (container.innerText || '').trim().replace(/\\s+/g, ' '),
                  priceText: priceTexts.join(' ').trim(),
                });
              }

              return results;
            }"""
        )

    def _capture_diagnostic(self, page: Page, label: str) -> str | None:
        try:
            path = capture_screenshot(
                page=page,
                label=label,
                screenshot_dir=self.config.screenshot_dir,
                logger=self.logger,
            )
            return str(path)
        except Exception as err:
            self.logger.warning("Failed to capture extraction diagnostic screenshot", error=str(err))
            return None

    def extract(
        self,
        page: Page,
        brand: str,
        model: str,
        storage: str,
        competitor: str = "Cashify",
    ) -> dict[str, Any]:
        checked_at = _iso_utc_now()
        source_url = page.url

        # 1. Wait for selected phone page / price screen
        self._wait_for_price_or_question(page)
        source_url = page.url

        # 2. Check access blocks first (do not bypass)
        block_reason = detect_access_block(page)
        if block_reason:
            screenshot = self._capture_diagnostic(page, f"blocked_{brand}_{model}_{storage}")
            self.logger.warning(
                "Access block encountered on price screen",
                brand=brand,
                model=model,
                storage=storage,
                reason=block_reason,
                screenshot_path=screenshot,
            )
            return {
                "competitor": competitor,
                "brand": brand,
                "model": model,
                "storage": storage,
                "uptoPrice": None,
                "currency": "INR",
                "status": "SKIPPED_BLOCKED",
                "reason": block_reason,
                "sourceUrl": source_url,
                "checkedAt": checked_at,
            }

        # 3. Check strictly whether an additional condition/diagnostic question has appeared
        question_check = detect_extra_question(page)
        if question_check.detected:
            screenshot = self._capture_diagnostic(
                page, f"extra_question_{brand}_{model}_{storage}"
            )
            self.logger.warning(
                "Extra condition question detected; stopping product scan immediately",
                brand=brand,
                model=model,
                storage=storage,
                status="EXTRA_QUESTION_STOPPED",
                reason=question_check.reason,
                matched_signals=question_check.matched_signals,
                screenshot_path=screenshot,
                source_url=source_url,
            )
            return {
                "competitor": competitor,
                "brand": brand,
                "model": model,
                "storage": storage,
                "uptoPrice": None,
                "currency": "INR",
                "status": "EXTRA_QUESTION_STOPPED",
                "reason": question_check.reason,
                "matchedSignals": question_check.matched_signals,
                "sourceUrl": source_url,
                "checkedAt": checked_at,
            }

        # 4. Locate exact verified Up To price element inside <main>
        candidates = self._locate_upto_price_candidates(page)
        valid_candidates = [c for c in candidates if c.get("priceText")]

        if not valid_candidates:
            screenshot = self._capture_diagnostic(
                page, f"missing_upto_price_{brand}_{model}_{storage}"
            )
            self.logger.error(
                "Verified Up To price element not found",
                brand=brand,
                model=model,
                storage=storage,
                candidates=candidates,
                screenshot_path=screenshot,
                source_url=source_url,
            )
            return {
                "competitor": competitor,
                "brand": brand,
                "model": model,
                "storage": storage,
                "uptoPrice": None,
                "currency": "INR",
                "status": "FAILED",
                "reason": "Verified 'Get Upto' price element was not found on the page.",
                "sourceUrl": source_url,
                "checkedAt": checked_at,
            }

        if len(valid_candidates) > 1:
            unique_texts = {re.sub(r"\s+", " ", c["priceText"]) for c in valid_candidates}
            if len(unique_texts) > 1:
                screenshot = self._capture_diagnostic(
                    page, f"ambiguous_upto_price_{brand}_{model}_{storage}"
                )
                self.logger.error(
                    "Multiple conflicting Up To price elements found; rejecting",
                    brand=brand,
                    model=model,
                    storage=storage,
                    candidates=valid_candidates,
                    screenshot_path=screenshot,
                    source_url=source_url,
                )
                return {
                    "competitor": competitor,
                    "brand": brand,
                    "model": model,
                    "storage": storage,
                    "uptoPrice": None,
                    "currency": "INR",
                    "status": "FAILED",
                    "reason": f"Ambiguous multiple Up To prices found: {sorted(unique_texts)}",
                    "sourceUrl": source_url,
                    "checkedAt": checked_at,
                }

        raw_price_text = valid_candidates[0]["priceText"]

        # 5 & 6. Normalize and validate numeric INR amount
        validation = validate_upto_price(raw_price_text)
        if not validation.valid or validation.amount is None:
            screenshot = self._capture_diagnostic(
                page, f"invalid_upto_price_{brand}_{model}_{storage}"
            )
            self.logger.error(
                "Up To price failed validation",
                brand=brand,
                model=model,
                storage=storage,
                raw_price_text=raw_price_text,
                reason=validation.reason,
                screenshot_path=screenshot,
                source_url=source_url,
            )
            return {
                "competitor": competitor,
                "brand": brand,
                "model": model,
                "storage": storage,
                "uptoPrice": None,
                "currency": "INR",
                "status": "FAILED",
                "reason": validation.reason,
                "sourceUrl": source_url,
                "checkedAt": checked_at,
            }

        # 7. Return verified structured result
        result = {
            "competitor": competitor,
            "brand": brand,
            "model": model,
            "storage": storage,
            "uptoPrice": validation.amount,
            "currency": validation.currency,
            "status": "SUCCESS",
            "sourceUrl": source_url,
            "checkedAt": checked_at,
        }
        self.logger.info("Extracted verified Cashify Up To price", **result)
        return result
