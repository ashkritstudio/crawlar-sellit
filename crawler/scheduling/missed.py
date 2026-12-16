"""Which sites the last night did not check properly (worker.py --missed-only, every morning)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any


def missed_sites(crawl_jobs: Any, sites: list[str], hours: int = 12) -> list[str]:
    """Sites with no good full nightly check in the last `hours`: none at all (server busy or off),
    failed, stopped part-way, or over 10% of the sizes it lists without a price."""
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    out = []
    for site in sites:
        job = crawl_jobs.find_one(
            {"competitor": site, "triggeredBy": "nightly", "brandFilter": None, "modelFilter": None, "createdAt": {"$gte": since}},
            sort=[("createdAt", -1)],
        )
        failed = (job or {}).get("failed") or 0
        listed = failed + ((job or {}).get("successful") or 0)
        if not job or job.get("status") != "COMPLETED" or failed > listed * 0.1:
            out.append(site)
    return out
