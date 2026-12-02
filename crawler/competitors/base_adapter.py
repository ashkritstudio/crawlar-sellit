from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class BrandOption:
    name: str
    href: Optional[str] = None


@dataclass(frozen=True)
class ModelOption:
    name: str
    href: Optional[str] = None


@dataclass(frozen=True)
class StorageOption:
    label: str
    href: Optional[str] = None


class BaseCompetitorAdapter(ABC):
    """Abstract interface for UI-driven competitor price navigation adapters."""

    @abstractmethod
    def open_homepage(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def open_sell_phone(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def discover_brands(self) -> list[BrandOption]:
        raise NotImplementedError

    @abstractmethod
    def select_brand(self, brand_name: str) -> BrandOption:
        raise NotImplementedError

    @abstractmethod
    def discover_models(self) -> list[ModelOption]:
        raise NotImplementedError

    @abstractmethod
    def select_model(self, model_name: str) -> ModelOption:
        raise NotImplementedError

    @abstractmethod
    def discover_storage(self) -> list[StorageOption]:
        raise NotImplementedError

    @abstractmethod
    def select_storage(self, storage_name: str) -> StorageOption:
        raise NotImplementedError
