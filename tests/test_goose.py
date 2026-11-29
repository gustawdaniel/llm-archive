import sqlite3
import pytest
from pathlib import Path
from src.normalizers import GooseNormalizer


def test_goose_normalizer_real():
    goose_db = Path.home() / ".local" / "share" / "goose" / "sessions" / "sessions.db"
    if not goose_db.is_file():
        pytest.skip("Goose sessions.db not found")

    # Find an available session in the local database
    conn = sqlite3.connect(f"file:{goose_db}?mode=ro", uri=True)
    cur = conn.cursor()
    cur.execute("SELECT id FROM sessions ORDER BY updated_at DESC LIMIT 1")
    row = cur.fetchone()
    conn.close()
    if not row:
        pytest.skip("No sessions in Goose database")

    target_session_id = row[0]
    norm = GooseNormalizer()
    conv = norm.parse(goose_db, {"session_id": target_session_id})
    assert conv.platform == "goose"
    assert conv.external_id == target_session_id
    assert len(conv.messages) > 0
    assert conv.model is not None

    # Test token summary
    tok_sum = conv.raw_metadata.get("token_summary")
    assert tok_sum is not None
    assert tok_sum.get("input_tokens", 0) > 0
    assert tok_sum.get("output_tokens", 0) > 0

    # Verify no raw turn-context remains in message contents
    for m in conv.messages:
        assert "<turn-context>" not in m.content

    # Test re-parse from serialized NormalizedMessage list (HTTP ingest pathway)
    payload = [m.model_dump(mode="json") for m in conv.messages]
    rehydrated = norm.parse(
        payload,
        {
            "session_id": conv.external_id,
            "title": conv.title,
            "project_path": conv.project_path,
            "device": "mac",
            "model": conv.model,
        },
    )
    assert rehydrated.platform == "goose"
    assert rehydrated.external_id == conv.external_id
    assert len(rehydrated.messages) == len(conv.messages)


def test_goose_token_accumulation_and_message_usage():
    norm = GooseNormalizer()
    raw_data = {
        "session": {
            "id": "test_sess_1",
            "name": "Snake Game",
            "working_dir": "/tmp/test",
            "created_at": "2026-11-17T12:00:00Z",
            "updated_at": "2026-11-17T12:05:00Z",
            # Single-turn snapshot:
            "input_tokens": 1000,
            "output_tokens": 150,
            "total_tokens": 1150,
            # Accumulated totals across session:
            "accumulated_input_tokens": 50000,
            "accumulated_output_tokens": 4000,
            "accumulated_total_tokens": 54000,
            "accumulated_cache_read_tokens": 45000,
            "accumulated_cache_write_tokens": 0,
            "accumulated_cost": 0.05,
        },
        "messages": [
            {
                "id": 1,
                "role": "user",
                "content_json": '[{"type": "text", "text": "make snake"}]',
                "metadata_json": '{"userVisible": true}',
            },
            {
                "id": 2,
                "role": "assistant",
                "content_json": '[{"type": "text", "text": "here is snake code"}]',
                "metadata_json": '{"usage": {"inputTokens": 10000, "outputTokens": 3500, "totalTokens": 13500, "cacheReadTokens": 9000}}',
            },
            {
                "id": 3,
                "role": "assistant",
                "content_json": '[{"type": "text", "text": "done"}]',
                "metadata_json": '{"usage": {"inputTokens": 1000, "outputTokens": 500, "totalTokens": 1500, "cacheReadTokens": 800}}',
            },
        ],
    }

    conv = norm.parse(raw_data, {"device": "rog"})
    tok_sum = conv.raw_metadata.get("token_summary")
    assert tok_sum is not None
    # Must use accumulated totals, not single-turn snapshot
    assert tok_sum["input_tokens"] == 50000
    assert tok_sum["output_tokens"] == 4000
    assert tok_sum["total_tokens"] == 54000
    assert tok_sum["cache_read_tokens"] == 45000

    # Message-level usages must be populated individually
    asst_msgs = [m for m in conv.messages if m.role == "assistant"]
    assert len(asst_msgs) == 2
    assert asst_msgs[0].token_usage["output_tokens"] == 3500
    assert asst_msgs[0].token_usage["input_tokens"] == 10000
    assert asst_msgs[1].token_usage["output_tokens"] == 500
    assert asst_msgs[1].token_usage["input_tokens"] == 1000
