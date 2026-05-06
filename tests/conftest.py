"""Shared pytest fixtures."""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Optional collector dependencies are not required for evaluator/API tests.
if "google_play_scraper" not in sys.modules:
    gplay_module = types.ModuleType("google_play_scraper")
    gplay_module.search = lambda *_args, **_kwargs: []  # type: ignore[attr-defined]
    gplay_exc_module = types.ModuleType("google_play_scraper.exceptions")

    class NotFoundError(Exception):
        pass

    gplay_exc_module.NotFoundError = NotFoundError  # type: ignore[attr-defined]
    sys.modules["google_play_scraper"] = gplay_module
    sys.modules["google_play_scraper.exceptions"] = gplay_exc_module

if "github" not in sys.modules:
    github_module = types.ModuleType("github")

    class Github:  # pragma: no cover - only used for import compatibility
        def __init__(self, *_args, **_kwargs) -> None:
            pass

    class _AuthToken:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

    class Auth:  # pragma: no cover - compatibility only
        Token = _AuthToken

    github_module.Github = Github  # type: ignore[attr-defined]
    github_module.Auth = Auth  # type: ignore[attr-defined]
    sys.modules["github"] = github_module

    github_exc_module = types.ModuleType("github.GithubException")

    class GithubException(Exception):
        pass

    class RateLimitExceededException(GithubException):
        pass

    github_exc_module.GithubException = GithubException  # type: ignore[attr-defined]
    github_exc_module.RateLimitExceededException = RateLimitExceededException  # type: ignore[attr-defined]
    sys.modules["github.GithubException"] = github_exc_module

if "googleapiclient" not in sys.modules:
    googleapiclient = types.ModuleType("googleapiclient")
    discovery = types.ModuleType("googleapiclient.discovery")
    errors = types.ModuleType("googleapiclient.errors")

    def build(*_args, **_kwargs):  # pragma: no cover - compatibility only
        raise RuntimeError("googleapiclient stub")

    class HttpError(Exception):
        def __init__(self, *args, **kwargs) -> None:
            super().__init__(*args)
            self.resp = types.SimpleNamespace(status=500)

    discovery.build = build  # type: ignore[attr-defined]
    errors.HttpError = HttpError  # type: ignore[attr-defined]
    sys.modules["googleapiclient"] = googleapiclient
    sys.modules["googleapiclient.discovery"] = discovery
    sys.modules["googleapiclient.errors"] = errors

from src.storage.models import Base


@pytest.fixture()
async def db_session_factory(tmp_path: Path) -> async_sessionmaker[AsyncSession]:
    db_path = tmp_path / "test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}", echo=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    try:
        yield session_factory
    finally:
        await engine.dispose()
