from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Sequence

from playwright.sync_api import Page

# Strict stop-condition keyword groups (checked inside <main> and modal dialogs only,
# explicitly excluding <footer> / <header> / <nav> links such as "Warranty Policy").
CONDITION_KEYWORDS: tuple[str, ...] = (
    "device condition",
    "phone condition",
    "physical condition",
    "overall condition",
    "select condition",
    "tell us about your device",
    "answer a few questions",
    "screen condition",
    "display condition",
    "cracked screen",
    "broken screen",
    "dead pixel",
    "touchscreen",
    "touch screen",
    "discoloration",
    "spot on screen",
    "lines on screen",
    "battery health",
    "battery backup",
    "swollen battery",
    "functionality",
    "functional issues",
    "does your device",
    "is your device",
    "are there any",
    "switch on",
    "power on",
    "valid bill",
    "original bill",
    "gst bill",
    "invoice",
    "bill available",
    "under warranty",
    "warranty available",
    "warranty left",
    "age of your device",
    "how old is",
    "physical damage",
    "liquid damage",
    "water damage",
    "dent",
    "repaired",
    "screen replaced",
    "accessories available",
)

# Standalone topic words that indicate a condition questionnaire when paired with
# interactive inputs (radio/checkbox/Yes-No buttons) or question sentences ending in '?'.
INTERACTIVE_TOPIC_WORDS: tuple[str, ...] = (
    "condition",
    "display",
    "screen",
    "battery",
    "functionality",
    "bill",
    "invoice",
    "warranty",
    "damage",
    "repair",
    "scratch",
    "scratches",
    "camera",
    "speaker",
    "fingerprint",
    "face id",
)

_QUESTION_SENTENCE_RE = re.compile(r"[^.!?\n]{8,180}\?")


@dataclass(frozen=True)
class QuestionDetectionResult:
    detected: bool
    reason: str | None = None
    matched_signals: list[str] = field(default_factory=list)


def _extract_relevant_dom_snapshot(page: Page) -> dict:
    """
    Extracts visible text, interactive form controls, and question-like headings
    exclusively from <main> (excluding header/nav/footer) and open modal dialogs.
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

          const roots = [];
          const mainEl = document.querySelector('main');
          if (mainEl && isVisible(mainEl)) {
            roots.push(mainEl);
          }
          for (const dlg of document.querySelectorAll('[role="dialog"], [aria-modal="true"]')) {
            if (isVisible(dlg)) roots.push(dlg);
          }
          if (roots.length === 0 && document.body) {
            roots.push(document.body);
          }

          const ignoredTags = new Set(['HEADER', 'FOOTER', 'NAV', 'SCRIPT', 'STYLE']);
          const isInsideIgnored = (el) => {
            let cur = el;
            while (cur && cur !== document.body) {
              if (ignoredTags.has(cur.tagName)) return true;
              cur = cur.parentElement;
            }
            return false;
          };

          const promptTexts = [];
          const yesNoButtons = [];
          let radioCount = 0;
          let checkboxCount = 0;

          for (const root of roots) {
            for (const input of root.querySelectorAll('input[type="radio"], input[type="checkbox"]')) {
              if (!isInsideIgnored(input) && isVisible(input)) {
                if (input.type === 'radio') radioCount += 1;
                if (input.type === 'checkbox') checkboxCount += 1;
              }
            }

            for (const btn of root.querySelectorAll('button, [role="button"], label')) {
              if (isInsideIgnored(btn) || !isVisible(btn)) continue;
              const txt = (btn.innerText || '').trim().replace(/\\s+/g, ' ');
              if (/^(yes|no)$/i.test(txt)) {
                yesNoButtons.push(txt.toLowerCase());
              }
            }

            for (const el of root.querySelectorAll('h1, h2, h3, h4, p, label, legend, span, div')) {
              if (isInsideIgnored(el) || !isVisible(el)) continue;
              if (el.children.length > 2) continue;
              const txt = (el.innerText || '').trim().replace(/\\s+/g, ' ');
              if (txt && txt.length <= 220) {
                promptTexts.push(txt);
              }
            }
          }

          return {
            radioCount,
            checkboxCount,
            yesNoButtons: Array.from(new Set(yesNoButtons)),
            promptTexts: Array.from(new Set(promptTexts)),
          };
        }"""
    )


def analyze_dom_snapshot(snapshot: dict) -> QuestionDetectionResult:
    """Pure analyzer function (unit-testable without a browser) for extra condition questions."""
    prompt_texts: Sequence[str] = snapshot.get("promptTexts") or []
    radio_count: int = int(snapshot.get("radioCount") or 0)
    checkbox_count: int = int(snapshot.get("checkboxCount") or 0)
    yes_no_buttons: set[str] = set(snapshot.get("yesNoButtons") or [])

    has_yes_no_pair = "yes" in yes_no_buttons and "no" in yes_no_buttons
    has_interactive_form = radio_count > 0 or checkbox_count > 0 or has_yes_no_pair

    signals: list[str] = []
    combined_lower = "\n".join(prompt_texts).lower()

    # 1. Explicit condition/questionnaire phrase match
    for phrase in CONDITION_KEYWORDS:
        if phrase in combined_lower:
            signals.append(f"phrase:{phrase}")

    # 2. Question sentences ('...?') referencing device condition/parts/bill/warranty
    for line in prompt_texts:
        if _QUESTION_SENTENCE_RE.search(line):
            line_lower = line.lower()
            for topic in INTERACTIVE_TOPIC_WORDS:
                if re.search(rf"\b{re.escape(topic)}\b", line_lower):
                    signals.append(f"question:{topic}")

    # 3. Interactive form controls (radios/checkboxes/Yes-No buttons) paired with condition topics
    if has_interactive_form:
        if has_yes_no_pair:
            signals.append("controls:yes_no_buttons")
        if radio_count > 0:
            signals.append(f"controls:radio({radio_count})")
        if checkbox_count > 0:
            signals.append(f"controls:checkbox({checkbox_count})")

        for topic in INTERACTIVE_TOPIC_WORDS:
            if re.search(rf"\b{re.escape(topic)}\b", combined_lower):
                signals.append(f"interactive_topic:{topic}")

    # Deduplicate preserving order
    unique_signals = list(dict.fromkeys(signals))

    # Trigger EXTRA_QUESTION_STOPPED if explicit phrase/question found OR interactive form controls appear
    if unique_signals and (
        any(s.startswith(("phrase:", "question:", "interactive_topic:")) for s in unique_signals)
        or has_yes_no_pair
        or radio_count > 0
    ):
        return QuestionDetectionResult(
            detected=True,
            reason="Condition or diagnostic question detected after storage selection",
            matched_signals=unique_signals,
        )

    return QuestionDetectionResult(detected=False, reason=None, matched_signals=[])


def detect_extra_question(page: Page) -> QuestionDetectionResult:
    """Inspects live Playwright DOM to detect any post-storage condition/extra questions."""
    snapshot = _extract_relevant_dom_snapshot(page)
    return analyze_dom_snapshot(snapshot)
