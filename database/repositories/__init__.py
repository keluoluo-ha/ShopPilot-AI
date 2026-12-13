"""Repository package: tenant-scoped data access."""

from database.repositories.base import (
    BaseRepository,
    OrderRepository,
    ProductRepository,
    ShopRepository,
)

__all__ = [
    "BaseRepository",
    "ShopRepository",
    "ProductRepository",
    "OrderRepository",
]
