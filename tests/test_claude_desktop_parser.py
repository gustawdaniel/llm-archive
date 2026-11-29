import json
import tempfile
from pathlib import Path
import pytest

from daemon.parsers.claude_desktop import ClaudeDesktopParser


def test_claude_desktop_parser_links_session_to_transcript():
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        claude_home = root / ".claude"
        projects_dir = claude_home / "projects" / "test-proj"
        projects_dir.mkdir(parents=True)

        cli_uuid = "8e8141be-4a7a-413e-89fa-25f99571a0d3"
        transcript_file = projects_dir / f"{cli_uuid}.jsonl"
        transcript_file.write_text(
            '{"type":"user","message":{"role":"user","content":"Twierdzenie Pólyi"}}\n'
            '{"type":"assistant","message":{"role":"assistant","content":[{"type":"text","text":"Odpowiedź"}]}}\n'
        )

        app_support = root / "Library" / "Application Support" / "Claude"
        session_dir = app_support / "claude-code-sessions" / "org1" / "ws1"
        session_dir.mkdir(parents=True)
        session_file = session_dir / "local_123.json"
        session_file.write_text(json.dumps({
            "sessionId": "local_123",
            "cliSessionId": cli_uuid,
            "title": "Twierdzenie Pólyi o błądzeniu losowym",
            "model": "claude-opus-5-5",
            "cwd": "/Users/test/math"
        }))

        parser = ClaudeDesktopParser(claude_home=claude_home)
        discovered = parser.discover_sessions(desktop_support_dir=app_support)
        assert len(discovered) == 1
        assert discovered[0] == session_file

        conv = parser.parse_session_file(session_file)
        assert conv is not None
        assert conv.platform == "claude_desktop"
        assert conv.title == "Twierdzenie Pólyi o błądzeniu losowym"
        assert conv.project_path == "/Users/test/math"
        assert len(conv.messages) == 2
