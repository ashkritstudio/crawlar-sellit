from __future__ import annotations

from pathlib import Path

import mongomock
import pytest
from bson import ObjectId

import light_run
from competitors.light_sites import (
    BuyBackPhones, CashForPhone, Offer, SiteBlocked, SiteChanged, clean_name, pick, sizes_in,
)
from database.mongo_price_repo import MongoPriceRepository
from logger import get_logger

BBK = "https://buybackphones.in/"
CFP = "https://cashforphone.in/website/"


class FakeWeb:
    """The two sites as they look today, cut down."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.opened = ""
        self.bbk_price, self.cfp_price = "₹42,000", "45000"

    def __call__(self, url, form=None):
        self.calls.append(url)
        if url == f"{BBK}sell2/models.php?brand=apple":
            return (
                '<a href="https://buybackphones.in/index.php/sell2/variants.php?product_id=aa1" class="select-card" data-title="iphone 15">'
                '<a href="https://buybackphones.in/index.php/sell2/variants.php?product_id=bb2" class="select-card" data-title="iphone 15 pro">'
            )
        if "variants.php" in url:
            self.opened = url[-3:]
        if url.endswith("product_id=aa1"):
            return (
                '<input type="hidden" name="csrf_test_name" value="tok" />'
                '<label class="variant-btn"><input type="radio" name="variant_id" value="c128" required onchange="x.forEach(b => b.y);"> &nbsp; 128 GB </label>'
                '<label class="variant-btn"><input type="radio" name="variant_id" value="c256" required onchange="x.forEach(b => b.y);"> &nbsp; 256 GB </label>'
            )
        if url.endswith("maxprice.php"):
            assert form["csrf_test_name"] == "tok"
            if self.opened != "aa1":  # like the site: only the model opened last has a price
                return '<div class="max-price">₹0</div>'
            size = {"c128": "128 GB", "c256": "256 GB"}[form["variant_id"]]
            return f'<h2>iPhone 15</h2><span>{size}</span><div class="max-price">{self.bbk_price}</div>'
        card = '<a href="{}selectbrand/sell/{}" class="cfp-category-card cfp-category-card--lg"><span>{}</span></a>'
        if url == f"{CFP}selectbrand/sell/1":
            return card.format(CFP, 3, "Apple") + card.format(CFP, 17, "Samsung")
        if url == f"{CFP}selectbrand/sell/3":
            return card.format(CFP, 391, "Apple Iphone 15 Series")
        if url == f"{CFP}selectbrand/sell/391":
            return f'<a class="cfp-product-card-name" href="{CFP}product/sell/i15" style="x">Apple iPhone 15 (6 GB/128 GB)</a>'
        if url == f"{CFP}product/sell/i15":
            return f"<h1>Apple iPhone 15 (6 GB/128 GB)</h1><li>Max. Price: ₹{self.cfp_price}</li>"
        raise AssertionError(f"unexpected page {url}")


@pytest.fixture()
def repo(tmp_path: Path):
    client = mongomock.MongoClient()
    client["sell"].sellmodels.insert_one({
        "brand": "Apple", "name": "iPhone 15", "deviceType": "mobile", "isActive": True,
        "variants": [{"_id": ObjectId(), "storage": s} for s in ("128GB", "256GB")],
    })
    return MongoPriceRepository(None, "sell", get_logger("light-test", tmp_path, "CRITICAL"), client=client)


def check(repo, web, name):
    items = light_run.load_phoneclub_catalogue(repo.db, light_run.CashifySitemap(), "")
    return light_run.check_site(name, items, repo, repo.logger, "nightly", http=web)


def test_names_and_sizes():
    assert clean_name("Samsung", "Samsung Galaxy S24 5G (8 GB/128 GB)") == ("galaxys24", True)
    assert clean_name("Apple", "IPhone 13 Pro Max - 128GB")[0] == clean_name("Apple", "iPhone 13 Pro Max")[0]
    assert clean_name("Apple", "Apple IPhone SE 3 2022 (4 GB /128 GB)")[0] == clean_name("Apple", "iPhone SE 2022")[0]
    assert clean_name("Apple", "Apple iPhone Air (12 GB/1 TB)")[0] == clean_name("Apple", "iPhone 17 Air")[0]
    assert clean_name("OnePlus", "OnePlus 12 5G")[0] == "12"
    assert sizes_in("8 GB / 1021 GB") == (8, 1024) and sizes_in("1 TB") == (None, 1024)


def test_pick_is_exact():
    offers = [Offer(n, r, 128, n) for n, r in (
        ("Samsung Galaxy S24 FE 5G", 8), ("Samsung Galaxy S24 5G", 12), ("Samsung Galaxy S24 5G", 8), ("Vivo Y31 5G", 6), ("Vivo Y31", 6))]
    assert pick(offers, "Samsung", "Galaxy S24", 128, 8).ram_gb == 8
    assert pick(offers, "Samsung", "Galaxy S24", 128, None).ram_gb == 8  # the smallest
    assert pick(offers, "Samsung", "Galaxy S24", 128, 6) is None
    assert pick(offers, "Samsung", "Galaxy S24", 256, 8) is None
    assert pick(offers, "Samsung", "Galaxy S24 Ultra", 128, 8) is None
    assert pick(offers, "Vivo", "Y31", 128, None).name == "Vivo Y31"
    assert pick(offers, "Vivo", "Y31 5G", 128, None).name == "Vivo Y31 5G"


def test_prices_are_saved_under_our_names(repo):
    web = FakeWeb()
    bbk, cfp = check(repo, web, "BBK"), check(repo, web, "CFP")
    assert (bbk["status"], bbk["successful"]) == ("COMPLETED", 2)
    assert (cfp["status"], cfp["successful"], cfp["unavailable"]) == ("COMPLETED", 1, 1)
    assert not any("product_id=bb2" in c for c in web.calls)  # models we don't buy are not opened
    saved = {(p["competitor"], p["storage"]): p["uptoPrice"] for p in repo.competitor_prices.find()}
    assert saved == {("BBK", "128GB"): 42000, ("BBK", "256GB"): 42000, ("CFP", "128GB"): 45000}
    assert {j["status"] for j in repo.crawl_jobs.find()} == {"COMPLETED"}
    web.calls.clear()
    check(repo, web, "CFP")
    assert web.calls == [f"{CFP}product/sell/i15"]  # the list of sizes is kept for a week


def test_a_bad_page_keeps_the_last_good_price(repo):
    web = FakeWeb()
    check(repo, web, "CFP")
    web.cfp_price = "0"
    assert check(repo, web, "CFP")["failed"] == 1
    row = repo.competitor_prices.find_one({"competitor": "CFP"})
    assert row["uptoPrice"] == 45000 and row["status"] == "FAILED" and "no real price" in row["lastError"]


def test_blocked_or_changed_site_fails_the_check(repo):
    def blocked(url, form=None):
        raise SiteBlocked("the site refused the request (403)")

    assert check(repo, blocked, "BBK")["status"] == "FAILED"
    for site in (BuyBackPhones, CashForPhone):
        with pytest.raises(SiteChanged):
            site(lambda url, form=None: "<html>new design</html>").offers({"Apple": {"iPhone 15"}})


def test_bbk_reopens_the_model_before_its_price():
    web = FakeWeb()
    site = BuyBackPhones(web)
    offer = next(o for o in site.offers({"Apple": {"iPhone 15"}})["Apple"] if o.storage_gb == 256)
    web.opened = site._open = "bb2"  # another model was opened since
    assert site.price(offer) == 42000


def test_wrong_phone_or_size_page_is_refused():
    site = BuyBackPhones(lambda url, form=None: '<span>256 GB</span><div class="max-price">₹9,000</div>')
    with pytest.raises(SiteChanged):
        site.price(Offer("iphone 15", None, 128, "u", "c128"))
    site = BuyBackPhones(lambda url, form=None: 'Sell iPhone 15 Pro <span>128 GB</span><div class="max-price">₹9,000</div>')
    with pytest.raises(SiteChanged):
        site.price(Offer("iphone 15", None, 128, "u", "c128"))


def test_unknown_site_is_refused():
    assert light_run.site_names(" bbk, CFP ") == ["BBK", "CFP"]
    with pytest.raises(ValueError):
        light_run.site_names("BBK,XYZ")
