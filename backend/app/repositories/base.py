from typing import Generic, TypeVar

from sqlalchemy.ext.asyncio import AsyncSession

T = TypeVar("T")


class BaseRepository(Generic[T]):
    """Generic async repository base providing common session helpers."""

    model: type[T]

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, entity_id: str) -> T | None:
        """Fetch an entity by its primary key."""
        return await self.session.get(self.model, entity_id)

    async def save(self, entity: T) -> T:
        """Persist an entity and flush pending changes."""
        self.session.add(entity)
        await self.session.flush()
        return entity
