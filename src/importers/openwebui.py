import io
import json
import logging
import zipfile
from pathlib import Path
from typing import List
from ..models import NormalizedConversation
from ..normalizers.openwebui import OpenWebUINormalizer
from .base import BaseArchiveImporter

logger = logging.getLogger("importer.openwebui")


class OpenWebUIArchiveImporter(BaseArchiveImporter):
    def parse_archive(self, file_path: Path) -> List[NormalizedConversation]:
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        data = None
        if file_path.suffix.lower() == ".zip":
            with zipfile.ZipFile(file_path, "r") as z:
                for name in z.namelist():
                    if name.endswith(".json") and not name.startswith("__MACOSX"):
                        with z.open(name) as f:
                            data = json.load(io.TextIOWrapper(f, encoding="utf-8", errors="replace"))
                            break
        else:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                data = json.load(f)

        if not data:
            raise ValueError(f"Could not load JSON data from {file_path}")

        items = data.get("chats", []) if isinstance(data, dict) and "chats" in data else (data if isinstance(data, list) else [data])

        normalizer = OpenWebUINormalizer()
        conversations: List[NormalizedConversation] = []

        for item in items:
            try:
                conv = normalizer.parse(item)
                if conv and conv.messages:
                    conversations.append(conv)
            except Exception as e:
                conv_id = item.get("id") if isinstance(item, dict) else "unknown"
                logger.warning(f"Failed to parse Open WebUI conversation {conv_id}: {e}")

        return conversations

    def to_common_model(self, raw: dict) -> NormalizedConversation:
        normalizer = OpenWebUINormalizer()
        return normalizer.parse(raw)
