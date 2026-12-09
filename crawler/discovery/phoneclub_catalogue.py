"""
Phone Club's own buy-back list as the crawl list.

Reads the live mobile models and sizes from Phone Club's sell database (collection
`sellmodels`, the same database the crawler saves `competitor_prices` into) and finds each
size's page on Cashify through the sitemap. Prices are saved under Phone Club's own
brand / model / size names, so the Sell it admin's "Competitor prices" matches them exactly.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from competitors.cashify_sitemap import CashifySitemap, to_gb

_CAPACITY = re.compile(r"(\d+(?:\.\d+)?)\s*(tb|gb|mb)", re.I)


def capacities(text: Optional[str]) -> list[float]:
    return [to_gb(n, u) for n, u in _CAPACITY.findall(text or "")]


def size_of(ram: Optional[str], storage: Optional[str]) -> tuple[Optional[float], Optional[float]]:
    """('4GB', '128GB') -> (4, 128); (None, '4 GB/128 GB') -> (4, 128); (None, '1 TB') -> (None, 1024)."""
    all_sizes = capacities(storage)
    ram_sizes = capacities(ram)
    storage_gb = max(all_sizes) if all_sizes else None
    ram_gb = ram_sizes[0] if ram_sizes else (min(all_sizes) if len(all_sizes) > 1 else None)
    return ram_gb, storage_gb


def size_label(ram: Optional[str], storage: Optional[str]) -> str:
    return " / ".join(x.strip() for x in (ram, storage) if x and x.strip())


def load_phoneclub_catalogue(
    db: Any,
    sitemap: CashifySitemap,
    competitor: str,
    brand_filter: Optional[str] = None,
    collection: str = "sellmodels",
    model_filter: Optional[str] = None,
) -> list[dict[str, Any]]:
    query: dict[str, Any] = {"isActive": {"$ne": False}, "deviceType": "mobile"}
    if brand_filter:
        query["brand"] = re.compile(f"^{re.escape(brand_filter.strip())}$", re.I)
    # One model only ("Check prices now" for a single phone in Sell it admin).
    if model_filter:
        query["name"] = re.compile(f"^{re.escape(model_filter.strip())}$", re.I)

    items: list[dict[str, Any]] = []
    models = db[collection].find(query, {"brand": 1, "name": 1, "variants": 1}).sort(
        [("brand", 1), ("name", 1)]
    )
    for model in models:
        for variant in model.get("variants") or []:
            if variant.get("isActive") is False:
                continue
            ram_gb, storage_gb = size_of(variant.get("ram"), variant.get("storage"))
            if not storage_gb:
                continue
            found = sitemap.resolve(model["brand"], model["name"], storage_gb, ram_gb)
            label = size_label(variant.get("ram"), variant.get("storage"))
            items.append(
                {
                    "variantKey": f"phoneclub:{model['_id']}:{variant['_id']}",
                    "competitor": competitor,
                    "brand": model["brand"],
                    "model": model["name"],
                    "storage": label,
                    "ramGb": ram_gb,
                    "storageGb": storage_gb,
                    # On a model page the size card reads like "8 GB/128 GB" or "128 GB".
                    "rawVariantLabel": variant.get("storage") or label,
                    "pageKind": found.kind if found else None,
                    "pageHref": found.href if found else None,
                    "note": found.note if found else "Not on Cashify",
                    "active": True,
                }
            )
    return items
