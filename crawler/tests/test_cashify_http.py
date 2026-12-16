from __future__ import annotations

import dataclasses
import io
import urllib.error
from datetime import datetime, timedelta, timezone

import mongomock
import pytest

import scheduling.crawl_runner as crawl_runner
from competitors.cashify_http import CashifyPages
from competitors.light_sites import Http, SiteBlocked, SiteChanged, SiteDown
from config import load_config
from database.mongo_price_repo import MongoPriceRepository
from logger import get_logger
from scheduling.crawl_runner import CashifyCrawlRunner
from scheduling.job_coordinator import MongoJobCoordinator
from scheduling.missed import missed_sites


def page(title="Samsung Galaxy S24 5G (8 GB/128 GB)", price="₹33,740"):
    return f'<h1 class="x">Sell Old {title}</h1><div><div class="b">Get Upto</div><span class="r">{price}</span></div><p>₹99,999</p>'


def item(model="Galaxy S24", storage=128.0, n=1, brand="Samsung", ram=8.0, kind="size"):
    return {"variantKey": f"k{n}", "brand": brand, "model": model, "storage": f"{storage:.0f}GB", "ramGb": ram,
            "storageGb": storage, "pageKind": kind, "pageHref": f"/p/{n}", "rawVariantLabel": ""}


def test_reads_only_the_right_phones_price():
    assert CashifyPages(lambda url: page()).price(item()) == 33740
    redmi = page("Xiaomi Redmi Note 13 Pro 5G (8 GB/256 GB)")
    assert CashifyPages(lambda url: redmi).price(item("Redmi Note 13 Pro", 256.0, brand="Redmi")) == 33740
    wrong = [page("Samsung Galaxy S24 FE 5G (8 GB/128 GB)"), page("Samsung Galaxy S24 5G (8 GB/256 GB)"),
             page("Samsung Galaxy S24 5G (12 GB/128 GB)"), page(price="Coming soon"), page() + page(price="₹1,000"), "<html></html>"]
    for bad in wrong:
        with pytest.raises(SiteChanged):
            CashifyPages(lambda url: bad).price(item())


class Opener:
    def __init__(self, answer):
        self.answer, self.calls = answer, 0

    def open(self, req, timeout):
        self.calls += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return io.BytesIO(self.answer.encode())


@pytest.mark.parametrize("answer,error,calls", [
    ("/n<h1>Website is down.</h1>", SiteDown, 2),
    (urllib.error.HTTPError("u", 503, "x", None, None), SiteDown, 2),
    (urllib.error.URLError("no route"), SiteDown, 2),
    (urllib.error.HTTPError("u", 403, "x", None, None), SiteBlocked, 1),
])
def test_a_down_site_is_called_down(answer, error, calls):
    http = Http(sleep=lambda s: None)
    http._opener = Opener(answer)
    with pytest.raises(error):
        http("https://x.test/")
    assert http._opener.calls == calls
    http._opener = Opener("<p>normal page</p>")
    assert http("https://x.test/") == "<p>normal page</p>"


class Site:
    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def price(self, i):
        self.asked.append(i["variantKey"])
        got = self.answer(i)
        if isinstance(got, Exception):
            raise got
        return got


def crawl(tmp_path, monkeypatch, items, answer, **config):
    logger = get_logger("http-test", tmp_path, "CRITICAL")
    repo = MongoPriceRepository(None, "sell", logger, client=mongomock.MongoClient())
    coord = MongoJobCoordinator(repo, logger)
    cfg = dataclasses.replace(load_config(), cashify_http=True, min_free_memory_mb=0, **config)
    runner = CashifyCrawlRunner(cfg, logger, repo, coord, catalogue_loader=lambda c, b: items)
    runner._cashify_pages = Site(answer)
    browser = []

    def batch(job_id, competitor, sizes, last_try, again, total):
        browser.extend(i["variantKey"] for i in sizes)

    monkeypatch.setattr(runner, "_direct_batch", batch)
    job_id, _ = coord.enqueue_manual_job("Cashify", triggered_by="nightly")
    outcome = runner.run_job(coord.claim_next_job("Cashify"))
    return outcome, browser, repo, repo.crawl_jobs.find_one({"_id": job_id}), runner._cashify_pages


