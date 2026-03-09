"""Database engine and session management."""

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, MappedAsDataclass
from sqlalchemy import create_engine
from app.core.config import get_settings

settings = get_settings()

# Async engine for FastAPI
is_async_sqlite = settings.DATABASE_URL.startswith("sqlite")
async_engine_kwargs = {"echo": settings.DEBUG}
if not is_async_sqlite:
    async_engine_kwargs.update(
        {
            "pool_size": settings.DB_ASYNC_POOL_SIZE,
            "max_overflow": settings.DB_ASYNC_MAX_OVERFLOW,
            "pool_timeout": settings.DB_ASYNC_POOL_TIMEOUT_SECONDS,
            "pool_recycle": settings.DB_ASYNC_POOL_RECYCLE_SECONDS,
            "pool_pre_ping": True,
        }
    )

if settings.DATABASE_URL.startswith("postgresql+asyncpg://"):
    async_engine_kwargs["connect_args"] = {"statement_cache_size": 0}
elif settings.DATABASE_URL.startswith("postgresql+psycopg://") or settings.DATABASE_URL.startswith("postgresql://"):
    # PgBouncer transaction pooling is incompatible with prepared statements.
    async_engine_kwargs["connect_args"] = {"prepare_threshold": None}

async_engine = create_async_engine(settings.DATABASE_URL, **async_engine_kwargs)

AsyncSessionLocal = async_sessionmaker(
    async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

# Sync engine for RQ workers
is_sync_sqlite = settings.DATABASE_URL_SYNC.startswith("sqlite")
sync_engine_kwargs = {"echo": settings.DEBUG}
if not is_sync_sqlite:
    sync_engine_kwargs.update(
        {
            "pool_size": settings.DB_SYNC_POOL_SIZE,
            "max_overflow": settings.DB_SYNC_MAX_OVERFLOW,
            "pool_timeout": settings.DB_SYNC_POOL_TIMEOUT_SECONDS,
            "pool_recycle": settings.DB_SYNC_POOL_RECYCLE_SECONDS,
            "pool_pre_ping": True,
        }
    )

if settings.DATABASE_URL_SYNC.startswith("postgresql+psycopg://") or settings.DATABASE_URL_SYNC.startswith("postgresql://"):
    sync_engine_kwargs["connect_args"] = {"prepare_threshold": None}
elif settings.DATABASE_URL_SYNC.startswith("sqlite"):
    sync_engine_kwargs["connect_args"] = {"check_same_thread": False}

sync_engine = create_engine(settings.DATABASE_URL_SYNC, **sync_engine_kwargs)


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
