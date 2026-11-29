import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from ..models import NormalizedConversation, NormalizedMessage
from .base import BaseNormalizer


class OpenWebUINormalizer(BaseNormalizer):
    def parse(self, raw_data: Any, metadata: Optional[Dict[str, Any]] = None) -> NormalizedConversation:
        """
        Supports a single conversation dict from Open WebUI export (e.g. chat-export-*.json).
        """
        if isinstance(raw_data, str):
            raw_data = json.loads(raw_data)

        metadata = metadata or {}
        chat = raw_data.get("chat") or {}

        conv_id = (
            raw_data.get("id")
            or chat.get("id")
            or metadata.get("conversation_id", "unknown-openwebui")
        )
        title = (
            raw_data.get("title")
            or chat.get("title")
            or "Rozmowa Open WebUI"
        )

        def parse_ts(ts: Any) -> datetime:
            if isinstance(ts, str):
                try:
                    return datetime.fromisoformat(ts.replace("Z", "+00:00"))
                except Exception:
                    pass
            elif isinstance(ts, (int, float)):
                try:
                    return datetime.fromtimestamp(ts if ts < 1e11 else ts / 1000.0, timezone.utc)
                except Exception:
                    pass
            return datetime.now(timezone.utc)

        started_at = parse_ts(raw_data.get("created_at") or chat.get("timestamp"))
        updated_at = parse_ts(raw_data.get("updated_at")) or started_at

        models = chat.get("models") or raw_data.get("models") or []
        detected_model: Optional[str] = None
        if isinstance(models, list) and models:
            detected_model = str(models[0])
        elif isinstance(models, str) and models:
            detected_model = models

        hist = chat.get("history") or {}
        curr_id = hist.get("currentId")
        msgs_map = hist.get("messages") or {}

        raw_msgs: List[Dict[str, Any]] = []

        # 1. Linear traversal from currentId backwards to root (eliminates branching/dead ends)
        if curr_id and isinstance(msgs_map, dict) and curr_id in msgs_map:
            curr = curr_id
            visited = set()
            path = []
            while curr and curr in msgs_map and curr not in visited:
                visited.add(curr)
                path.append(msgs_map[curr])
                curr = msgs_map[curr].get("parentId")
            path.reverse()
            raw_msgs = path
        elif isinstance(msgs_map, dict) and msgs_map:
            # Fallback: sort all messages in mapping chronologically
            raw_msgs = sorted(msgs_map.values(), key=lambda m: m.get("timestamp") or 0)
        elif isinstance(chat.get("messages"), list):
            # Fallback: flat messages list in chat
            raw_msgs = chat.get("messages") or []
        elif isinstance(raw_data.get("messages"), list):
            raw_msgs = raw_data.get("messages") or []

        messages: List[NormalizedMessage] = []
        step_counter = 0

        for msg in raw_msgs:
            role = msg.get("role")
            if role in ("human", "user"):
                norm_role = "user"
            elif role in ("assistant", "bot", "model"):
                norm_role = "assistant"
            elif role == "system":
                norm_role = "system"
            else:
                continue

            content = msg.get("content")
            content_str = ""
            if isinstance(content, str):
                content_str = content.strip()
            elif isinstance(content, list):
                parts = []
                for p in content:
                    if isinstance(p, dict) and "text" in p:
                        parts.append(str(p["text"]))
                    elif isinstance(p, str):
                        parts.append(p)
                content_str = "\n".join(parts).strip()
            elif content is not None:
                content_str = str(content).strip()

            if not content_str:
                continue

            msg_models = msg.get("models")
            if not detected_model and isinstance(msg_models, list) and msg_models and norm_role == "assistant":
                detected_model = str(msg_models[0])

            msg_id = msg.get("id") or f"{conv_id}_{step_counter}"
            msg_dt = parse_ts(msg.get("timestamp")) or started_at

            messages.append(NormalizedMessage(
                step_index=step_counter,
                external_id=msg_id,
                role=norm_role,
                content=content_str,
                created_at=msg_dt
            ))
            step_counter += 1

        return NormalizedConversation(
            platform="openwebui",
            external_id=conv_id,
            title=title,
            model=detected_model or "open-webui",
            device=metadata.get("device"),
            started_at=started_at,
            updated_at=updated_at,
            raw_metadata={
                "models": models,
                "chat_id": chat.get("id"),
                "share_id": raw_data.get("share_id"),
                "archived": raw_data.get("archived"),
                "pinned": raw_data.get("pinned"),
            },
            messages=messages
        )
