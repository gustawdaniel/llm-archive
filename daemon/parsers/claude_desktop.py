import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.models import NormalizedConversation
from src.normalizers.claude_code import ClaudeCodeNormalizer

logger = logging.getLogger("daemon.parser.claude_desktop")


class ClaudeDesktopParser:
    """Parser for Claude Desktop sessions on macOS (~/Library/Application Support/Claude).

    Claude Desktop creates session descriptors in:
      ~/Library/Application Support/Claude/claude-code-sessions/<orgId>/<workspaceId>/local_<sessionId>.json
    which reference the CLI transcript in:
      ~/.claude/projects/<slugified-path>/<cliSessionId>.jsonl
    """

    def __init__(self, claude_home: Optional[Path] = None):
        self.normalizer = ClaudeCodeNormalizer()
        self.claude_home = claude_home or (Path.home() / ".claude")

    def parse_session_file(self, session_json_path: Path) -> Optional[NormalizedConversation]:
        """Parses a local_<sessionId>.json file from Claude Desktop and links it to transcript."""
        if not session_json_path.is_file():
            return None

        try:
            with open(session_json_path, "r", encoding="utf-8", errors="replace") as f:
                data = json.load(f)
        except Exception as e:
            logger.warning(f"Failed to read Claude Desktop session file {session_json_path}: {e}")
            return None

        session_id = data.get("sessionId") or session_json_path.stem
        cli_session_id = data.get("cliSessionId")
        title = data.get("title")
        model = data.get("model")
        cwd = data.get("cwd") or data.get("originCwd")

        # Find matching .jsonl transcript in ~/.claude/projects/
        transcript_path: Optional[Path] = None
        if cli_session_id and self.claude_home.is_dir():
            projects_dir = self.claude_home / "projects"
            if projects_dir.is_dir():
                matches = list(projects_dir.glob(f"*/{cli_session_id}.jsonl"))
                if matches:
                    transcript_path = matches[0]

        metadata: Dict[str, Any] = {
            "session_id": session_id,
            "cli_session_id": cli_session_id,
            "title": title,
            "model": model,
            "project_path": cwd,
            "platform": "claude_desktop",
        }

        if transcript_path and transcript_path.is_file():
            conv = self.normalizer.parse(transcript_path, metadata=metadata)
            conv.platform = "claude_desktop"
            if title:
                conv.title = title
            return conv

        return None

    def discover_sessions(self, desktop_support_dir: Optional[Path] = None) -> List[Path]:
        """Discovers all local_*.json session files under Claude Application Support."""
        if not desktop_support_dir:
            desktop_support_dir = Path.home() / "Library" / "Application Support" / "Claude"

        sessions_root = desktop_support_dir / "claude-code-sessions"
        if not sessions_root.is_dir():
            return []

        return [p for p in sessions_root.glob("*/*/local_*.json") if p.is_file() and p.stat().st_size > 0]