def test_prices_without_a_browser_and_the_rest_in_it(tmp_path, monkeypatch):
    items = [item(n=1), item(n=2), item(n=3, kind="model")]
    items[1]["storage"] = "256GB"
    outcome, browser, repo, job, _ = crawl(tmp_path, monkeypatch, items, lambda i: 33740 if i["variantKey"] == "k1" else SiteChanged("x"))
    assert outcome == "COMPLETED" and sorted(browser) == ["k2", "k3"] and job["successful"] == 1
    row = repo.competitor_prices.find_one()
    assert (row["uptoPrice"], row["status"], row["sourceUrl"]) == (33740, "SUCCESS", "https://www.cashify.in/p/1")


def many(n=20):
    return [{**item(n=i), "storage": f"{i}GB"} for i in range(n)]


def test_changed_pages_go_to_the_browser(tmp_path, monkeypatch):
    outcome, browser, _, _, site = crawl(tmp_path, monkeypatch, many(), lambda i: SiteChanged("x"))
    assert outcome == "COMPLETED" and len(browser) == len(set(browser)) == 20 and len(site.asked) == 8


def test_down_or_refusing_site_stops_without_a_browser(tmp_path, monkeypatch):
    outcome, browser, _, job, _ = crawl(tmp_path, monkeypatch, many(), lambda i: SiteDown("x"))
    assert outcome == "FAILED" and not browser and job["errorMessage"] == "its website is down"
    outcome, browser, _, job, site = crawl(tmp_path, monkeypatch, many(), lambda i: SiteBlocked("403"))
    assert outcome == "ABORTED_BLOCKED" and not browser and len(site.asked) == 1


def test_no_browser_when_memory_is_short(tmp_path, monkeypatch):
    monkeypatch.setattr(crawl_runner, "available_memory_mb", lambda: 300)
    answer = lambda i: 500 if i["variantKey"] == "k1" else SiteChanged("x")  # noqa: E731
    outcome, browser, _, job, _ = crawl(tmp_path, monkeypatch, many(3), answer, min_browser_memory_mb=350)
    assert outcome == "INTERRUPTED_FOR_RESUME" and not browser and job["successful"] == 1


def test_the_morning_checks_only_what_the_night_missed():
    jobs = mongomock.MongoClient().db.crawl_jobs
    at = lambda h: datetime.now(timezone.utc) - timedelta(hours=h)  # noqa: E731
    base = {"triggeredBy": "nightly", "brandFilter": None, "modelFilter": None}
    sites = ["BBK", "CFP", "Cashify"]
    assert missed_sites(jobs, sites) == sites
    jobs.insert_many([
        {**base, "competitor": "BBK", "status": "FAILED", "createdAt": at(4)},
        {**base, "competitor": "CFP", "status": "COMPLETED", "successful": 138, "failed": 0, "createdAt": at(4)},
        {**base, "competitor": "Cashify", "status": "COMPLETED", "successful": 142, "failed": 1, "createdAt": at(28)},
        {**base, "competitor": "Cashify", "status": "COMPLETED", "successful": 4, "failed": 0, "createdAt": at(1), "triggeredBy": "admin:x"},
    ])
    assert missed_sites(jobs, sites) == ["BBK", "Cashify"]
    jobs.insert_many([
        {**base, "competitor": "BBK", "status": "COMPLETED", "successful": 143, "failed": 0, "createdAt": at(1)},
        {**base, "competitor": "Cashify", "status": "COMPLETED", "successful": 100, "failed": 42, "createdAt": at(3)},
    ])
    assert missed_sites(jobs, sites) == ["Cashify"]


def test_old_log_lines_expire_and_prices_do_not(tmp_path):
    repo = MongoPriceRepository(None, "sell", get_logger("ttl-test", tmp_path, "CRITICAL"), client=mongomock.MongoClient())
    assert [i["expireAfterSeconds"] for i in repo.crawl_logs.index_information().values() if "expireAfterSeconds" in i] == [90 * 86400]
    for kept in (repo.price_history, repo.competitor_prices, repo.crawl_jobs):
        assert not any("expireAfterSeconds" in i for i in kept.index_information().values())
