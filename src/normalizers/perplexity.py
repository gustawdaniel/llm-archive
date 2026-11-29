import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from ..models import NormalizedConversation, NormalizedMessage
from .base import BaseNormalizer


class PerplexityNormalizer(BaseNormalizer):
    def parse(self, raw_data: Any, metadata: Optional[Dict[str, Any]] = None) -> NormalizedConversation:
        """
        Supports Perplexity export JSON, internal REST API thread details, or extension sync payloads.
        """
        if isinstance(raw_data, str):
            raw_data = json.loads(raw_data)

        meta = metadata or {}
        thread_meta = raw_data.get("thread_metadata") or {}

        conv_id = (
            raw_data.get("context_uuid")
            or raw_data.get("uuid")
            or raw_data.get("id")
            or raw_data.get("slug")
            or raw_data.get("conversation_id")
            or raw_data.get("conversationId")
            or meta.get("conversation_id", "unknown-perplexity")
        )
        title = (
            raw_data.get("context_title")
            or raw_data.get("title")
            or thread_meta.get("title")
            or meta.get("title")
            or "Rozmowa Perplexity"
        )

        def parse_ts(ts: Any) -> Optional[datetime]:
            if not ts:
                return None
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
            return None

        started_at = (
            parse_ts(raw_data.get("created_at"))
            or parse_ts(thread_meta.get("created_at"))
            or parse_ts(meta.get("created_at"))
            or datetime.now(timezone.utc)
        )
        updated_at = (
            parse_ts(raw_data.get("updated_at"))
            or parse_ts(thread_meta.get("updated_at"))
            or parse_ts(raw_data.get("last_query_datetime"))
            or started_at
        )

        entries = raw_data.get("entries") or []
        messages: List[NormalizedMessage] = []
        step_counter = 0

        for entry in entries:
            entry_uuid = entry.get("entry_uuid") or entry.get("uuid") or f"{conv_id}_{step_counter}"
            entry_dt = (
                parse_ts(entry.get("created_at"))
                or parse_ts(entry.get("entry_created_datetime"))
                or updated_at
            )

            query = entry.get("query") or entry.get("query_str") or ""
            answer = entry.get("answer") or ""

            if not answer and "blocks" in entry and isinstance(entry["blocks"], list):
                # Extract markdown answer from blocks (prefer ask_text_0_markdown over ask_text)
                for b in entry["blocks"]:
                    mb = b.get("markdown_block") or {}
                    if b.get("intended_usage") == "ask_text_0_markdown" and mb.get("answer"):
                        answer = mb.get("answer")
                        break
                if not answer:
                    for b in entry["blocks"]:
                        mb = b.get("markdown_block") or {}
                        if b.get("intended_usage") == "ask_text" and mb.get("answer"):
                            answer = mb.get("answer")
                            break

                # Extract sources if present and not already in answer
                sources = []
                for b in entry["blocks"]:
                    wrb = b.get("web_result_block") or {}
                    if b.get("intended_usage") == "web_results" and wrb.get("web_results"):
                        for wr in wrb["web_results"]:
                            url = wr.get("url")
                            name = wr.get("name") or url
                            if url:
                                sources.append(f"- [{name}]({url})")
                        break
                if sources and "### Źródła" not in answer and "## References" not in answer:
                    answer += "\n\n### Źródła:\n" + "\n".join(sources)

            # 1. User message
            if query.strip():
                messages.append(NormalizedMessage(
                    step_index=step_counter,
                    external_id=f"{entry_uuid}_u",
                    role="user",
                    content=query.strip(),
                    created_at=entry_dt
                ))
                step_counter += 1

            # 2. Assistant message
            if answer.strip():
                messages.append(NormalizedMessage(
                    step_index=step_counter,
                    external_id=f"{entry_uuid}_a",
                    role="assistant",
                    content=answer.strip(),
                    created_at=entry_dt
                ))
                step_counter += 1

        # Fallback if raw_data already had direct messages array
        if not messages and "messages" in raw_data and isinstance(raw_data["messages"], list):
            for msg in raw_data["messages"]:
                content = msg.get("content") or ""
                if not content.strip():
                    continue
                role = msg.get("role") or "assistant"
                msg_dt = parse_ts(msg.get("created_at")) or updated_at
                msg_id = msg.get("id") or f"{conv_id}_{step_counter}"
                messages.append(NormalizedMessage(
                    step_index=step_counter,
                    external_id=str(msg_id),
                    role=role,
                    content=content.strip(),
                    created_at=msg_dt
                ))
                step_counter += 1

        entry_model = (entries[0].get("display_model") or entries[0].get("mode")) if entries else None
        model = (
            raw_data.get("display_model")
            or entry_model
            or raw_data.get("mode")
            or thread_meta.get("mode")
            or "perplexity"
        )

        return NormalizedConversation(
            platform="perplexity",
            external_id=conv_id,
            title=title,
            model=model,
            device=meta.get("device"),
            started_at=started_at,
            updated_at=updated_at,
            raw_metadata={
                "mode": model,
                "entries_count": len(entries),
                "slug": raw_data.get("slug")
            },
            messages=messages
        )
