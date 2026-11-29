import pytest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from src.database import Database


@pytest.mark.asyncio
async def test_run_migrations_applies_pending(tmp_path):
    mig1 = tmp_path / "001_first.sql"
    mig1.write_text("CREATE TABLE test1 (id INT);", encoding="utf-8")
    mig2 = tmp_path / "002_second.sql"
    mig2.write_text("CREATE TABLE test2 (id INT);", encoding="utf-8")

    db = Database(dsn="postgresql://fake/db")
    db.pool = MagicMock()

    mock_conn = MagicMock()
    mock_conn.execute = AsyncMock()
    # First query gets applied versions, say 001 is already applied
    mock_conn.fetch = AsyncMock(return_value=[{"version": "001_first.sql"}])

    mock_tx = MagicMock()
    mock_tx.__aenter__ = AsyncMock(return_value=mock_tx)
    mock_tx.__aexit__ = AsyncMock(return_value=None)
    mock_conn.transaction = MagicMock(return_value=mock_tx)

    mock_acquire = MagicMock()
    mock_acquire.__aenter__ = AsyncMock(return_value=mock_conn)
    mock_acquire.__aexit__ = AsyncMock(return_value=None)
    db.pool.acquire = MagicMock(return_value=mock_acquire)

    await db.run_migrations(migrations_dir=tmp_path)

    # Verify 001 was skipped, 002 was applied
    mock_conn.execute.assert_any_call("CREATE TABLE test2 (id INT);")
    mock_conn.execute.assert_any_call(
        "INSERT INTO schema_migrations (version) VALUES ($1);",
        "002_second.sql"
    )
