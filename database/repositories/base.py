"""Tenant-scoped repository base and concrete repositories."""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models.base import Base
from database.models.ecommerce import Order, Product
from database.models.identity import Shop

ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository(Generic[ModelT]):
    """Repository that always scopes queries to a tenant.

    The tenant id is a constructor argument (not a query parameter), so it is
    impossible to forget the tenant filter in business code.
    """

    model: type[ModelT]

    def __init__(self, session: AsyncSession, tenant_id: int) -> None:
        self._session = session
        self._tenant_id = tenant_id

    def _scoped(self) -> Select[tuple[ModelT]]:
        return select(self.model).where(self.model.tenant_id == self._tenant_id)  # type: ignore[attr-defined, return-value]

    async def get(self, entity_id: int) -> ModelT | None:
        stmt = self._scoped().where(self.model.id == entity_id)  # type: ignore[attr-defined]
        return (await self._session.execute(stmt)).scalar_one_or_none()  # type: ignore[return-value]

    async def list(self, *, limit: int = 100, offset: int = 0) -> list[ModelT]:
        stmt = self._scoped().limit(limit).offset(offset)
        return list((await self._session.execute(stmt)).scalars().all())  # type: ignore[arg-type]

    def add(self, entity: ModelT) -> ModelT:
        entity.tenant_id = self._tenant_id  # type: ignore[attr-defined]
        self._session.add(entity)
        return entity

    async def flush(self) -> None:
        await self._session.flush()

    async def commit(self) -> None:
        await self._session.commit()


class ShopRepository(BaseRepository[Shop]):
    model = Shop

    async def get_by_platform_id(self, platform_shop_id: str) -> Shop | None:
        stmt = self._scoped().where(Shop.platform_shop_id == platform_shop_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()  # type: ignore[return-value]


class ProductRepository(BaseRepository[Product]):
    model = Product

    async def list_by_shop(self, shop_id: int, *, limit: int = 100) -> list[Product]:
        stmt = self._scoped().where(Product.shop_id == shop_id).limit(limit)
        return list((await self._session.execute(stmt)).scalars().all())  # type: ignore[arg-type]

    async def upsert_by_external(
        self, *, shop_id: int, source: str, external_id: str, values: dict[str, Any]
    ) -> Product:
        stmt = self._scoped().where(
            Product.shop_id == shop_id,
            Product.source == source,
            Product.external_id == external_id,
        )
        existing = (await self._session.execute(stmt)).scalar_one_or_none()
        if existing is not None:
            for key, value in values.items():
                setattr(existing, key, value)
            return existing  # type: ignore[return-value]
        product = Product(
            tenant_id=self._tenant_id,
            shop_id=shop_id,
            source=source,
            external_id=external_id,
            **values,
        )
        self._session.add(product)
        await self._session.flush()
        return product


class OrderRepository(BaseRepository[Order]):
    model = Order
