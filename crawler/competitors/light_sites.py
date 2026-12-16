"""
Competitors whose prices are plain text in their pages: BuyBackPhones (BBK) and CashForPhone (CFP).

No browser is needed: each price is one small page. Only the public "you get up to" price is read;
no question form, lead, login or phone number is ever sent.

  BBK  brand page -> model's sizes page -> its size form -> "You get up to ₹42,000"
  CFP  category pages -> every size with its name -> size page -> "Max. Price: ₹45000"
"""

from __future__ import annotations

import html
import http.cookiejar
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Callable, Iterable, Optional

from competitors.cashify_sitemap import to_gb

USER_AGENT = "Mozilla/5.0 (compatible; PriceCheck/1.0)"
MIN_PRICE, MAX_PRICE = 300, 400_000
DOWN = "its website is down"
# A short page saying so, sometimes sent as if all were well (BBK, 16 Dec 2026: "Website is down.").
_DOWN_PAGE = re.compile(r"\b(?:web)?site is (?:currently |temporarily )?(?:down|offline|unavailable)|under maintenance|service unavailable", re.I)


class SiteBlocked(RuntimeError):
    """The site refuses us (403/429): stop, never push on."""


class SiteDown(RuntimeError):
    """The site is not working at all (error page, no answer)."""


class SiteChanged(RuntimeError):
    """The page no longer looks as expected: no price is better than a wrong one."""


@dataclass(frozen=True)
class Offer:
    name: str
    ram_gb: Optional[float]
    storage_gb: float
    url: str
    ref: str = ""  # BBK: the size's id in its form


class Http:
    """One polite client: a pause before each request, cookies kept, one retry on a hiccup."""

    def __init__(self, delay: float = 1.5, sleep: Callable[[float], None] = time.sleep) -> None:
        self.delay, self.sleep, self.requests = delay, sleep, 0
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )

    def __call__(self, url: str, form: Optional[dict[str, str]] = None) -> str:
        body = urllib.parse.urlencode(form).encode() if form else None
        for attempt in (1, 2):
            self.sleep(self.delay * attempt)
            self.requests += 1
            try:
                req = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT})
                with self._opener.open(req, timeout=30) as res:
                    page = res.read(3_000_000).decode("utf-8", "replace")
                if len(page) < 3000 and _DOWN_PAGE.search(page):
                    if attempt == 2:
                        raise SiteDown(DOWN)
                    continue
                return page
            except urllib.error.HTTPError as err:
                if err.code in (401, 403, 429):
                    raise SiteBlocked(f"the site refused the request ({err.code})") from err
                if err.code < 500:
                    raise
                if attempt == 2:
                    raise SiteDown(f"{DOWN} (error {err.code})") from err
            except (urllib.error.URLError, TimeoutError, ConnectionError) as err:
                if attempt == 2:
                    raise SiteDown(f"{DOWN} (no answer)") from err
        raise AssertionError("unreachable")


# ── Names and sizes ─────────────────────────────────────────────────────────────────────────

# The same phone under another name, after clean_name().
SAME_PHONE = {
    "iphonese2": "iphonese2020", "iphonese2ndgen": "iphonese2020", "iphonese2ndgeneration": "iphonese2020",
    "iphonese3": "iphonese2022", "iphonese3rdgen": "iphonese2022", "iphonese3rdgeneration": "iphonese2022",
    "iphonese32022": "iphonese2022", "iphonese22020": "iphonese2020",
    "iphone17air": "iphoneair",
}
# Phone Club brand -> brand pages that can hold its phones.
BRAND_PAGES = {"redmi": ["xiaomi"], "mi": ["xiaomi"], "poco": ["poco", "xiaomi"], "iqoo": ["iqoo", "vivo"]}


def brand_pages(brand: str) -> list[str]:
    b = brand.strip().lower()
    return BRAND_PAGES.get(b, [b])


def clean_name(brand: str, name: str) -> tuple[str, bool]:
    """('Samsung', 'Samsung Galaxy S24 5G (8 GB/128 GB)') -> ('galaxys24', True: it says 5G)."""
    text = re.sub(r"\d+(?:\.\d+)?\s*(?:gb|tb|mb)\b", " ", name.lower()).replace("+", " plus ")
    words = re.findall(r"[a-z0-9]+", text)
    makers = {brand.strip().lower(), *brand_pages(brand)}
    while len(words) > 1 and words[0] in makers:
        words.pop(0)
    five = "5g" in words
    key = "".join(w for w in words if w not in ("5g", "4g"))
    return SAME_PHONE.get(key, key), five


def sizes_in(label: str) -> tuple[Optional[float], Optional[float]]:
    """'6 GB/128 GB' -> (6, 128); '128 GB' -> (None, 128)."""
    found = [to_gb(n, u) for n, u in re.findall(r"(\d+(?:\.\d+)?)\s*(tb|gb|mb)\b", label, re.I)]
    if not found:
        return None, None
    storage = max(found)
    if 900 < storage < 1100:
        storage = 1024.0  # 1 TB, however it is typed ("1000 GB", "1021 GB")
    return (min(found) if len(found) > 1 else None), storage


def pick(
    offers: Iterable[Offer], brand: str, model: str, storage_gb: float, ram_gb: Optional[float]
) -> Optional[Offer]:
    """Exactly this model and storage ('Galaxy S24' is never 'S24 FE'). A different RAM is another
    phone, except on iPhones (one RAM per model; sites type it carelessly). When our size has no
    RAM and the site has several, the smallest is used."""
    key, five = clean_name(brand, model)
    same = []
    for o in offers:
        k, f = clean_name(brand, o.name)
        if k == key and abs(o.storage_gb - storage_gb) < 0.01:
            same.append((f != five, o))
    if brand.strip().lower() != "apple" and ram_gb:
        same = [(d, o) for d, o in same if o.ram_gb is None or abs(o.ram_gb - ram_gb) < 0.01]
    # The same 4G/5G wording first ("Y31" and "Y31 5G" are different phones when both are listed).
    same.sort(key=lambda x: (x[0], x[1].ram_gb or 0))
    return same[0][1] if same else None


