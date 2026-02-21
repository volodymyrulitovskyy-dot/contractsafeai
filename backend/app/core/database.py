"""Database engine and session management."""

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, MappedAsDataclass
from sqlalchemy import create_engine
from app.core.config import get_settings

settings = get_settings()

# Async engine for FastAPI
async_engine_kwargs = {
    "echo": settings.DEBUG,
    "pool_size": 20,
    "max_overflow": 10,
    "pool_pre_ping": True,
}
if settings.DATABASE_URL.startswith("postgresql+asyncpg://"):
    async_engine_kwargs["connect_args"] = {"statement_cache_size": 0}

async_engine = create_async_engine(settings.DATABASE_URL, **async_engine_kwargs)

AsyncSessionLocal = async_sessionmaker(
    async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

# Sync engine for RQ workers
sync_engine = create_engine(
    settings.DATABASE_URL_SYNC,
    echo=settings.DEBUG,
    pool_size=10,
    max_overflow=5,
    pool_pre_ping=True,
)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
