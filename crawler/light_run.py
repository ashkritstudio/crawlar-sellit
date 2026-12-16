"""
BBK and CFP prices for Phone Club's live mobile sizes, over plain HTTP (no browser, ~10 minutes).

worker.py runs this before the Cashify crawl when LIGHT_SITES is set (e.g. "BBK,CFP"), for the
nightly check and for "Check prices now". One site failing never stops the other, or Cashify.
By hand:  python light_run.py --sites BBK,CFP [--brand Apple] [--model "iPhone 15"] [--dry-run]
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

from bson import ObjectId

from competitors.cashify_sitemap import CashifySitemap
from competitors.light_sites import LIGHT_SITES, Http, Offer, SiteBlocked, SiteChanged, SiteDown, pick
from config import load_config
from database.mongo_price_repo import MongoPriceRepository
from discovery.phoneclub_catalogue import load_phoneclub_catalogue
from logger import get_logger

# CFP's list of sizes is ~140 pages and rarely changes: kept for a week (prices never are).
LIST_DAYS = 7
MAX_ERRORS_IN_A_ROW = 8


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _cfp_offers(site: Any, db: Any, wanted: dict[str, set[str]]) -> dict[str, list[Offer]]:
    state = db["crawler_state"]
    saved = state.find_one({"_id": "offers:CFP"}) or {}
    brands = saved.get("brands") or {}
    at = saved.get("at")
    if at and at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    if not at or at < _now() - timedelta(days=LIST_DAYS):
        brands, at = {}, _now()
    missing = {b: m for b, m in wanted.items() if b not in brands}
    if missing:
        for brand, offers in site.offers(missing).items():
            if offers:
                brands[brand] = [[o.name, o.ram_gb, o.storage_gb, o.url] for o in offers]
        state.update_one({"_id": "offers:CFP"}, {"$set": {"brands": brands, "at": at}}, upsert=True)
    return {b: [Offer(*o) for o in brands.get(b, [])] for b in wanted}


def check_site(
    name: str,
    items: list[dict[str, Any]],
    repo: MongoPriceRepository,
    logger: Any,
    triggered_by: str = "manual",
    brand: Optional[str] = None,
    model: Optional[str] = None,
    http: Optional[Callable[..., str]] = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    site = LIGHT_SITES[name](http or Http())
    job_id, started = ObjectId(), _now()
    count = {"successful": 0, "failed": 0, "unavailable": 0}
    status, error = "COMPLETED", None
    if not dry_run:
        repo.ensure_competitor(name, site.homepage, "http")

    def save(item: dict[str, Any], outcome: str, price=None, url=None, why=None) -> None:
        if dry_run:
            print(f"{name} | {item['brand']} {item['model']} {item['storage']} | {price or outcome} | {why or ''}")
            return
        repo.save_latest_price(
            competitor=name, brand=item["brand"], model=item["model"], storage=item["storage"],
            status=outcome, upto_price=price, source_url=url, crawl_job_id=job_id, error_message=why,
        )

    try:
        wanted: dict[str, set[str]] = defaultdict(set)
        for i in items:
            wanted[i["brand"]].add(i["model"])
        offers = _cfp_offers(site, repo.db, wanted) if name == "CFP" and not dry_run else site.offers(wanted)
        in_a_row = 0
        for item in items:
            offer = pick(offers.get(item["brand"], []), item["brand"], item["model"], item["storageGb"], item["ramGb"])
            if not offer:
                count["unavailable"] += 1
                # Sites buy fewer phones than we do: only a size they used to price is worth a note.
                if dry_run or repo.get_previous_price(name, item["brand"], item["model"], item["storage"]):
                    save(item, "UNAVAILABLE", why=f"Not on {name} any more")
                continue
            try:
                price = site.price(offer)
                count["successful"] += 1
                in_a_row = 0
                save(item, "SUCCESS", price, offer.url)
            except SiteBlocked:
                raise
            except Exception as err:  # noqa: BLE001 - this size only; the last good price stays
                count["failed"] += 1
                in_a_row += 1
                save(item, "FAILED", url=offer.url, why=(str(err) or type(err).__name__)[:300])
                if in_a_row >= MAX_ERRORS_IN_A_ROW:
                    if isinstance(err, SiteDown):
                        raise
                    raise SiteChanged(f"{in_a_row} sizes in a row failed: {err}") from err
    except Exception as err:  # noqa: BLE001 - recorded on the job for the admin screen and alert
        status, error = "FAILED", (str(err) or type(err).__name__)[:300]
        logger.error(f"{name} price check failed", error=error)

    done = _now()
    result = {"competitor": name, "status": status, "totalPhones": len(items), **count, "errorMessage": error}
    if not dry_run:
        # Saved only when finished, so the Cashify worker never takes it for a run to resume.
        repo.crawl_jobs.insert_one({
            "_id": job_id, **result, "processedPhones": sum(count.values()), "triggeredBy": triggered_by,
            "triggerType": "SCHEDULED" if triggered_by == "nightly" else "MANUAL",
            "brandFilter": brand, "modelFilter": model, "createdAt": started, "startedAt": started, "completedAt": done,
        })
    logger.info(f"{name} price check finished", seconds=round((done - started).total_seconds()), **result)
    return result


def run(
    sites: list[str],
    repo: MongoPriceRepository,
    logger: Any,
    triggered_by: str = "manual",
    brand: Optional[str] = None,
    model: Optional[str] = None,
    collection: str = "sellmodels",
    dry_run: bool = False,
) -> list[dict[str, Any]]:
    # An empty Cashify sitemap: only our own models and sizes are needed here.
    items = load_phoneclub_catalogue(repo.db, CashifySitemap(), "", brand, collection, model)
    if not items:
        return []
    return [
        check_site(s, items, repo, logger, triggered_by, brand, model, dry_run=dry_run)
        for s in sites
    ]


def site_names(text: Optional[str]) -> list[str]:
    names = [s.strip().upper() for s in (text or "").split(",") if s.strip()]
    unknown = [n for n in names if n not in LIGHT_SITES]
    if unknown:
        raise ValueError(f"Unknown site(s) {', '.join(unknown)}; choose from {', '.join(LIGHT_SITES)}")
    return names


def main() -> int:
    parser = argparse.ArgumentParser(description="BBK / CFP prices for Phone Club's sizes")
    parser.add_argument("--sites", default="BBK,CFP")
    parser.add_argument("--brand")
    parser.add_argument("--model")
    parser.add_argument("--dry-run", action="store_true", help="print the prices, save nothing")
    args = parser.parse_args()
    config = load_config()
    logger = get_logger("light.crawler", log_dir=config.log_dir, level=config.log_level)
    repo = MongoPriceRepository(uri=config.mongodb_uri, db_name=config.mongodb_db_name, logger=logger)
    try:
        results = run(site_names(args.sites), repo, logger, "manual", args.brand, args.model,
                      config.phoneclub_models_collection, args.dry_run)
        return 0 if results and all(r["status"] == "COMPLETED" for r in results) else 1
    finally:
        repo.close()


if __name__ == "__main__":
    sys.exit(main())
