import pytest
from src.normalizers import PerplexityNormalizer, MarkdownGenerator


def test_perplexity_normalizer_takeout_format():
    sample_takeout = {
        "context_uuid": "pplx-takeout-uuid-1234",
        "context_title": "Understanding Quantum Mechanics",
        "created_at": "2026-09-20T10:00:00Z",
        "updated_at": "2026-09-20T10:05:00Z",
        "mode": "copilot",
        "entries": [
            {
                "entry_uuid": "entry-1",
                "created_at": "2026-09-20T10:00:00Z",
                "query": "What is wave-particle duality?",
                "answer": "Wave-particle duality is the concept in quantum mechanics..."
            }
        ]
    }

    norm = PerplexityNormalizer()
    conv = norm.parse(sample_takeout, metadata={"device": "rog"})

    assert conv.platform == "perplexity"
    assert conv.external_id == "pplx-takeout-uuid-1234"
    assert conv.title == "Understanding Quantum Mechanics"
    assert conv.device == "rog"
    assert len(conv.messages) == 2
    assert conv.messages[0].role == "user"
    assert conv.messages[0].content == "What is wave-particle duality?"
    assert conv.messages[1].role == "assistant"
    assert "Wave-particle duality" in conv.messages[1].content

    md, rel_path = MarkdownGenerator.generate(conv)
    assert "perplexity" in rel_path
    assert "wave-particle duality" in md.lower()


def test_perplexity_normalizer_web_api_format():
    sample_web_api = {
        "thread_metadata": {
            "title": "Rust Async Runtimes",
            "created_at": "2026-10-01T15:00:00Z",
            "updated_at": "2026-10-01T15:02:00Z",
            "mode": "pro"
        },
        "uuid": "thread-slug-5678",
        "entries": [
            {
                "uuid": "e-1",
                "query_str": "Compare Tokio vs async-std in Rust",
                "display_model": "claude-3-7-sonnet",
                "entry_created_datetime": "2026-10-01T15:00:00Z",
                "blocks": [
                    {
                        "intended_usage": "ask_text_0_markdown",
                        "markdown_block": {
                            "answer": "Tokio is the de facto standard runtime in the Rust ecosystem [1]."
                        }
                    },
                    {
                        "intended_usage": "web_results",
                        "web_result_block": {
                            "web_results": [
                                {
                                    "name": "Tokio Docs",
                                    "url": "https://tokio.rs"
                                }
                            ]
                        }
                    }
                ]
            }
        ]
    }

    norm = PerplexityNormalizer()
    conv = norm.parse(sample_web_api, metadata={"device": "mac"})

    assert conv.platform == "perplexity"
    assert conv.external_id == "thread-slug-5678"
    assert conv.title == "Rust Async Runtimes"
    assert conv.model == "claude-3-7-sonnet"
    assert len(conv.messages) == 2
    assert conv.messages[0].role == "user"
    assert "Tokio vs async-std" in conv.messages[0].content
    assert conv.messages[1].role == "assistant"
    assert "Tokio is the de facto" in conv.messages[1].content
    assert "https://tokio.rs" in conv.messages[1].content


def test_perplexity_normalizer_messages_format():
    sample_msgs = {
        "conversation_id": "pplx-dom-9999",
        "title": "Quick Search",
        "messages": [
            {
                "role": "user",
                "content": "What is the capital of Poland?",
                "created_at": "2026-11-01T12:00:00Z"
            },
            {
                "role": "assistant",
                "content": "The capital of Poland is Warsaw.",
                "created_at": "2026-11-01T12:00:05Z"
            }
        ]
    }

    norm = PerplexityNormalizer()
    conv = norm.parse(sample_msgs)

    assert conv.platform == "perplexity"
    assert conv.external_id == "pplx-dom-9999"
    assert conv.title == "Quick Search"
    assert len(conv.messages) == 2
    assert conv.messages[0].role == "user"
    assert conv.messages[1].role == "assistant"
