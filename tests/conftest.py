"""Shared pytest fixtures: an isolated async SQLite DB and a space per test."""

from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings
from app.db import models


@pytest_asyncio.fixture
async def db_engine(tmp_path) -> AsyncIterator["object"]:
    """Create an isolated async SQLite engine with a fresh schema per test."""
    url = f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"
    engine = create_async_engine(url, echo=False, future=True)
    async with engine.begin() as conn:
        await conn.run_sync(models.Base.metadata.create_all)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def db_session(db_engine) -> AsyncIterator[AsyncSession]:
    """Yield a transactional async session bound to the isolated test engine."""
    session_factory = async_sessionmaker(db_engine, expire_on_commit=False, class_=AsyncSession)
    async with session_factory() as session:
        yield session
        await session.commit()


@pytest_asyncio.fixture
async def space_id(db_session: AsyncSession) -> AsyncIterator[int]:
    """Insert a space into the session and yield its id (committed with the session)."""
    space = models.Space(name="test-space", description="a test space")
    db_session.add(space)
    await db_session.flush()
    yield space.id


@pytest.fixture
def data_dir(tmp_path) -> str:
    """Point the application's data directory at an isolated temp folder."""
    original = settings.data_directory
    settings.data_directory = str(tmp_path / "data")
    try:
        yield settings.data_directory
    finally:
        settings.data_directory = original
