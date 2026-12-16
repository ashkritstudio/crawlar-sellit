"""
Cashify's "Get Upto" price over plain HTTP, without a browser.

Cashify sends the price inside the page itself:
    <div ...>Get Upto</div><span ...>₹33,740</span>
so one small request per size is enough. The page must be for the size we asked for; anything
unexpected raises SiteChanged, and the crawl runner opens that size in the browser instead.
"""

from __future__ import annotations

import html
import re
from typing import Any, Callable, Optional

from competitors.light_sites import Http, SiteChanged, clean_name, sizes_in
from validation.price_validator import validate_upto_price

BASE = "https://www.cashify.in"
_H1 = re.compile(r"<h1[^>]*>(.*?)</h1>", re.S | re.I)
_PRICE = re.compile(r">\s*(?:Get\s*)?Up\s*to\s*</div>\s*<span[^>]*>\s*((?:₹|&#8377;|&#x20b9;)[^<]*)</span>", re.I)


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


class CashifyPages:
    def __init__(self, get: Optional[Callable[..., str]] = None) -> None:
        self.get = get or Http()

    def price(self, item: dict[str, Any]) -> int:
        page = self.get(f"{BASE}{item['pageHref']}")
        self._check_phone(page, item)
        shown = {_text(p) for p in _PRICE.findall(page)}
        if len(shown) != 1:
            raise SiteChanged("several prices on its page" if shown else "its page has no “Get Upto” price")
        result = validate_upto_price(shown.pop())
        if not result.valid or result.amount is None:
            raise SiteChanged(result.reason or "the price could not be read")
        return result.amount

    @staticmethod
    def _check_phone(page: str, item: dict[str, Any]) -> None:
        found = _H1.search(page)
        title = re.sub(r"^sell\s+(?:your\s+)?(?:old|used)?\s*", "", _text(found.group(1)) if found else "", flags=re.I)
        ram, storage = sizes_in(title)
        brand = item["brand"]
        if (
            clean_name(brand, title)[0] != clean_name(brand, item["model"])[0]
            or storage != item["storageGb"]
            or (brand.strip().lower() != "apple" and ram and item.get("ramGb") and ram != item["ramGb"])
        ):
            raise SiteChanged(f"its page is for another phone or size ({title[:80] or 'no title'})")
