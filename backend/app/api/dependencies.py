from collections.abc import AsyncGenerator

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import AsyncSessionFactory
from app.repositories.borrower_repo import BorrowerRepository
from app.repositories.call_session_repo import CallSessionRepository
from app.services.call_service import CallService
from app.services.installment_service import InstallmentService


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield an async SQLAlchemy session per request."""
    async with AsyncSessionFactory() as session:
        yield session


def get_borrower_repo(
    session: AsyncSession = Depends(get_db_session),
) -> BorrowerRepository:
    return BorrowerRepository(session)


def get_call_repo(
    session: AsyncSession = Depends(get_db_session),
) -> CallSessionRepository:
    return CallSessionRepository(session)


def get_installment_service(
    session: AsyncSession = Depends(get_db_session),
) -> InstallmentService:
    return InstallmentService(session)


def get_call_service(
    session: AsyncSession = Depends(get_db_session),
) -> CallService:
    return CallService(session)
