from __future__ import annotations

from competitors.cashify_sitemap import INDEX_URL, CashifySitemap
from discovery.phoneclub_catalogue import load_phoneclub_catalogue, size_of

P = "/sell-old-mobile-phone/used-"
PATHS = [
    f"{P}apple-iphone-13",
    f"{P}apple-iphone-13-4-gb-128-gb",
    f"{P}apple-iphone-13-4-gb-256-gb",
    f"{P}apple-iphone-13-mini-4-gb-128-gb",
    f"{P}apple-iphone-xr-64-gb",
    f"{P}samsung-galaxy-s24-5g",
    f"{P}samsung-galaxy-s24-5g-8-gb-128-gb",
    f"{P}samsung-galaxy-s24-fe-5g-8-gb-128-gb",
    f"{P}samsung-galaxy-s24-ultra-5g-12-gb-1-tb",
    f"{P}xiaomi-redmi-note-13-6-gb-128-gb",
    f"{P}xiaomi-redmi-note-13-8-gb-128-gb",
    f"{P}oneplus-11",
]


def sitemap() -> CashifySitemap:
    s = CashifySitemap(fetch=lambda url: "")
    s.add_paths(PATHS)
    return s


def test_size_of_reads_phoneclub_sizes():
    assert size_of("4GB", "128GB") == (4, 128)
    assert size_of(None, "4 GB/128 GB") == (4, 128)
    assert size_of("", "1 TB") == (None, 1024)


def test_resolves_exact_model_and_size_page():
    s = sitemap()
    assert s.resolve("Apple", "iPhone 13", 128, 4).href == f"{P}apple-iphone-13-4-gb-128-gb"
    # "Galaxy S24" is the -5g page, never the S24 FE
    assert s.resolve("Samsung", "Galaxy S24", 128, 8).href == f"{P}samsung-galaxy-s24-5g-8-gb-128-gb"
    assert s.resolve("Samsung", "Samsung Galaxy S24 Ultra", 1024, 12).href.endswith("12-gb-1-tb")
    assert s.resolve("Apple", "iPhone XR", 64).href == f"{P}apple-iphone-xr-64-gb"


def test_brand_alias_and_ram_choice():
    s = sitemap()
    s.add_paths([f"{P}Oneplus-11-5g-16-gb-256-gb"])  # as Cashify writes it
    assert s.resolve("OnePlus", "OnePlus 11", 256).href == f"{P}Oneplus-11-5g-16-gb-256-gb"
    assert s.resolve("Redmi", "Redmi Note 13", 128, 8).href.endswith("note-13-8-gb-128-gb")
    picked = s.resolve("Xiaomi", "Redmi Note 13", 128)
    assert picked.href.endswith("6-gb-128-gb") and "smallest" in picked.note


def test_other_ram_or_missing_size_is_not_matched():
    s = sitemap()
    assert s.resolve("Samsung", "Galaxy S24", 128, 12) is None  # Cashify has 128 GB only with 8 GB RAM
    # iPhones have one RAM per model: a RAM typed wrong on our side ("8gb / 128gb") still finds it
    assert s.resolve("Apple", "iPhone 13", 128, 6).href.endswith("iphone-13-4-gb-128-gb")
    assert s.resolve("Apple", "iPhone 14", 128, 6) is None
    only_model = s.resolve("OnePlus", "OnePlus 11", 256, 16)
    assert only_model.kind == "model" and only_model.href == f"{P}oneplus-11"


def test_load_reads_sitemap_index_then_products():
    pages = {
        INDEX_URL: "<loc>https://x/buyback/product-0.xml</loc><loc>https://x/buyback/product-recycle-0.xml</loc>",
        "https://x/buyback/product-0.xml": f"<loc>https://www.cashify.in{P}apple-iphone-13-4-gb-128-gb</loc>",
    }
    s = CashifySitemap(fetch=lambda url: pages[url]).load()
    assert s.resolve("Apple", "iPhone 13", 128, 4).kind == "size"


class FakeCursor(list):
    def sort(self, *_args, **_kwargs):
        return self


class FakeCollection:
    def __init__(self, docs):
        self.docs = docs
        self.query = None

    def find(self, query, _projection=None):
        self.query = query
        return FakeCursor(self.docs)


def test_phoneclub_models_become_crawl_items():
    col = FakeCollection(
        [
            {
                "_id": "m1",
                "brand": "Apple",
                "name": "iPhone 13",
                "variants": [
                    {"_id": "v1", "ram": "4GB", "storage": "128GB"},
                    {"_id": "v2", "ram": "4GB", "storage": "512GB"},
                    {"_id": "v3", "ram": "4GB", "storage": "256GB", "isActive": False},
                ],
            }
        ]
    )
    items = load_phoneclub_catalogue({"sellmodels": col}, sitemap(), "Cashify", brand_filter="apple")
    assert col.query["deviceType"] == "mobile"
    assert [i["variantKey"] for i in items] == ["phoneclub:m1:v1", "phoneclub:m1:v2"]
    first, second = items
    assert first["storage"] == "4GB / 128GB" and first["pageKind"] == "size"
    assert first["pageHref"] == f"{P}apple-iphone-13-4-gb-128-gb"
    # 512 GB has no size page: falls back to the model page and picks the size there
    assert second["pageKind"] == "model" and second["rawVariantLabel"] == "512GB"


def test_phones_cashify_names_differently():
    s = CashifySitemap(fetch=lambda url: "")
    s.add_paths([
        f"{P}apple-iphone-se-2-gb-64-gb",   # iPhone SE 1st generation
        f"{P}apple-iphone-se-3-gb-64-gb",   # iPhone SE 2020
        f"{P}apple-iphone-air-12-gb-256-gb",
    ])
    assert s.resolve("Apple", "iPhone SE 2020", 64).href == f"{P}apple-iphone-se-3-gb-64-gb"
    assert s.resolve("Apple", "iPhone 17 Air", 256).href == f"{P}apple-iphone-air-12-gb-256-gb"


def test_model_filter_checks_one_phone_only():
    col = FakeCollection([])
    load_phoneclub_catalogue({"sellmodels": col}, sitemap(), "Cashify", brand_filter="Apple", model_filter="iPhone 13 (5G)")
    rx = col.query["name"]
    assert rx.match("iphone 13 (5g)") and not rx.match("iPhone 13 (5G) Pro") and not rx.match("iPhone 13")
