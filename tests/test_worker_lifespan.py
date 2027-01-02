import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI

from app import main


class ApiWorkerLifespanTests(unittest.IsolatedAsyncioTestCase):
    async def test_starts_and_stops_worker_with_the_api_lifespan(self) -> None:
        settings = SimpleNamespace(
            run_worker_in_api=True,
            sqlalchemy_database_url="postgresql+asyncpg://user:pass@localhost/db",
        )
        engine = SimpleNamespace(dispose=AsyncMock())
        session_factory = object()
        started = asyncio.Event()
        stopped = asyncio.Event()

        async def fake_worker(factory, worker_settings) -> None:
            self.assertIs(factory, session_factory)
            self.assertIs(worker_settings, settings)
            started.set()
            try:
                await asyncio.Future()
            finally:
                stopped.set()

        with (
            patch.object(main, "get_settings", return_value=settings),
            patch.object(main, "create_async_engine", return_value=engine),
            patch.object(main, "async_sessionmaker", return_value=session_factory),
            patch.object(main, "validate_worker_settings") as validate_settings,
            patch.object(main, "run_indexing_supervisor", side_effect=fake_worker),
        ):
            async with main.lifespan(FastAPI()):
                await asyncio.wait_for(started.wait(), timeout=1)

        self.assertTrue(stopped.is_set())
        validate_settings.assert_called_once_with(settings)
        engine.dispose.assert_awaited_once()

    async def test_does_not_start_worker_when_disabled(self) -> None:
        settings = SimpleNamespace(
            run_worker_in_api=False,
            sqlalchemy_database_url="postgresql+asyncpg://user:pass@localhost/db",
        )
        engine = SimpleNamespace(dispose=AsyncMock())

        with (
            patch.object(main, "get_settings", return_value=settings),
            patch.object(main, "create_async_engine", return_value=engine),
            patch.object(main, "async_sessionmaker", return_value=object()),
            patch.object(main, "validate_worker_settings") as validate_settings,
            patch.object(main, "run_indexing_supervisor") as worker,
        ):
            async with main.lifespan(FastAPI()):
                pass

        worker.assert_not_called()
        validate_settings.assert_not_called()
        engine.dispose.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