def to_price(text: str) -> int:
    value = int(re.sub(r"[^\d]", "", text) or 0)
    if not MIN_PRICE <= value <= MAX_PRICE:
        raise LookupError(f"the site shows no real price for it (₹{value})")
    return value


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


# ── The two sites ───────────────────────────────────────────────────────────────────────────


class BuyBackPhones:
    name = "BBK"
    homepage = "https://buybackphones.in/"
    _MODEL = re.compile(r'variants\.php\?product_id=([0-9a-f]+)"[^>]*?data-title="([^"]*)"', re.S)
    _SIZE = re.compile(r'name="variant_id"\s+value="([0-9a-f]+)".*?>([^<>]*\d\s*(?:GB|TB)[^<]*)</label>', re.S | re.I)

    def __init__(self, get: Callable[..., str]) -> None:
        self.get = get
        self._open = ""  # the site only prices sizes of the model page opened last
        self._token = ""

    def offers(self, wanted: dict[str, set[str]]) -> dict[str, list[Offer]]:
        """wanted: our brand -> our model names. Opens only the pages of models we buy."""
        out: dict[str, list[Offer]] = {}
        listed = 0
        for brand, models in wanted.items():
            keys = {clean_name(brand, m)[0] for m in models}
            out[brand] = []
            for page in brand_pages(brand):
                found = dict(self._MODEL.findall(self.get(f"{self.homepage}sell2/models.php?brand={urllib.parse.quote(page)}")))
                listed += len(found)
                for pid, title in found.items():
                    title = html.unescape(title)
                    if clean_name(brand, title)[0] not in keys:
                        continue
                    url = f"{self.homepage}index.php/sell2/variants.php?product_id={pid}"
                    for vid, label in self._sizes(url):
                        ram, storage = sizes_in(label)
                        if storage:
                            out[brand].append(Offer(title, ram, storage, url, vid))
        if wanted and not listed:
            raise SiteChanged("no models found on its brand pages (the site may have changed)")
        return out

    def _sizes(self, url: str) -> list[tuple[str, str]]:
        page = self.get(url)
        token = re.search(r'name="csrf_test_name" value="([^"]+)"', page)
        self._open, self._token = url, token.group(1) if token else ""
        return [(v, _text(label)) for v, label in self._SIZE.findall(page)]

    def price(self, offer: Offer) -> int:
        if self._open != offer.url:
            self._sizes(offer.url)
        form = {"csrf_test_name": self._token, "variant_id": offer.ref}
        page = self.get(f"{self.homepage}index.php/sell2/maxprice.php", form)
        m = re.search(r'class="max-price">([^<]*)<', page)
        if not m:
            raise SiteChanged("its price page has no “You get up to” price")
        # The page must be for the phone and size we asked for.
        above = _text(page[: m.start()])
        shown = [sizes_in(x)[1] for x in re.findall(r"\d+\s*(?:GB|TB)\b", above, re.I)]
        if offer.storage_gb not in shown or not re.search(rf"\b{re.escape(offer.name.lower())}(?! *(?:pro|plus|max|mini|ultra|fe)\b)", above.lower()):
            raise SiteChanged("its price page is for another phone or size")
        return to_price(m.group(1))


class CashForPhone:
    name = "CFP"
    homepage = "https://cashforphone.in/"
    _CATEGORY = re.compile(r'href="[^"]*/website/selectbrand/sell/(\d+)" class="cfp-category-card[^"]*">(.*?)</a>', re.S)
    _PRODUCT = re.compile(r'class="cfp-product-card-name" href="([^"]+/website/product/sell/[^"]+)"[^>]*>(.*?)</a>', re.S)

    def __init__(self, get: Callable[..., str]) -> None:
        self.get = get

    def _page(self, number: str) -> str:
        return self.get(f"{self.homepage}website/selectbrand/sell/{number}")

    def offers(self, wanted: dict[str, set[str]]) -> dict[str, list[Offer]]:
        brands = {_text(label).lower(): number for number, label in self._CATEGORY.findall(self._page("1"))}
        if not brands:
            raise SiteChanged("no brands found (the site may have changed)")
        out: dict[str, list[Offer]] = {}
        for brand in wanted:
            out[brand] = []
            numbers = [n for label, n in brands.items() if any(label == p or label.startswith(f"{p} ") for p in brand_pages(brand))]
            seen = {"0", "1", *numbers}
            while numbers:
                page = self._page(numbers.pop(0))
                for url, label in self._PRODUCT.findall(page):
                    name = _text(label)
                    ram, storage = sizes_in(name)
                    if storage:
                        out[brand].append(Offer(name, ram, storage, url))
                for n, _ in self._CATEGORY.findall(page):
                    if n not in seen:
                        seen.add(n)
                        numbers.append(n)
        if wanted and not any(out.values()):
            raise SiteChanged("no phones found on its pages (the site may have changed)")
        return out

    def price(self, offer: Offer) -> int:
        page = self.get(offer.url)
        m = re.search(r"Max\. Price:\s*₹?\s*([\d,]+)", html.unescape(page))
        if not m:
            raise SiteChanged("its page has no “Max. Price”")
        if offer.name.lower() not in _text(page).lower():
            raise SiteChanged("its page is for another phone")
        return to_price(m.group(1))


LIGHT_SITES = {site.name: site for site in (BuyBackPhones, CashForPhone)}
