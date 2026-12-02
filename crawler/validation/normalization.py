from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

_CAPACITY_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(MB|GB|TB)\s*$", re.IGNORECASE)
_TRAILING_VARIANT_PAREN_RE = re.compile(
    r"\s*\(\s*(?:\d+\s*(?:MB|GB|TB)\s*/\s*)?\d+\s*(?:MB|GB|TB)\s*\)\s*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ParsedVariant:
    raw_label: str
    ram: Optional[str]
    storage: str
    ram_gb: Optional[float]
    storage_gb: Optional[float]


def clean_whitespace(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip())


def normalize_brand_name(raw_brand: str) -> str:
    return clean_whitespace(raw_brand)


def normalize_model_name(brand: str, raw_model: str) -> str:
    """
    Produces a clean model display name without losing critical qualifiers
    such as 'Pro', 'Pro Max', 'Mini', 'Plus', 'Ultra', '5G', or 'SE 2022'.
    """
    cleaned = clean_whitespace(raw_model)
    cleaned = _TRAILING_VARIANT_PAREN_RE.sub("", cleaned).strip()

    brand_clean = clean_whitespace(brand)
    if brand_clean and cleaned.lower().startswith(f"{brand_clean.lower()} "):
        cleaned = cleaned[len(brand_clean) + 1 :].strip()

    return cleaned


def _to_gb(amount_str: str, unit: str) -> float:
    amount = float(amount_str)
    u = unit.upper()
    if u == "TB":
        return amount * 1024.0
    if u == "MB":
        return round(amount / 1024.0, 4)
    return amount


def _format_capacity(amount_str: str, unit: str) -> str:
    num = int(amount_str) if amount_str.isdigit() else amount_str
    return f"{num} {unit.upper()}"


def parse_ram_and_storage(raw_label: str) -> ParsedVariant:
    """
    Strictly separates RAM from Storage.
    Examples:
      - '256 GB' -> ram=None, storage='256 GB'
      - '256GB' -> ram=None, storage='256 GB'
      - '4 GB/64 GB' -> ram='4 GB', storage='64 GB'
      - '12 GB / 1 TB' -> ram='12 GB', storage='1 TB'
    """
    cleaned = clean_whitespace(raw_label)
    parts = [p.strip() for p in cleaned.split("/") if p.strip()]

    if len(parts) == 2:
        ram_match = _CAPACITY_RE.match(parts[0])
        storage_match = _CAPACITY_RE.match(parts[1])
        if ram_match and storage_match:
            ram_str = _format_capacity(ram_match.group(1), ram_match.group(2))
            storage_str = _format_capacity(storage_match.group(1), storage_match.group(2))
            return ParsedVariant(
                raw_label=cleaned,
                ram=ram_str,
                storage=storage_str,
                ram_gb=_to_gb(ram_match.group(1), ram_match.group(2)),
                storage_gb=_to_gb(storage_match.group(1), storage_match.group(2)),
            )

    if len(parts) == 1:
        storage_match = _CAPACITY_RE.match(parts[0])
        if storage_match:
            storage_str = _format_capacity(storage_match.group(1), storage_match.group(2))
            return ParsedVariant(
                raw_label=cleaned,
                ram=None,
                storage=storage_str,
                ram_gb=None,
                storage_gb=_to_gb(storage_match.group(1), storage_match.group(2)),
            )

    # Fallback when Cashify uses a non-standard variant label
    return ParsedVariant(
        raw_label=cleaned,
        ram=None,
        storage=cleaned,
        ram_gb=None,
        storage_gb=None,
    )


def build_variant_key(
    competitor: str,
    brand: str,
    model: str,
    ram: Optional[str],
    storage: str,
) -> str:
    """
    Builds a deterministic, collision-free canonical key so:
      - iPhone 13 != iPhone 13 Pro != iPhone 13 Pro Max
      - 128 GB != 256 GB
      - 4 GB/64 GB != 6 GB/64 GB != 64 GB
    """
    comp_norm = clean_whitespace(competitor).lower()
    brand_norm = clean_whitespace(brand).lower()
    model_norm = clean_whitespace(model).lower()
    ram_norm = re.sub(r"\s+", "", ram).lower() if ram else "none"
    storage_norm = re.sub(r"\s+", "", storage).lower()
    return f"{comp_norm}|{brand_norm}|{model_norm}|ram:{ram_norm}|storage:{storage_norm}"
