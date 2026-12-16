"""
Cashify's public buyback sitemap as a lookup table: model -> its size pages.

Cashify links every size of every phone it buys, e.g.
  /sell-old-mobile-phone/used-samsung-galaxy-s24-5g-8-gb-128-gb   (RAM + storage)
  /sell-old-mobile-phone/used-apple-iphone-xr-128-gb              (storage only)
  /sell-old-mobile-phone/used-samsung-galaxy-s24-5g               (model page)
so the crawler can open a size page directly instead of clicking
Home -> Sell Phone -> Brand -> Model -> Size for every price.
"""

from __future__ import annotations

import re
import urllib.request
from dataclasses import dataclass
from typing import Callable, Optional

INDEX_URL = "https://smp.cashify.in/uzi1/cashify/buyback.xml"
PREFIX = "/sell-old-mobile-phone/used-"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)

_LOC = re.compile(r"<loc>([^<]+)</loc>")
# "<base>-8-gb-128-gb", "<base>-4gb-64-gb", "<base>-128-gb", "<base>-12-gb-1-tb"
_SIZE = re.compile(
    r"^(?P<base>.+?)-(?:(?P<ram>\d+(?:\.\d+)?)-?(?P<ramu>gb|mb)-)?(?P<sto>\d+)-(?P<stou>gb|tb)$"
)

# Phone Club brand -> other names Cashify files the same phones under.
BRAND_ALIASES = {
    "redmi": ["xiaomi"],
    "poco": ["xiaomi"],
    "mi": ["xiaomi"],
    "iqoo": ["vivo"],
}

# Phones Cashify names differently (checked against the page titles):
#   Phone Club "<brand> <model>" slug -> (Cashify base slug, the RAM that makes it this phone).
# "iPhone SE 2020" is Cashify's "used-apple-iphone-se-3-gb-…" (the 2 GB pages are the 1st SE).
MODEL_ALIASES: dict[str, tuple[str, Optional[float]]] = {
    "apple-iphone-se-2020": ("apple-iphone-se", 3),
    "apple-iphone-se-2nd-generation": ("apple-iphone-se", 3),
    "apple-iphone-17-air": ("apple-iphone-air", None),
}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower().replace("+", " plus ")).strip("-")


def to_gb(amount: str, unit: str) -> float:
    n = float(amount)
    u = unit.lower()
    if u == "tb":
        return n * 1024
    if u == "mb":
        return n / 1024
    return n


@dataclass(frozen=True)
class SizePage:
    path: str
    ram_gb: Optional[float]
    storage_gb: float


@dataclass(frozen=True)
class Resolution:
    kind: str  # "size": open href and read the price; "model": open href, then pick the size
    href: str
    note: str = ""


def _fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as res:  # noqa: S310 - fixed https URLs
        return res.read().decode("utf-8", "replace")


class CashifySitemap:
    def __init__(self, fetch: Callable[[str], str] = _fetch) -> None:
        self._fetch = fetch
        self.model_pages: set[str] = set()
        self.sizes: dict[str, list[SizePage]] = {}
        self.loaded = False

    def load(self) -> "CashifySitemap":
        paths: list[str] = []
        for sub in _LOC.findall(self._fetch(INDEX_URL)):
            if "/buyback/product-" not in sub or "recycle" in sub:
                continue
            for url in _LOC.findall(self._fetch(sub)):
                path = re.sub(r"^https?://[^/]+", "", url.strip())
                if path.startswith(PREFIX):
                    paths.append(path)
        self.add_paths(paths)
        self.loaded = True
        return self

    def add_paths(self, paths: list[str]) -> None:
        for path in sorted(set(paths)):
            m = _SIZE.match(path)
            if not m:
                self.model_pages.add(path)
                continue
            ram = to_gb(m["ram"], m["ramu"]) if m["ram"] else None
            page = SizePage(path=path, ram_gb=ram, storage_gb=to_gb(m["sto"], m["stou"]))
            self.sizes.setdefault(m["base"].lower(), [])  # some links say "used-Oneplus-…"
            self.sizes[m["base"].lower()].append(page)

    def _bases(self, brand: str, model: str) -> list[str]:
        b, m = slug(brand), slug(model)
        names = [m] if b and m.startswith(f"{b}-") else [f"{b}-{m}" if b else m, m]
        full = m if not b or m.startswith(f"{b}-") else f"{b}-{m}"
        for alias in BRAND_ALIASES.get(b, []):
            names.append(f"{alias}-{full}")  # Redmi Note 13 -> xiaomi-redmi-note-13
        out: list[str] = []
        for name in names:
            for suffix in ("", "-5g", "-4g"):
                base = f"{PREFIX}{name}{suffix}"
                if base not in out:
                    out.append(base)
        return out

    def resolve(
        self,
        brand: str,
        model: str,
        storage_gb: Optional[float],
        ram_gb: Optional[float] = None,
    ) -> Optional[Resolution]:
        """Exact model only ('Galaxy S24' never becomes 'Galaxy S24 FE'), then the same size.
        A size page under any spelling (e.g. '...-s24-ultra-5g-12-gb-256-gb') wins over a model page."""
        bases = self._bases(brand, model)
        b, m = slug(brand), slug(model)
        alias = MODEL_ALIASES.get(m if b and m.startswith(f"{b}-") else f"{b}-{m}")
        if alias:
            bases = [f"{PREFIX}{alias[0]}"]
            ram_gb = alias[1] or None
        elif b == "apple":
            ram_gb = None  # one RAM per iPhone model: a RAM typed wrong on our side must not hide it
        other_ram = False
        for base in bases:
            pages = self.sizes.get(base, [])
            if storage_gb and pages:
                same = [p for p in pages if abs(p.storage_gb - storage_gb) < 0.01]
                if ram_gb:
                    exact = [p for p in same if p.ram_gb is None or abs(p.ram_gb - ram_gb) < 0.01]
                    if exact:
                        return Resolution("size", exact[0].path)
                    if same:
                        other_ram = True  # Cashify has this storage only with a different RAM
                        continue
                elif same:
                    same.sort(key=lambda p: p.ram_gb or 0)
                    note = "several RAM sizes on Cashify; used the smallest" if len(same) > 1 else ""
                    return Resolution("size", same[0].path, note)
        if other_ram:
            return None  # the model page would give the other RAM's price
        for base in bases:
            if base in self.model_pages:
                return Resolution("model", base)
        return None
