"""API startuje przed bazą (restart hosta) — ma się połączyć sam, bez ręcznego restartu."""

import asyncio

from fastapi import FastAPI

from src.service import api


def test_connects_when_database_comes_up_later(monkeypatch):
    attempts = []

    class FlakyDb:
        pool = None

        async def connect(self):
            attempts.append(1)
            if len(attempts) < 3:
                raise ConnectionRefusedError("db not up yet")
            self.pool = object()

    monkeypatch.setattr(api, "db", FlakyDb())
    monkeypatch.setattr(api, "DB_RETRY_SECONDS", 0)
    monkeypatch.setattr(api.settings, "ENABLE_AUTO_TITLER", False)

    app = FastAPI()
    asyncio.run(api.connect_db_until_ready(app))

    assert len(attempts) == 3
    assert api.db.pool is not None
