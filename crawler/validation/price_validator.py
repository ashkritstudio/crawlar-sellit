from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

_INR_AMOUNT_RE = re.compile(r"(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d{1,2})?)", re.IGNORECASE)
_RANGE_SEPARATOR_RE = re.compile(r"\d\s*[-–to]+\s*(?:₹|rs\.?|inr|\d)", re.IGNORECASE)


@dataclass(frozen=True)
class PriceValidationResult:
    valid: bool
    amount: Optional[int]
    currency: str
    raw_text: str
    reason: Optional[str] = None


def validate_upto_price(
    raw_text: str | None,
    min_price: int = 100,
    max_price: int = 500000,
) -> PriceValidationResult:
    """
    Validates and normalizes a Cashify Up To price string (e.g. '₹54,720' -> 54720 INR).
    Rejects missing, ambiguous (multiple/range), decimal-malformed, or out-of-bounds values.
    """
    cleaned = re.sub(r"\s+", " ", (raw_text or "").strip())
    if not cleaned:
        return PriceValidationResult(
            valid=False,
            amount=None,
            currency="INR",
            raw_text="",
            reason="Price text is empty",
        )

    if _RANGE_SEPARATOR_RE.search(cleaned):
        return PriceValidationResult(
            valid=False,
            amount=None,
            currency="INR",
            raw_text=cleaned,
            reason=f"Ambiguous price range detected: {cleaned!r}",
        )

    matches = _INR_AMOUNT_RE.findall(cleaned)
    if not matches:
        return PriceValidationResult(
            valid=False,
            amount=None,
            currency="INR",
            raw_text=cleaned,
            reason=f"No INR currency amount found in {cleaned!r}",
        )

    if len(matches) > 1:
        return PriceValidationResult(
            valid=False,
            amount=None,
            currency="INR",
            raw_text=cleaned,
            reason=f"Multiple ambiguous rupee amounts found in {cleaned!r}",
        )

    numeric_str = matches[0].replace(",", "")
    if "." in numeric_str:
        float_val = float(numeric_str)
        if not float_val.is_integer():
            return PriceValidationResult(
                valid=False,
                amount=None,
                currency="INR",
                raw_text=cleaned,
                reason=f"Unexpected non-integer INR price: {cleaned!r}",
            )
        amount = int(float_val)
    else:
        amount = int(numeric_str)

    if amount < min_price or amount > max_price:
        return PriceValidationResult(
            valid=False,
            amount=None,
            currency="INR",
            raw_text=cleaned,
            reason=f"Price {amount} INR outside valid phone bounds [{min_price}, {max_price}]",
        )

    return PriceValidationResult(
        valid=True,
        amount=amount,
        currency="INR",
        raw_text=cleaned,
        reason=None,
    )
